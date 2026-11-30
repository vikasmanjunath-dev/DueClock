"""GSTIN checks (F-041), offline: format, state code, the PAN inside, and the check character (mod-36 over the first 14 characters).

This proves a number is well formed, not that it is registered or active: only the GST portal can say that, and DueClock does not call it.
A well-formed number can still belong to someone else; an ill-formed one is always a typing or export mistake.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
FORMAT = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
PAN_FORMAT = re.compile(r"^[A-Z]{5}\d{4}[A-Z]$")
# GST state and union-territory codes in use (01-38, plus 97 other territory and 99 centre jurisdiction)
STATE_CODES = {f"{n:02d}" for n in range(1, 39)} | {"97", "99"}
# the 4th PAN character says what kind of taxpayer it is
PAN_HOLDER = {"P": "individual", "C": "company", "H": "Hindu undivided family", "F": "firm or LLP", "A": "association of persons", "T": "trust", "B": "body of individuals", "L": "local authority", "J": "artificial juridical person", "G": "government"}


def check_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        p = _ALPHABET.index(ch) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36
    return _ALPHABET[(36 - total % 36) % 36]


def check(gstin: Optional[str]) -> Dict[str, Any]:
    """{'ok': bool, 'reasons': [...], 'state': code, 'pan': PAN, 'holder': kind}. Reasons are plain sentences for the person typing."""
    g = (gstin or "").strip().upper()
    reasons: List[str] = []
    if not g:
        return {"ok": False, "reasons": ["No GSTIN given."], "state": None, "pan": None, "holder": None}
    if len(g) != 15:
        reasons.append(f"A GSTIN has 15 characters; this has {len(g)}.")
    elif not FORMAT.match(g):
        reasons.append("The pattern is wrong: 2 digits (state), 10 characters of PAN, a digit or letter, the letter Z, then a check character.")
    else:
        if g[:2] not in STATE_CODES:
            reasons.append(f"{g[:2]} is not a GST state code.")
        if not PAN_FORMAT.match(g[2:12]):
            reasons.append("The PAN inside the GSTIN is malformed.")
        if check_char(g[:14]) != g[14]:
            reasons.append(f"The last character should be {check_char(g[:14])}: this looks like a typing mistake in the number.")
    ok = not reasons
    return {"ok": ok, "reasons": reasons, "state": g[:2] if ok else None, "pan": g[2:12] if ok else None, "holder": PAN_HOLDER.get(g[5]) if ok else None}


def fix_check_char(first14: str) -> str:
    """Test and fixture helper: the valid 15-character number for these 14 characters."""
    return first14 + check_char(first14)
