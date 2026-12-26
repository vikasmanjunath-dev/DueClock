"""A small deterministic PDF writer for printed notices (F-060): letterhead, wrapped text, page numbers, a draft warning in the footer. No dependency, no fonts to
embed (the standard Helvetica pair), no dates or random ids, so the same text always gives the same bytes and the file hash can be recorded. Text outside Latin-1 / Windows-1252
is replaced with '?' rather than guessed at; Indian-language scripts need embedded fonts and are not supported here.
"""
from __future__ import annotations

import hashlib
from typing import List, Sequence

_W = {" ": 278, "!": 278, '"': 355, "#": 556, "$": 556, "%": 889, "&": 667, "'": 191, "(": 333, ")": 333, "*": 389, "+": 584, ",": 278, "-": 333, ".": 278, "/": 278, ":": 278, ";": 278,
      "<": 584, "=": 584, ">": 584, "?": 556, "@": 1015, "[": 278, "\\": 278, "]": 278, "^": 469, "_": 556, "`": 333, "{": 334, "|": 260, "}": 334, "~": 584}
_W.update({c: 556 for c in "0123456789"})
_W.update(dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611))))
_W.update(dict(zip("abcdefghijklmnopqrstuvwxyz", (556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500))))
PAGE_W, PAGE_H, MARGIN, LEAD = 595, 842, 56, 14.5


def _clean(t: str) -> str:
    return t.encode("cp1252", "replace").decode("cp1252").replace("\r", "")


def width(text: str, size: float, bold: bool = False) -> float:
    return sum(_W.get(c, 556) for c in text) * size / 1000 * (1.04 if bold else 1)


def wrap(text: str, size: float, max_w: float) -> List[str]:
    out: List[str] = []
    for para in text.split("\n"):
        if not para.strip():
            out.append("")
            continue
        line = ""
        for word in para.split(" "):
            while width(word, size) > max_w:                                  # a single very long word (a URL, an invoice number) is cut rather than run off the page
                k = max(1, int(len(word) * max_w / width(word, size)))
                if line:
                    out.append(line)
                    line = ""
                out.append(word[:k])
                word = word[k:]
            trial = (line + " " + word) if line else word
            if width(trial, size) <= max_w:
                line = trial
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render(letterhead: Sequence[str], title: str, body: str, footer: str = "") -> bytes:
    head, title, body, footer = [_clean(x) for x in letterhead], _clean(title), _clean(body), _clean(footer)
    max_w = PAGE_W - 2 * MARGIN
    foot_lines = wrap(footer, 8, max_w) if footer else []
    bottom = MARGIN + 14 * (len(foot_lines) + 1)
    pages: List[List[str]] = []
    cur: List[str] = []
    y = PAGE_H - MARGIN

    def newpage() -> None:
        nonlocal cur, y
        if cur:
            pages.append(cur)
        cur, y = [], PAGE_H - MARGIN

    def put(txt: str, size: float, bold: bool = False, gap: float = LEAD, gray: bool = False) -> None:
        nonlocal y
        if y - gap < bottom:
            newpage()
        y -= gap
        if txt:
            cur.append(f"{'0.35 g' if gray else '0 g'} BT /{'F2' if bold else 'F1'} {size} Tf {MARGIN} {y:.1f} Td ({_esc(txt)}) Tj ET")
    for i, h in enumerate(head):
        for ln in wrap(h, 15 if i == 0 else 9, max_w):
            put(ln, 15 if i == 0 else 9, bold=(i == 0), gap=20 if i == 0 else 11, gray=(i > 0))
    if head:
        y -= 4
        cur.append(f"0.6 G 0.6 w {MARGIN} {y:.1f} m {PAGE_W - MARGIN} {y:.1f} l S")
        y -= 8
    for ln in wrap(title, 13, max_w):
        put(ln, 13, bold=True, gap=22)
    for ln in wrap(body, 11, max_w):
        put(ln, 11)
    newpage()
    pages = pages or [[]]
    n = len(pages)
    for i, ops in enumerate(pages, 1):
        ops.extend(f"0.45 g BT /F1 8 Tf {MARGIN} {MARGIN + 14 * (len(foot_lines) - k):.1f} Td ({_esc(t)}) Tj ET" for k, t in enumerate(foot_lines))
        ops.append(f"0.45 g BT /F1 8 Tf {PAGE_W - MARGIN - 50} {MARGIN - 14:.1f} Td (Page {i} of {n}) Tj ET")
    objs: List[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{' '.join(f'{5 + 2 * i} 0 R' for i in range(n))}] /Count {n} >>".encode(),
                         b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    for i, ops in enumerate(pages):
        stream = "\n".join(ops).encode("cp1252", "replace")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] /Contents {6 + 2 * i} 0 R /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>".encode())
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    objs.append(f"<< /Title ({_esc(title[:100])}) /Producer (DueClock) >>".encode())
    out = b"%PDF-1.4\n"
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + "".join(f"{o:010d} 00000 n \n" for o in offs).encode()
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info {len(objs)} 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()
