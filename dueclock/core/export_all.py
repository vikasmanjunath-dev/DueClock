"""Everything a business owns, in one zip (T-061): the way out of the product. Spreadsheets for the records, the evidence files as uploaded, and a short README. Text cells go through
the one formula guard (csvsafe) so a buyer named '=HYPERLINK(...)' stays text in Excel and Sheets. Buyer phone numbers, emails and the files themselves are included only when
``include_contacts`` is true (the owner). Not exported, on purpose: see NOT_EXPORTED."""
from __future__ import annotations

import csv
import io
import zipfile
from typing import Any, Dict, List, Sequence

from .csvsafe import cell

FILES = ("invoices.csv", "buyers.csv", "adjustments.csv", "bank_credits.csv", "matches.csv", "reminders.csv", "buyer_events.csv", "followups.csv", "consent.csv", "agreements.csv",
         "privacy_requests.csv", "evidence.csv", "business.csv", "audit_log.csv")
MAX_EVIDENCE_BYTES = 200 * 1024 * 1024          # the zip is built in memory; past this the files are listed in evidence.csv and fetched one by one

# Every table is either in the export or listed here with the reason (test_export_coverage.py).
NOT_EXPORTED = {
    "sync_runs": "connector run history", "tenant_settings": "product settings and internal markers", "payer_aliases": "learnt bank-matching hints",
    "buyer_links": "access links; a copy would let anyone open the pages", "terms_otps": "one-time codes", "webhook_endpoints": "holds signing secrets",
    "webhook_outbox": "delivery queue", "approvals": "decisions are in the audit log", "anomalies": "data-check prompts, recomputed from the records",
    "extractions": "machine readings of the evidence files", "snapshots": "daily totals, recomputed from the records",
    "tally_batches": "Tally export bookkeeping", "tally_batch_rows": "Tally export bookkeeping",
    "stopped_numbers": "keyed hashes of numbers that said stop; the numbers themselves are not held",
}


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


def _plain(rows: List[Dict[str, Any]], columns: Sequence[str]) -> str:
    return _csv(columns, [[r.get(c) for c in columns] for r in rows])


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
    out["followups.csv"] = _plain(d["followups"], ["buyer_id", "at", "kind", "outcome", "note", "promised_date", "next_date", "invoice_numbers", "actor"])
    out["matches.csv"] = _plain(d["matches"], ["id", "credit_id", "status", "method", "allocations", "created_at", "confirmed_at", "confirmed_by"])
    out["reminders.csv"] = _plain(d["reminders"], ["invoice_id", "step", "channel", "status", "language", "attempts", "created_at", "sent_at", "delivered_at", "read_at", "error"] + (["recipient"] if include_contacts else []))
    out["consent.csv"] = _plain(d["consent"], ["buyer_id", "purpose", "channel", "action", "source", "actor", "at"])
    out["agreements.csv"] = _plain(d["agreements"], ["id", "buyer_id", "days", "status", "text", "text_sha256", "offered_by", "offered_at", "accepted_at", "accepted_name"])
    out["privacy_requests.csv"] = _plain(d["privacy_requests"], ["id", "buyer_id", "kind", "note", "status", "created_at", "due_at", "handled_by", "handled_at", "outcome"])
    out["evidence.csv"] = _plain(d["evidence"], ["id", "invoice_id", "kind", "filename", "size", "sha256", "note", "uploaded_by", "uploaded_at"])
    out["business.csv"] = _plain(d["supplier"], ["business_name", "gstin", "udyam_number", "category", "activity", "udyam_registration_date", "upi_vpa", "phone", "email", "updated_at"])
    out["audit_log.csv"] = _csv(["seq", "at", "actor", "action", "detail", "prev_hash", "entry_hash"],
                                [[r["seq"], r["at"], r["actor"], r["action"], r["detail"], r["prev_hash"], r["entry_hash"]] for r in d["audit"]])
    return out


def _add_evidence(store, z: zipfile.ZipFile) -> None:
    used, left_out = 0, []
    for row in store.export_rows(False)["evidence"]:
        if used + row["size"] > MAX_EVIDENCE_BYTES:
            left_out.append(row["id"])
            continue
        used += row["size"]
        z.writestr(f"evidence/{row['id']}_{row['filename']}", store.get_evidence(row["id"])["data"])
    if left_out:
        z.writestr("evidence/NOT_INCLUDED.txt", "Too large for one download. Fetch these from the invoice pages (ids as in evidence.csv):\r\n" + "\r\n".join(left_out) + "\r\n")


def build_zip(store, include_contacts: bool, generated_on: str) -> bytes:
    files = tables(store, include_contacts)
    readme = (f"DueClock data export, {generated_on}.\r\n\r\nOne spreadsheet per kind of record; amounts are in rupees. "
              f"{'Buyer phone numbers and emails are included.' if include_contacts else 'Buyer phone numbers and emails are NOT included (owner only).'}\r\n"
              "Files: " + ", ".join(FILES) + ".\r\n" + ("The uploaded files are in the evidence folder, named by the id in evidence.csv.\r\n" if include_contacts else "") + "The audit log keeps its chain hashes so an auditor can check it was not edited.\r\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", readme)
        for name in FILES:
            z.writestr(name, files[name])
        if include_contacts:
            _add_evidence(store, z)
    return buf.getvalue()
