"""Review ledger for Hindi and Kannada text (F-010).

A sign-off is tied to a hash of the exact strings (buyer page, dispute reasons, month names, WhatsApp bodies) for that language. Edit any
string and the sign-off no longer matches, so the language drops back to 'draft' until it is reviewed again. In production
(DUECLOCK_ENV=production) only reviewed languages are offered to buyers and used for WhatsApp; DUECLOCK_ALLOW_UNREVIEWED_LANGS=1 overrides.

    python -m dueclock.core.language_review status
    python -m dueclock.core.language_review sheet hi hi_review.xlsx          # every string, for the reviewer
    python -m dueclock.core.language_review sign hi --reviewer "Name" --role native --date 2026-12-01
    python -m dueclock.core.language_review sign hi --reviewer "CA Name" --role tax --date 2026-12-01
Roles: ``native`` (required to approve a non-English language) and ``tax`` (the MSMED / Section 43B(h) sentences; shown in status).
Ledger file: DUECLOCK_LANG_REVIEWS_FILE or dueclock/core/language_reviews.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import date
from typing import Any, Dict, List, Tuple

from . import i18n

ROLES = ("native", "tax")
LEDGER_DEFAULT = os.path.join(os.path.dirname(__file__), "language_reviews.json")
_TAXISH = ("msmed", "interest", "43b", "deduct", "statutory", "act ", "section", "gst", "tax")


def strings(lang: str) -> List[Tuple[str, str, str]]:
    """(key, English, text in ``lang``) for every translated string, in a stable order."""
    idx = i18n.LANGS.index(lang)
    out = [(f"page.{k}", v[0], v[idx]) for k, v in sorted(i18n._S.items())]
    out += [(f"reason.{k}", v[0], v[idx]) for k, v in sorted(i18n._REASONS.items())]
    out += [(f"month.{n + 1}", i18n.MONTHS["en"][n], i18n.MONTHS[lang][n]) for n in range(12)]
    out += [(f"wa.{k}", v["en"], v[lang]) for k, v in sorted(i18n.WA_BODIES.items()) if lang in v]
    return out


def text_hash(lang: str) -> str:
    return hashlib.sha256(json.dumps(strings(lang), ensure_ascii=False).encode()).hexdigest()[:16]


def is_tax_sentence(english: str) -> bool:
    low = english.lower()
    return any(w in low for w in _TAXISH)


def _path() -> str:
    return os.environ.get("DUECLOCK_LANG_REVIEWS_FILE") or LEDGER_DEFAULT


def load() -> List[Dict[str, Any]]:
    p = _path()
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def sign(lang: str, reviewer: str, role: str, on: str) -> Dict[str, Any]:
    if lang not in i18n.LANGS or lang == "en":
        raise ValueError("language must be hi or kn")
    if role not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}")
    if not reviewer.strip():
        raise ValueError("reviewer name is required")
    date.fromisoformat(on)
    entry = {"lang": lang, "role": role, "reviewer": reviewer.strip(), "date": on, "text_hash": text_hash(lang), "strings": len(strings(lang))}
    rows = [r for r in load() if not (r["lang"] == lang and r["role"] == role)] + [entry]
    with open(_path(), "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)
    return entry


def status(lang: str) -> Dict[str, Any]:
    cur = text_hash(lang)
    by_role = {role: next((r for r in load() if r["lang"] == lang and r["role"] == role), None) for role in ROLES}
    def state(r):
        return "missing" if r is None else ("current" if r["text_hash"] == cur else "STALE (text changed since review)")
    return {"lang": lang, "native": state(by_role["native"]), "tax": state(by_role["tax"]), "approved": by_role["native"] is not None and by_role["native"]["text_hash"] == cur,
            "reviewer": (by_role["native"] or {}).get("reviewer", ""), "text_hash": cur}


def reviewed_languages() -> Tuple[str, ...]:
    return ("en",) + tuple(l for l in i18n.LANGS if l != "en" and status(l)["approved"])


def gate_active(env=None) -> bool:
    env = os.environ if env is None else env
    return env.get("DUECLOCK_ENV", "").lower() == "production" and env.get("DUECLOCK_ALLOW_UNREVIEWED_LANGS") != "1"


def offered_languages(env=None) -> Tuple[str, ...]:
    """Languages a buyer may be shown: everything outside production, reviewed ones only inside it."""
    return reviewed_languages() if gate_active(env) else i18n.LANGS


def build_sheet(lang: str, path: str) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, PatternFill
    wb = Workbook(); ws = wb.active; ws.title = "Strings"
    ws.append(["Key", "English", i18n.LANG_NAMES[lang], "Tax sentence?", "REVIEWER: OK / Fix", "REVIEWER: corrected text"])
    fill = PatternFill("solid", fgColor="FFF8DC")
    for k, en, tx in strings(lang):
        ws.append([k, en, tx, "yes" if is_tax_sentence(en) else "", None, None])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        row[4].fill = row[5].fill = fill
    for col, w in zip("ABCDEF", (16, 60, 60, 10, 16, 60)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    meta = wb.create_sheet("meta"); meta["A1"], meta["B1"] = "text_hash", text_hash(lang); meta.sheet_state = "hidden"
    wb.save(path)
    return path


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="language_review")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    s = sub.add_parser("sheet"); s.add_argument("lang"); s.add_argument("path")
    g = sub.add_parser("sign"); g.add_argument("lang"); g.add_argument("--reviewer", required=True); g.add_argument("--role", required=True); g.add_argument("--date", required=True)
    a = p.parse_args(argv)
    if a.cmd == "status":
        for l in ("hi", "kn"):
            print(json.dumps(status(l), ensure_ascii=False))
        return 0
    if a.cmd == "sheet":
        print("wrote", build_sheet(a.lang, a.path))
        return 0
    try:
        print(json.dumps(sign(a.lang, a.reviewer, a.role, a.date), ensure_ascii=False))
    except ValueError as e:
        print("refused:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
