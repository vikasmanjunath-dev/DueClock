"""Everything a business owns, in one zip of spreadsheets (T-061): the way out of the product. Six CSV files plus a short README. Text cells go through the one formula guard
(csvsafe) so a buyer named '=HYPERLINK(...)' stays text in Excel and Sheets. Buyer phone numbers and emails are included only when ``include_contacts`` is true (the owner)."""
from __future__ import annotations

import csv
import io
import zipfile
from typing import Any, Dict, List, Sequence

from .csvsafe import cell

FILES = ("invoices.csv", "buyers.csv", "adjustments.csv", "bank_credits.csv", "buyer_events.csv", "audit_log.csv")


def rupees(paise: Any) -> str:
    """Whole paise as a rupee string, with integer arithmetic only (no float rounding)."""
    p = int(paise or 0)
    sign = "-" if p < 0 else ""
    p = abs(p)
    return f"{sign}{p // 100}.{p % 100:02d}"


def _csv(headers: Sequence[str], rows: List[Sequence[Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(headers)
    for r in rows:
        w.writerow([cell(v) if v is not None else "" for v in r])
    return buf.getvalue()


def tables(store, include_contacts: bool) -> Dict[str, str]:
    d = store.export_rows(include_contacts)
    out: Dict[str, str] = {}
    out["invoices.csv"] = _csv(
        ["invoice_id", "invoice_number", "invoice_date", "delivery_date", "acceptance_date", "buyer", "buyer_gstin", "amount_rs", "outstanding_rs", "agreed_credit_days", "status", "promised_date", "paused"],
        [[r["id"], r["invoice_number"], r["invoice_date"], r["delivery_date"], r["acceptance_date"], r["buyer_name"], r["buyer_gstin"], rupees(r["amount_paise"]), rupees(r["outstanding_paise"]),
          r["agreed_credit_days"], r["status"], r["promised_date"], "yes" if r["paused"] else "no"] for r in d["invoices"]])
    bh = ["buyer_id", "name", "gstin", "pan", "has_written_agreement", "agreed_days", "agreement_from", "opt_in_at", "opted_out_at", "language", "created_at"] + (["mobile", "email"] if include_contacts else [])
    out["buyers.csv"] = _csv(bh, [[r["id"], r["name"], r["gstin"], r["pan"], "yes" if r["has_written_agreement"] else "no", r["agreed_days"], r["agreement_from"], r["opt_in_at"], r["opted_out_at"],
                                   r["language"], r["created_at"]] + ([r["mobile"], r["email"]] if include_contacts else []) for r in d["buyers"]])
    out["adjustments.csv"] = _csv(["id", "invoice_id", "kind", "event_date", "amount_rs", "source", "source_ref", "approximate", "note", "created_at"],
                                  [[r["id"], r["invoice_id"], r["kind"], r["event_date"], rupees(r["paise"]), r["source"], r["source_ref"], "yes" if r["approximate"] else "no", r["note"], r["created_at"]] for r in d["adjustments"]])
    out["bank_credits.csv"] = _csv(["id", "txn_date", "amount_rs", "utr", "narration", "payer_name", "payer_vpa", "source", "status", "matched_rs", "imported_at"],
                                   [[r["id"], r["txn_date"], rupees(r["amount_paise"]), r["utr"], r["narration"], r["payer_name"], r["payer_vpa"], r["source"], r["status"], rupees(r["matched_paise"]), r["imported_at"]] for r in d["bank_credits"]])
    out["buyer_events.csv"] = _csv(["invoice_id", "kind", "at", "detail"], [[r["invoice_id"], r["kind"], r["at"], r["payload"]] for r in d["buyer_events"]])
    out["audit_log.csv"] = _csv(["seq", "at", "actor", "action", "detail", "prev_hash", "entry_hash"],
                                [[r["seq"], r["at"], r["actor"], r["action"], r["detail"], r["prev_hash"], r["entry_hash"]] for r in d["audit"]])
    return out


def build_zip(store, include_contacts: bool, generated_on: str) -> bytes:
    files = tables(store, include_contacts)
    readme = (f"DueClock data export, {generated_on}.\r\n\r\nOne spreadsheet per kind of record; amounts are in rupees. "
              f"{'Buyer phone numbers and emails are included.' if include_contacts else 'Buyer phone numbers and emails are NOT included (owner only).'}\r\n"
              "Files: " + ", ".join(FILES) + "\r\nNot in this zip: proof files (download each invoice's evidence bundle), reminder history, proposed and accepted payment terms, and settings.\r\nThe audit log keeps its chain hashes so an auditor can check it was not edited.\r\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", readme)
        for name in FILES:
            z.writestr(name, files[name])
    return buf.getvalue()
