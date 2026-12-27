"""Last pass over a finished page, so every screen gets the same dates, confirmations and table labels."""
from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import re
from html import escape, unescape
from typing import Any, Dict, List, Optional, Tuple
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
    return _DANGER.sub(lambda m: f'<details class="confirm"{" open" if "aria-invalid" in m.group(0) else ""}><summary>{m.group(1)}…</summary><p>{CONSEQUENCES.get(m.group(1), "This cannot be undone from here.")} To keep it, close this line.</p>{m.group(0)}</details>', html)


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


# ---- A rejected form keeps what was typed. The refusal is still a redirect carrying only an error code; the values wait on the server, for this session
# only, and are written back into the same form when the next page is drawn. Passwords and keys are never held.
KEPT: "contextvars.ContextVar" = contextvars.ContextVar("kept_form", default=None)      # {"action", "values": {name: [..]}, "why", "field"}
KEEP_SECONDS = 120
_SECRET = ("csrf", "password", "key")
# error code -> the name of the field it is about, looked for inside the form that was sent
_ABOUT = {"consent": "confirm", "invalid_days": "days", "invalid_date": "date", "invalid_amount": "amount", "over_assigned": "amount", "invalid_email": "email", "invalid_mobile": "mobile",
          "grievance_bad": "email", "bot_invalid": "mobile", "pack_unknown": "pack", "adviser_unknown": "email", "user_password": "password", "user_invalid": "email", "privacy_reason": "outcome"}
_FORM = re.compile(r"<form\b[^>]*>.*?</form>", re.S)
_CONTROL = re.compile(r"<input\b[^>]*>|<select\b[^>]*>.*?</select>|<textarea\b[^>]*>.*?</textarea>", re.S)


def keepable(values: Dict[str, List[str]]) -> Dict[str, List[str]]:
    return {k: v for k, v in values.items() if k not in _SECRET}


def _slot(nonce: str) -> str:
    return "kept_form:" + hashlib.sha256(nonce.encode()).hexdigest()[:24]


def keep(store: Any, nonce: str, now: int, target: str, err: str, kept: Dict[str, Any]) -> None:
    try:
        store.db.execute("DELETE FROM tenant_settings WHERE tenant_id = ? AND k LIKE 'kept_form:%' AND v < ?", (store.tid, f"[{now},"))          # never followed: forget it
        # typed values can hold a buyer's number or email, so they are encrypted like the contact columns; the expiry stays readable for the sweep
        store.set_setting(_slot(nonce), f"[{now + KEEP_SECONDS},]" + store._enc("kept_form", json.dumps([target, err, kept])))
    except Exception:                       # noqa: BLE001 - the same form sent several times at once: keeping it is a convenience and must never fail the request
        logging.getLogger("dueclock").warning("a refused form's values were not kept")


def take(store: Any, nonce: str, now: int, target: str, err: str) -> Optional[Dict[str, Any]]:
    """What was typed, once, and only for the page and refusal it belongs to."""
    raw = store.get_setting(_slot(nonce))
    if not raw:
        return None
    head, _, sealed = raw.partition(",]")
    expires = int(head[1:])
    path, code, kept = json.loads(store._dec("kept_form", sealed))
    if (path, code) != (target, err):
        return None
    store.db.execute("DELETE FROM tenant_settings WHERE tenant_id = ? AND k = ?", (store.tid, _slot(nonce)))
    return kept if expires >= now else None


def _attr(tag: str, name: str) -> Optional[str]:
    m = re.search(r'\s%s=(?:"([^"]*)"|([^\s">]+))' % name, tag)
    return None if m is None else unescape(m.group(1) if m.group(1) is not None else m.group(2))


def _head(control: str) -> str:
    return control[:control.index(">") + 1]


def _fill(control: str, values: Dict[str, List[str]]) -> str:
    """One input, select or textarea, holding what was submitted for its name."""
    head = _head(control)
    name, kind = _attr(head, "name"), (_attr(head, "type") or "text").lower()
    if name is None or name in _SECRET or kind in ("hidden", "password", "file", "submit", "button"):
        return control
    sent = values.get(name, [])
    if kind in ("checkbox", "radio"):
        bare = re.sub(r"\schecked(?=[\s/>])", "", head)
        return bare[:-1] + " checked>" if (_attr(head, "value") or "on") in sent else bare
    if not sent:
        return control
    if control.startswith("<textarea"):
        return head + ("\n" if sent[0].startswith(("\n", "\r")) else "") + escape(sent[0]) + "</textarea>"          # a browser drops one leading newline
    if control.startswith("<select"):
        def option(m: "re.Match[str]") -> str:
            tag = re.sub(r"\sselected(?=[\s>])", "", m.group(1))
            value = _attr(tag, "value")
            return (tag[:-1] + " selected>" if (m.group(2) if value is None else value) == sent[0] else tag) + m.group(2)
        return re.sub(r"(<option\b[^>]*>)([^<]*)", option, control)
    bare = re.sub(r'\svalue="[^"]*"', "", head)
    return bare[:-1].rstrip("/") + f' value="{escape(sent[0], quote=True)}">'


def _fit(form: str, kept: Dict[str, Any]) -> int:
    """How well a form matches what was sent, for pages where two forms post to the same address."""
    score = 0
    for tag in (_head(c) for c in _CONTROL.findall(form)):
        name = _attr(tag, "name")
        sent = kept["values"].get(name or "")
        if _attr(tag, "type") == "hidden" and name != "csrf" and name:
            score += 10 if sent and _attr(tag, "value") in sent else -10
        elif sent is not None:
            score += 1
    return score


def refill(body: str, kept: Dict[str, Any], why: str = "", err: str = "") -> Tuple[str, bool]:
    """Writes the typed values back into the form that was sent, and puts the reason beside the field it is about (or above the form). False if the form is not on this page."""
    forms = [m for m in _FORM.finditer(body) if (_attr(_head(m.group(0)), "action") or "").split("?")[0] == kept["action"]]
    if not forms:
        return body, False
    found = max(forms, key=lambda m: _fit(m.group(0), kept))
    form, values = found.group(0), kept["values"]
    fid = _attr(_head(form), "id")
    form = _CONTROL.sub(lambda m: _fill(m.group(0), values), form)
    about, above = kept.get("field") or _ABOUT.get(err), ""
    if why:
        shown = [m for m in _CONTROL.finditer(form) if (_attr(_head(m.group(0)), "type") or "") not in ("hidden", "file")]
        named = next((m for m in shown if _attr(_head(m.group(0)), "name") == about), None)
        at = named or (shown[0] if shown else None)
        note = f'<div class="fe" id="err_field" role="alert">{escape(why)}</div>'
        if at is None:
            above = note
        else:
            flags = ('aria-invalid="true" ' if named else "") + 'aria-describedby="err_field" autofocus'
            control, ident = at.group(0), _attr(_head(at.group(0)), "id")
            marked = control.replace(f'id="{ident}"', f'id="{ident}" {flags}', 1) if ident else re.sub(r"^<(\w+)", lambda m: f"<{m.group(1)} {flags}", control)
            end = at.end()
            if named and (_attr(_head(control), "type") or "") in ("checkbox", "radio"):
                close = form.find("</label>", end)                      # the reason goes after the words, not between the box and them
                end = close + len("</label>") if close >= 0 else end
            form = form[:at.start()] + marked + form[at.end():end] + (note if named else "") + form[end:]
            above = "" if named else note
    form = re.sub(r"<details\b(?![^>]*\sopen)", "<details open", form)          # nothing that was typed stays folded away
    before, after = body[:found.start()], body[found.end():]
    if fid:                                                                   # controls that belong to the form but sit outside it
        outside = lambda text: _CONTROL.sub(lambda m: _fill(m.group(0), values) if _attr(_head(m.group(0)), "form") == fid else m.group(0), text)
        before, after = outside(before), outside(after)
    start = before.rfind("<details")
    if start > before.rfind("</details>") and not re.match(r"<details\b[^>]*\sopen", before[start:]):
        before = before[:start] + "<details open" + before[start + len("<details"):]
    return before + above + form + after, True
