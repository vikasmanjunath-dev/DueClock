"""Data-quality checks on what Tally sends (F-034). Pure functions: they describe suspicious changes; the store records them for the owner to review.

A finding is a prompt to look, never a verdict: Tally data is the owner's own books, and every kind here has an innocent explanation (a
correction, a re-issued bill, a genuine repeat order). Findings are deduplicated by a reference so the same issue is not re-reported on every sync.
"""
from __future__ import annotations
from .money import rs

import hashlib
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Tuple

KINDS = {
    "AMOUNT_CHANGED": "The invoice amount changed after it was first seen.",
    "TALLY_PAYMENT_CHECK": "Payments read from Tally add up to more than Tally shows as paid. Open the bill and remove the wrong one under Payments and adjustments.",
    "BALANCE_INCREASED": "The outstanding balance went up (a payment reversed, or the bill was re-opened).",
    "DATE_CHANGED": "The invoice date changed.",
    "NUMBER_CHANGED": "The invoice number changed.",
    "BUYER_CHANGED": "The bill now belongs to a different buyer.",
    "FUTURE_DATED": "The invoice is dated in the future.",
    "LATE_ENTRY": "A new invoice arrived dated long ago (entered late, or back-dated).",
    "DUPLICATE_SUSPECT": "Same buyer, amount and date as another open invoice with a different number.",
    "DUPLICATE_NUMBER": "The same invoice number appears twice for this buyer.",
    "GSTIN_INVALID": "The buyer's GSTIN in Tally is not a valid number (typing mistake or wrong field); it is not used for anything but is worth fixing in Tally.",
    "EWB_DELIVERY_BEFORE_DISPATCH": "Tally's delivery date is before the e-way bill was generated, so the goods cannot have been delivered then.",
    "EWB_DOC_DATE_DIFFERS": "The invoice date on the e-way bill differs from the invoice date in Tally.",
    "EWB_BUYER_GSTIN_DIFFERS": "The buyer's GSTIN on the e-way bill differs from the one in Tally.",
    "BUYER_SAME_GSTIN": "Two buyer names in Tally carry the same GSTIN: probably one business entered twice, so its dues, statements and reminders are split in two.",
    "BUYER_SAME_PAN": "Two buyers have different GSTINs but the same PAN: branches of one company. DueClock treats them separately; concentration figures understate the exposure to that company.",
    "NUMBER_REUSED": "The same invoice number is used for different buyers.",
}
LATE_ENTRY_DAYS = 90


def ref(kind: str, key: str) -> str:
    return hashlib.sha256(f"{kind}|{key}".encode()).hexdigest()[:24]


def _inr(paise: int) -> str:
    return rs(paise / 100)


def classify_change(old: Dict[str, Any], new: Dict[str, Any], amount_known: bool = True) -> List[Tuple[str, str, str]]:
    """old: amount_paise, outstanding_paise, invoice_date, invoice_number, buyer_id. new: same keys (pending as outstanding_paise). Returns [(kind, detail, key)]."""
    out: List[Tuple[str, str, str]] = []
    if amount_known and old["amount_paise"] != new["amount_paise"]:
        out.append(("AMOUNT_CHANGED", f"{_inr(old['amount_paise'])} to {_inr(new['amount_paise'])}", f"{old['amount_paise']}>{new['amount_paise']}"))
    if new["outstanding_paise"] > old["outstanding_paise"]:
        out.append(("BALANCE_INCREASED", f"outstanding {_inr(old['outstanding_paise'])} to {_inr(new['outstanding_paise'])}", f"{old['outstanding_paise']}>{new['outstanding_paise']}"))
    if old["invoice_date"] != new["invoice_date"]:
        out.append(("DATE_CHANGED", f"{old['invoice_date']} to {new['invoice_date']}", f"{old['invoice_date']}>{new['invoice_date']}"))
    if old["invoice_number"] != new["invoice_number"]:
        out.append(("NUMBER_CHANGED", f"{old['invoice_number']} to {new['invoice_number']}", f"{old['invoice_number']}>{new['invoice_number']}"))
    if old["buyer_id"] != new["buyer_id"]:
        out.append(("BUYER_CHANGED", "buyer on the bill changed", f"{old['buyer_id']}>{new['buyer_id']}"))
    return out


def classify_new(rec: Dict[str, Any], today: date, initial_import: bool) -> List[Tuple[str, str, str]]:
    d = date.fromisoformat(rec["invoice_date"])
    out: List[Tuple[str, str, str]] = []
    if d > today + timedelta(days=1):
        out.append(("FUTURE_DATED", f"dated {d.isoformat()}", d.isoformat()))
    g = (rec.get("buyer_gstin") or "").strip()
    if g:
        from . import gstin as _g
        res = _g.check(g)
        if not res["ok"]:
            out.append(("GSTIN_INVALID", f"{g.upper()}: {res['reasons'][0]}", "gstin|" + g.upper()))
    if not initial_import and d < today - timedelta(days=LATE_ENTRY_DAYS):
        out.append(("LATE_ENTRY", f"dated {d.isoformat()}, arrived {today.isoformat()}", d.isoformat()))
    return out


def find_duplicates(rows: Iterable[Dict[str, Any]]) -> List[Tuple[str, str, str, str]]:
    """rows: open invoices (id, invoice_number, invoice_date, buyer_id, amount_paise). Returns [(invoice_id, kind, detail, key)]."""
    rows = list(rows)
    out: List[Tuple[str, str, str, str]] = []
    same = defaultdict(list)
    for r in rows:
        same[(r["buyer_id"], r["amount_paise"], r["invoice_date"])].append(r)
    for (_, amt, dt), grp in same.items():
        nums = {g["invoice_number"] for g in grp}
        if len(grp) > 1 and len(nums) > 1:
            first = sorted(grp, key=lambda g: g["invoice_number"])[0]
            for g in grp:
                if g is not first:
                    out.append((g["id"], "DUPLICATE_SUSPECT", f"{g['invoice_number']} matches {first['invoice_number']}: {_inr(amt)} on {dt}", f"{first['id']}|{g['id']}"))
    by_num = defaultdict(list)
    for r in rows:
        by_num[r["invoice_number"].strip().lower()].append(r)
    for num, grp in by_num.items():
        buyers = {g["buyer_id"] for g in grp}
        if len(grp) > 1 and len(buyers) == 1:
            for g in sorted(grp, key=lambda g: g["id"])[1:]:
                out.append((g["id"], "DUPLICATE_NUMBER", f"{g['invoice_number']} appears {len(grp)} times for this buyer", f"{num}|{g['id']}"))
        elif len(buyers) > 1:
            for g in sorted(grp, key=lambda g: g["id"])[1:]:
                out.append((g["id"], "NUMBER_REUSED", f"{g['invoice_number']} is used for {len(buyers)} different buyers", f"{num}|{g['id']}"))
    return out


def find_buyer_overlaps(buyers: Iterable[Dict[str, Any]]) -> List[Tuple[str, str, str, str]]:
    """buyers: {id, name, gstin, invoice_id} for buyers with open invoices (invoice_id is where the finding is attached). Valid GSTINs only. [(invoice_id, kind, detail, key)]."""
    from . import gstin as _g
    by_g: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for b in buyers:
        g = (b.get("gstin") or "").strip().upper()
        if g and _g.check(g)["ok"]:
            by_g[g].append(b)
    out: List[Tuple[str, str, str, str]] = []
    for g, grp in by_g.items():
        names = sorted({b["id"]: b for b in grp}.values(), key=lambda b: b["id"])
        if len(names) > 1:
            first = names[0]
            for b in names[1:]:
                out.append((b["invoice_id"], "BUYER_SAME_GSTIN", f"{b['name']} and {first['name']} share GSTIN {g}", f"{g}|{b['id']}"))
    by_pan: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    for g, grp in by_g.items():
        by_pan[g[2:12]][g] = sorted(grp, key=lambda b: b["id"])[0]
    for pan, gs in by_pan.items():
        if len(gs) > 1:
            ordered = sorted(gs.items())
            for g, b in ordered[1:]:
                out.append((b["invoice_id"], "BUYER_SAME_PAN", f"{b['name']} ({g}) and {ordered[0][1]['name']} ({ordered[0][0]}) share PAN {pan}", f"{pan}|{g}"))
    return out
