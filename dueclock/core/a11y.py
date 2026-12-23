"""Automated accessibility checks for the pages DueClock serves (F-056): the mechanical part of WCAG 2.2 AA that a program can decide. It does not replace a
human audit with a screen reader, which the tracker still asks for; it keeps the basics from regressing: language, title, headings, labels, names,
landmarks, table headers, duplicate ids, no script, and colour contrast of every text colour the stylesheet uses.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple

_VOID = {"meta", "link", "br", "hr", "img", "input", "source", "col", "area", "base", "wbr"}


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.problems: List[str] = []
        self.lang = None
        self.title = ""
        self.viewport = False
        self.headings: List[int] = []
        self.ids: List[str] = []
        self.label_for: set = set()
        self.controls: List[Tuple[Dict[str, Optional[str]], bool]] = []   # (attrs, inside a label)
        self.main = False
        self.skip = False
        self.scripts = 0
        self.tables: List[bool] = []                                     # has a header cell
        self._stack: List[str] = []
        self._in_title = False
        self._link_text: List[List] = []                                  # [attrs, text]
        self._btn_text: List[List] = []
        self._label_depth = 0
        self._svg_depth = 0
        self.forms: List[Dict[str, Any]] = []                              # keyboard users submit with a button: every form needs one (inside it, or tied to it with form=id)
        self._form_open: List[Dict[str, Any]] = []
        self.assoc: set = set()

    def handle_starttag(self, tag: str, attrs_list) -> None:
        a = dict(attrs_list)
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "title":
            self._in_title = True
        elif tag == "meta" and a.get("name") == "viewport":
            self.viewport = "width=device-width" in (a.get("content") or "")
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.headings.append(int(tag[1]))
        elif tag == "main" or a.get("role") == "main":
            self.main = True
        elif tag == "script":
            if not a.get("src"):                                          # a same-origin script file is allowed by the policy; inline code is not
                self.scripts += 1
        elif tag == "table":
            self.tables.append(a.get("role") in ("presentation", "none"))        # a presentational table needs no header cells
        elif tag == "th" and self.tables:
            self.tables[-1] = True
        elif tag == "label":
            self._label_depth += 1
            if a.get("for"):
                self.label_for.add(a["for"])
        elif tag in ("input", "select", "textarea"):
            if a.get("type") not in ("hidden", "submit", "button", "image"):
                self.controls.append((a, self._label_depth > 0))
        elif tag == "img" and a.get("alt") is None:
            self.problems.append("an image has no alt text")
        elif tag == "svg":
            self._svg_depth += 1
            if not (a.get("aria-hidden") == "true" or a.get("aria-label") or a.get("aria-labelledby") or a.get("role") == "presentation"):
                self.problems.append("an svg has no accessible name (add role=img and aria-label, or aria-hidden)")
        elif tag == "a":
            self._link_text.append([a, ""])
        elif tag == "button":
            self._btn_text.append([a, ""])
        if tag == "form":
            f = {"id": a.get("id"), "submit": False}
            self.forms.append(f)
            self._form_open.append(f)
        if tag == "button" and a.get("type") in (None, "", "submit") or tag == "input" and a.get("type") in ("submit", "image"):
            if a.get("form"):
                self.assoc.add(a["form"])
            elif self._form_open:
                self._form_open[-1]["submit"] = True
        if a.get("tabindex") == "-1" and (tag in ("button", "select", "textarea") or tag == "a" and a.get("href") or tag == "input" and a.get("type") != "hidden"):
            self.problems.append(f"a <{tag}> is taken out of keyboard focus (tabindex=-1)")
        if a.get("role") in ("button", "link") and tag not in ("a", "button", "input") and a.get("tabindex") is None:
            self.problems.append(f"a <{tag} role={a['role']}> cannot be reached by keyboard (no tabindex)")
        if tag == "a" and (a.get("href") or "").startswith("#"):
            self.skip = True
        if a.get("id"):
            self.ids.append(a["id"])
        if "style" in a:
            self.problems.append(f"inline style attribute on <{tag}> (the content security policy blocks it: use a class)")
        if any(k.startswith("on") for k in a):
            self.problems.append(f"inline event handler on <{tag}>")
        if a.get("tabindex") and a["tabindex"].lstrip("-").isdigit() and int(a["tabindex"]) > 0:
            self.problems.append("a positive tabindex breaks the natural focus order")

    def handle_endtag(self, tag: str) -> None:
        if tag == "form" and self._form_open:
            self._form_open.pop()
        if tag == "title":
            self._in_title = False
        elif tag == "label":
            self._label_depth = max(0, self._label_depth - 1)
        elif tag == "svg":
            self._svg_depth = max(0, self._svg_depth - 1)
        elif tag == "a" and self._link_text:
            a, text = self._link_text.pop()
            if not text.strip() and not (a.get("aria-label") or a.get("title")):
                self.problems.append(f"a link has no text (href={a.get('href')})")
        elif tag == "button" and self._btn_text:
            a, text = self._btn_text.pop()
            if not text.strip() and not a.get("aria-label"):
                self.problems.append("a button has no text")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        for st in (self._link_text, self._btn_text):
            if st:
                st[-1][1] += data


def check_html(html: str) -> List[str]:
    p = _Page()
    p.feed(html)
    out = list(p.problems)
    if not p.lang:
        out.append("the page has no language (html lang)")
    if not p.title.strip():
        out.append("the page has no title")
    if not p.viewport:
        out.append("no viewport meta: the page will not scale on a phone")
    if p.headings.count(1) != 1:
        out.append(f"expected exactly one h1, found {p.headings.count(1)}")
    for prev, cur in zip(p.headings, p.headings[1:]):
        if cur > prev + 1:
            out.append(f"heading level jumps from h{prev} to h{cur}")
    for a, wrapped in p.controls:
        if not (wrapped or (a.get("id") and a["id"] in p.label_for) or a.get("aria-label") or a.get("aria-labelledby")):
            out.append(f"a form control has no label (name={a.get('name')})")
    for f in p.forms:
        if not f["submit"] and not (f["id"] and f["id"] in p.assoc):
            out.append("a form has no submit button, so a keyboard user cannot send it")
    dup = {i for i in p.ids if p.ids.count(i) > 1}
    if dup:
        out.append("duplicate ids: " + ", ".join(sorted(dup)))
    if not p.main:
        out.append("no main landmark")
    if not p.skip:
        out.append("no skip link to the main content")
    if p.scripts:
        out.append("the page contains inline script (the content security policy forbids it)")
    if not all(p.tables):
        out.append("a table has no header cells (th)")
    return out


# ---- colour contrast
def _rgb(h: str) -> Tuple[float, float, float]:
    h = h.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))                # type: ignore[return-value]


def _lum(h: str) -> float:
    r, g, b = [(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4) for c in _rgb(h)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: str, bg: str) -> float:
    a, b = sorted((_lum(fg), _lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def css_contrast_failures(css: str, minimum: float = 4.5, surfaces: Tuple[str, ...] = ("#ffffff", "#f6f7f9", "#f4f6f8", "#fff8e6", "#eef8ee", "#fdf1ef"), text: str = "#111111", on_button: str = "#ffffff") -> List[str]:
    """Every rule that sets a text colour: with its own background when it sets one, else against each surface the page uses. Returns the failing pairs."""
    bad: List[str] = []
    for sel, body in re.findall(r"([^{}@]+)\{([^{}]*)\}", css):
        col = re.search(r"(?<![-a-z])color:\s*(#[0-9a-fA-F]{3,6})", body)
        bg = re.search(r"background(?:-color)?:\s*(#[0-9a-fA-F]{3,6})", body)
        if not col and not bg:
            continue
        fg = col.group(1) if col else (on_button if ("button" in sel or ".btn" in sel) else text)        # button rules inherit the white text of the base button rule
        header_bg = re.search(r"header\{[^}]*background:(#[0-9a-fA-F]{3,6})", css)
        on = [bg.group(1)] if bg else ([header_bg.group(1)] if sel.strip().startswith("header") and header_bg else list(surfaces))
        for s in on:
            c = contrast(fg, s)
            if c < minimum:
                bad.append(f"{sel.strip()[:40]}: {fg} on {s} is {c:.2f}:1 (needs {minimum}:1)")
    return bad
