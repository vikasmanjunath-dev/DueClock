"""TReDS invoice package (F-043): which open invoices look ready to offer for financing on a TReDS platform, why the others are not, and an export for the owner.

TReDS platforms (RXIL, M1xchange, Invoicemart and others) each set their own onboarding, buyer acceptance and file formats, and DueClock has not been checked against
any of them. This module applies the conditions that are common to the model (an MSME supplier with a valid GSTIN, a buyer with a valid GSTIN, an undisputed invoice
not yet due, evidence of supply, a sensible tenor and size) and produces a neutral CSV for the owner to adapt. It cannot know whether the buyer is registered on a
platform or will accept the invoice: that is shown as a question for the owner, never assumed. Financing is a decision for the owner and the platform.
"""
from __future__ import annotations
from .money import rupees_sign

import csv

from .csvsafe import cell as _csv_cell
import io
import json
import zipfile
from datetime import date
from typing import Any, Dict, List

from . import gstin as G

DEFAULTS = {"min_amount": 10000.0, "max_tenor_days": 120, "min_days_to_due": 7}
COLUMNS = ["supplier_gstin", "supplier_udyam", "buyer_name", "buyer_gstin", "invoice_number", "invoice_date", "delivery_date", "due_date", "tenor_days", "amount_rs", "outstanding_rs", "acceptance_date", "evidence_kinds"]
_PROOF = {"POD", "EWAY_BILL"}


def assess(item: Dict[str, Any], supplier: Dict[str, Any], today: date, **opt: Any) -> Dict[str, Any]:
    """item: invoice_number, buyer, buyer_gstin, invoice_date, delivery_date, due_date, outstanding, amount, status, evidence_kinds, acceptance_date, open_problems. Returns {eligible, reasons, questions}."""
    o = {**DEFAULTS, **opt}
    why: List[str] = []
    if item["outstanding"] <= 0 or item["status"] == "PAID":
        why.append("Nothing is outstanding.")
    if item["status"] == "DISPUTED":
        why.append("The buyer has disputed it.")
    if item["outstanding"] < o["min_amount"]:
        why.append(f"Below the minimum size of {rupees_sign(o['min_amount'], 0)}.")
    due = date.fromisoformat(item["due_date"])
    if (due - today).days < o["min_days_to_due"]:
        why.append("Already due or due within " + str(o["min_days_to_due"]) + " days: platforms generally want time before the due date.")
    tenor = (due - date.fromisoformat(item["invoice_date"])).days
    if tenor > o["max_tenor_days"]:
        why.append(f"The credit period of {tenor} days is longer than {o['max_tenor_days']} days.")
    if not G.check(item.get("buyer_gstin"))["ok"]:
        why.append("The buyer's GSTIN is missing or not valid.")
    if not G.check(supplier.get("gstin"))["ok"]:
        why.append("Your own GSTIN is missing or not valid in the business profile.")
    if not supplier.get("udyam_number"):
        why.append("Your Udyam number is missing from the business profile.")
    if not _PROOF & set(item.get("evidence_kinds") or []):
        why.append("No proof of delivery or e-way bill is attached.")
    if item.get("open_problems"):
        why.append("An open data check says the delivery or invoice details disagree with the e-way bill.")
    return {"eligible": not why, "reasons": why,
            "questions": ["Is the buyer registered on the platform you will use?", "Will the buyer accept the invoice on the platform? Acceptance is the buyer's step."] if not why else []}


def package(items: List[Dict[str, Any]], supplier: Dict[str, Any], today: date, **opt: Any) -> bytes:
    """A zip: invoices.csv (eligible only), eligibility.json (every open invoice with its reasons), README.txt."""
    rows, report = [], []
    for it in items:
        a = assess(it, supplier, today, **opt)
        report.append({"invoice": it["invoice_number"], "buyer": it["buyer"], "outstanding": it["outstanding"], **a})
        if a["eligible"]:
            rows.append([supplier.get("gstin"), supplier.get("udyam_number"), it["buyer"], it.get("buyer_gstin"), it["invoice_number"], it["invoice_date"], it.get("delivery_date") or "", it["due_date"],
                         (date.fromisoformat(it["due_date"]) - date.fromisoformat(it["invoice_date"])).days, f"{it['amount']:.2f}", f"{it['outstanding']:.2f}", it.get("acceptance_date") or "", " ".join(it.get("evidence_kinds") or [])])
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    for r in rows:
        w.writerow([_csv_cell(c) for c in r])      # spreadsheet formula guard
    readme = (f"DueClock TReDS preparation, {today.isoformat()}\n\n{len(rows)} of {len(items)} open invoices look ready. invoices.csv lists them in a neutral layout; each platform has its own upload format, "
              "so copy the values across and follow the platform's own checks. eligibility.json explains every invoice that is not ready.\n\nNOT VERIFIED: no platform has accepted this layout. DueClock cannot tell "
              "whether your buyer is registered on a platform or will accept the invoice. This is not financial advice; the decision to finance an invoice is yours and the platform's.\n")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("invoices.csv", buf.getvalue())
        z.writestr("eligibility.json", json.dumps({"as_of": today.isoformat(), "settings": {**DEFAULTS, **opt}, "invoices": report}, indent=2))
        z.writestr("README.txt", readme)
    return out.getvalue()
