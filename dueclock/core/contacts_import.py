"""Bulk contact details for buyers: a CSV of name, mobile and email (many Tally companies have no buyer mobiles) matched to the buyers DueClock already knows.

Nothing is applied by the preview. A number or email already on file is only replaced when the person asks to overwrite. Importing a number never opts the buyer in to reminders:
consent is a separate, recorded step (G2 in goals.md). Matching is by buyer name exactly (case and spacing ignored); a name that fits two buyers (same name, different GSTIN) is
listed as ambiguous and skipped, never guessed.
"""
from __future__ import annotations

import csv
import io
import re
from typing import Any, Dict, List

from .channels import valid_email
from .messaging import normalize_mobile
from .names import buyer_key, legacy_key

MAX_ROWS = 2000
HEADERS = {"name": ("buyer", "buyer name", "party", "party name", "customer", "customer name", "name", "ledger", "ledger name", "party s name", "name of ledger", "buyer s name", "customer s name"),
           "mobile": ("mobile", "mobile no", "mobile number", "phone", "phone no", "phone number", "whatsapp", "whatsapp no", "contact", "contact no", "phone mobile no", "mobile phone", "contact number", "whatsapp number", "cell", "cell no"),
           "email": ("email", "e mail", "email id", "email address")}


def _h(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split())


def _columns(headers: List[str]) -> Dict[str, int]:
    norm = [_h(h) for h in headers]
    out: Dict[str, int] = {}
    for field, words in HEADERS.items():
        for w in words:
            if w in norm and norm.index(w) not in out.values():
                out[field] = norm.index(w)
                break
    return out


def plan(text: str, buyers: List[Dict[str, Any]], overwrite: bool = False) -> Dict[str, Any]:
    """buyers: id, name, name_key, mobile, email (decrypted). Returns {'rows': [...], 'counts': {...}, 'error': str|None}. Row status: update, same, conflict (differs, kept unless overwrite), invalid, unmatched, ambiguous."""
    try:
        reader = list(csv.reader(io.StringIO((text or "")[:500_000].lstrip("﻿"))))
    except csv.Error as e:
        return {"rows": [], "counts": {}, "error": f"The file could not be read as CSV ({e}). Check for an unclosed quote."}
    if not reader:
        return {"rows": [], "counts": {}, "error": "The file is empty."}
    cols = _columns(reader[0])
    if "name" not in cols or not ({"mobile", "email"} & set(cols)):
        return {"rows": [], "counts": {}, "error": "The first row must name a buyer column and a mobile or email column (for example: Buyer, Mobile, Email)."}
    by_key: Dict[str, List[Dict[str, Any]]] = {}
    for b in buyers:
        by_key.setdefault(b["name_key"], []).append(b)
    rows: List[Dict[str, Any]] = []
    for n, r in enumerate(reader[1:MAX_ROWS + 1], start=2):
        if not any(c.strip() for c in r):
            continue
        get = lambda f: (r[cols[f]].strip() if f in cols and cols[f] < len(r) else "")
        name, raw_mobile, raw_email = get("name"), get("mobile"), get("email")
        row: Dict[str, Any] = {"row": n, "name": name, "mobile": None, "email": None, "status": "", "reason": "", "buyer_id": None, "changes": {}}
        mobile, email = normalize_mobile(raw_mobile) if raw_mobile else None, raw_email.lower() if raw_email else None
        if raw_mobile and mobile is None:
            row.update(status="invalid", reason="mobile number is not a valid Indian mobile")
        elif email and not valid_email(email):
            row.update(status="invalid", reason="email address is not valid")
        elif not name or not (mobile or email):
            row.update(status="invalid", reason="needs a name and a mobile or email")
        else:
            hits = by_key.get(buyer_key(name)) or by_key.get(legacy_key(name), [])          # match names the way the Tally sync does
            if not hits:
                row.update(status="unmatched", reason="no buyer with this name")
            elif len(hits) > 1:
                row.update(status="ambiguous", reason=f"{len(hits)} buyers share this name (different GSTINs): not guessed")
            else:
                b = hits[0]
                row.update(buyer_id=b["id"], mobile=mobile, email=email)
                changes, conflicts = {}, []
                for f, new in (("mobile", mobile), ("email", email)):
                    old = b.get(f)
                    held = (normalize_mobile(old) or old) if f == "mobile" else (old or "").lower() or None          # the same number typed differently is not a change
                    if new and new != held:
                        if old and not overwrite:
                            conflicts.append(f)
                        else:
                            changes[f] = new
                row["changes"] = changes
                row["status"] = "update" if changes else ("conflict" if conflicts else "same")
                if conflicts:
                    row["reason"] = "already has " + " and ".join(conflicts) + " on file; tick overwrite to replace"
        rows.append(row)
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"rows": rows, "counts": counts, "error": None, "truncated": len(reader) - 1 > MAX_ROWS}


def apply(store: Any, p: Dict[str, Any], actor: str) -> int:
    """Write the planned changes (status update only). Returns how many buyers were changed."""
    n = 0
    for r in p["rows"]:
        if r["status"] == "update" and r["changes"]:
            n += 1 if store.set_buyer_contact_fields(r["buyer_id"], r["changes"].get("mobile"), r["changes"].get("email")) else 0
    store.audit(actor, "contacts.import", f"{n} buyer(s) updated; counts {p['counts']}")
    return n
