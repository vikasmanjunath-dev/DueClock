"""Last pass over a finished page, so every screen gets the same dates, confirmations and table labels."""
from __future__ import annotations

import re
from typing import Optional
from datetime import date, datetime, timedelta

_ISO = re.compile(r"(?<![\w/.=-])(20\d\d-\d\d-\d\d)(?:T(\d\d:\d\d)(?::\d\d(?:\.\d+)?)?(?:Z|\+00:00)?(?: UTC)?)?(?![\w/-])")
IST = timedelta(hours=5, minutes=30)
_RAW = re.compile(r"(<(style|script|textarea|code|[a-z]+(?=[^<>]* translate=))\b.*?</\2>)", re.S)   # left exactly as written
_DANGER = re.compile(r'<form (?:(?!</form>).)*?<button class="alt red"[^>]*>([^<]+)</button></form>', re.S)


CONSEQUENCES = {
    "Revoke links": "Every link already sent for this invoice stops working.",
    "Withdraw the open offer": "The buyer can no longer accept it.",
    "Remove this phone": "The phone gets no more messages until you pair it again.",
    "Remove access": "They can no longer open this business.",
    "Remove entry": "Interest is worked out again without it.",
    "Remove file": "The file is removed from this invoice's evidence.",
    "Decline request": "The request is closed as declined and your reason is recorded.",
    "Erase personal details": "The buyer's personal details are erased. This cannot be undone.",
}


def _dates(text: str) -> str:
    from .buyer_page import fmt_date

    def one(m: "re.Match[str]") -> str:
        try:
            if not m.group(2):
                return fmt_date(date.fromisoformat(m.group(1)))
            local = datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}") + IST          # stored times are UTC; readers are in India
        except ValueError:
            return m.group(0)
        return f"{fmt_date(local.date())}, {local:%H:%M} IST"

    return _ISO.sub(one, text)


_DATE_CELL = re.compile(r'<td((?:\s+(?!class=)[a-z-]+="[^"<>]*")*)>(\d{1,2} [A-Z][a-z]{2} \d{4})</td>')          # a date alone in a cell stays on one line


def readable_dates(html: str) -> str:
    """ISO dates in visible text become "1 Jan 2027" and machine timestamps (with a T) become IST. Attributes, form values, code and
    anything marked translate="no" (wording someone signs or typed) are not touched."""
    parts = _RAW.split(html)
    for i in range(0, len(parts), 3):
        parts[i] = re.sub(r">([^<>]+)<", lambda m: f">{_dates(m.group(1))}<", parts[i])
        parts[i] = _DATE_CELL.sub(r'<td class="nowrap"\1>\2</td>', parts[i])
    return "".join(p for i, p in enumerate(parts) if i % 3 != 2)


def confirm_destructive(html: str) -> str:
    """A destructive button takes two presses, with no script needed, and says what will happen."""
    return _DANGER.sub(lambda m: f'<details class="confirm"><summary>{m.group(1)}…</summary><p>{CONSEQUENCES.get(m.group(1), "This cannot be undone from here.")} To keep it, close this line.</p>{m.group(0)}</details>', html)


def only_allowed(html: str, role: Optional[str]) -> str:
    """Drops what this role cannot use: links to pages it may not open and forms it may not send. The server still refuses them."""
    if role in (None, "owner"):
        return html
    from .rbac import allowed
    html = re.sub(r'<form method="post" action="([^"?]+)[^"]*"(?:(?!</form>).)*</form>', lambda m: m.group(0) if allowed(role, "POST", m.group(1)) else "", html, flags=re.S)
    html = re.sub(r'<a href="(/app[^"?#]*)[^"]*"[^>]*>(?:(?!</a>).)*</a>', lambda m: m.group(0) if allowed(role, "GET", m.group(1)) else "", html, flags=re.S)
    html = re.sub(r'<div class="c"[^>]*>\s*(?:<h[23][^>]*>(?:(?!</h[23]>).)*</h[23]>\s*)?</div>', "", html, flags=re.S)     # cards left with nothing in them
    return re.sub(r'<a href="#(s\d+)">(?:(?!</a>).)*</a>', lambda m: m.group(0) if f'id="{m.group(1)}"' in html else "", html, flags=re.S)


def section_links(body: str, after: str, skip: int = 0) -> str:
    """Links to each second-level heading, placed after the ``skip``-th next occurrence of ``after``. Short pages get none."""
    names: list = []

    def anchor(m: "re.Match[str]") -> str:
        names.append(re.sub(r"<[^>]+>", "", m.group(1)))
        return f'<h2 id="s{len(names)}">{m.group(1)}</h2>'

    body = re.sub(r"<h2>(.*?)</h2>", anchor, body, flags=re.S)
    if len(names) < 3:
        return body
    nav = '<nav class="filters" aria-label="On this page">' + "".join(f'<a href="#s{i}">{n}</a>' for i, n in enumerate(names, 1)) + "</nav>"
    pos = -1
    for _ in range(skip + 1):
        pos = body.find(after, pos + 1)
    return body if pos < 0 else body[:pos + len(after)] + nav + body[pos + len(after):]


def name_tables(html: str) -> str:
    """Every data table gets header scopes and a name (the heading above it), so a screen reader can say which table this is and which column a figure sits in."""
    def one(m: "re.Match[str]") -> str:
        attrs, inner = m.group(1), m.group(2)
        if "<th" not in inner or "presentation" in attrs:
            return m.group(0)
        inner = re.sub(r"<th(?![a-z])(?![^>]*\bscope=)", '<th scope="col"', inner)
        heads = re.findall(r"<h[1-3][^>]*>(.*?)</h[1-3]>", html[:m.start()], re.S)
        name = re.sub(r"<[^>]+>", "", heads[-1]).strip().replace('"', "&quot;") if heads else ""
        if name and "aria-label" not in attrs and "<caption" not in inner:
            attrs += f' aria-label="{name}"'
        return f"<table{attrs}>{inner}</table>"

    return re.sub(r"<table((?:\s[^>]*)?)>(.*?)</table>", one, html, flags=re.S)


def stack_tables(html: str) -> str:
    """A data table with three or more column headings becomes blocks on a narrow screen instead of a strip to scroll sideways: every page, without each
    one having to remember. Tables that already carry a class, and ones with row headings, are left alone."""
    def one(m: "re.Match[str]") -> str:
        attrs, inner = m.group(1) or "", m.group(2)
        if attrs.strip() == 'class="stack"' and "data-label=" not in inner:      # marked to stack but not yet labelled: a phone would show bare values
            return label_cells(m.group(0))
        if "class=" in attrs or "presentation" in attrs:
            return m.group(0)
        first = re.match(r"\s*(?:<thead>\s*)?<tr>((?:(?!</tr>).)*)</tr>(?:\s*</thead>)?", inner, re.S)
        if not first or "<td" in first.group(1) or len(re.findall(r"<th\b", first.group(1))) < 3 or re.search(r"<th\b", inner[first.end():]):
            return m.group(0)
        return label_cells(f'<table class="stack"{attrs}><thead><tr>{first.group(1)}</tr></thead>{inner[first.end():]}</table>')

    return re.sub(r"<table((?:\s[^>]*)?)>(.*?)</table>", one, html, flags=re.S)


def label_cells(table: str) -> str:
    """Copies column headings onto the cells of a ``stack`` table, which narrow screens show as blocks."""
    heads = [re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<th\b[^>]*>(.*?)</th>", table, re.S)]

    def row(m: "re.Match[str]") -> str:
        col = iter(heads)
        return re.sub(r"<td\b(?![^>]*colspan)", lambda _: f'<td data-label="{next(col, "")}"', m.group(0))

    return re.sub(r"<tr\b[^>]*>(?:(?!</tr>).)*?<td\b.*?</tr>", row, table, flags=re.S)
