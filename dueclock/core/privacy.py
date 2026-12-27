"""Personal-data handling for buyers (F-048): a consent ledger, data-principal requests, export, erasure, retention.

Who the people are: the *buyers* (and their contacts) are the data principals; the supplier is the controller of their contact details, DueClock the
processor. What this module does about it:
- every grant and withdrawal of consent is an append-only ledger row (who, what purpose, which channel, when, on whose word);
- a buyer can ask, from their own page, to see their data, correct it, withdraw consent or have it erased; the owner has 30 days and a screen to act on it;
- erasure anonymises personal details (name, mobile, email, free-text notes, payer aliases) and keeps what the books and the limitation period require
  (invoice numbers, dates, amounts, GSTIN, payment records); the outcome says exactly what was kept and why;
- retention: short-lived technical data (page views, delivered webhooks, dismissed data checks) is deleted on a schedule.
It does not decide legal questions: whether a request must be granted in full against a retention duty is for the owner and their adviser.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

REQUEST_KINDS = ("access", "correction", "erasure", "withdraw")
RESPONSE_DAYS = 30
PURPOSES = {"payment_reminders": "Contact you about unpaid invoices"}
RETENTION_DAYS = {"buyer_page_views": 365, "delivered_webhooks": 30, "dead_webhooks": 90, "dismissed_data_checks": 365}
KEPT_ON_ERASURE = ("invoice numbers, dates and amounts, the buyer's GSTIN, payment and bank-match records (with the payer's name, UPI id and bank narration removed), evidence files (including files the buyer sent), accepted payment-terms agreements "
                   "(their exact text, the typed name and the phone ending that confirmed them) and the audit log: "
                   "accounting records and proof for the limitation period outrank an erasure request")


def due_at(created: str) -> str:
    return (datetime.fromisoformat(created) + timedelta(days=RESPONSE_DAYS)).isoformat(timespec="seconds")


def export_buyer(store, buyer_id: str) -> Dict[str, Any]:
    """Everything held about one buyer, for an access request."""
    b = store.get_buyer(buyer_id)
    if b is None:
        raise LookupError("buyer not found")
    invoices = [r for r in store.list_invoices(include_paid=True) if r["buyer_id"] == buyer_id]
    return {
        "buyer": {k: b.get(k) for k in ("name", "gstin", "mobile", "email", "preferred_channel", "consent_channels", "opt_in_at", "opted_out_at", "language")},
        "consent_ledger": store.consent_history(buyer_id),
        "invoices": [{"invoice_number": r["invoice_number"], "invoice_date": r["invoice_date"], "amount": r["amount_paise"] / 100, "outstanding": r["outstanding_paise"] / 100, "status": r["status"]} for r in invoices],
        "our_follow_ups_with_you": [{k: f[k] for k in ("at", "kind", "outcome", "note", "promised_date")} for f in store.followups(buyer_id)],
        "reminders": [{"invoice": r["invoice_number"], "step": e["step"], "channel": e.get("channel"), "status": e.get("status"), "sent_at": e.get("sent_at")} for r in invoices for e in store.events_for_steps(r["id"])],
        "activity_on_your_pages": [{"invoice": r["invoice_number"], "at": e["at"], "kind": e["kind"], "detail": e.get("payload")} for r in invoices for e in store.events_for_invoice(r["id"])],
        "evidence_files": [{"invoice": r["invoice_number"], "kind": x["kind"], "filename": x["filename"]} for r in invoices for x in store.list_evidence(r["id"])],
        "privacy_requests": [{k: r.get(k) for k in ("created_at", "kind", "note", "status", "outcome", "handled_at")} for r in store.list_privacy_requests(None) if r.get("buyer_id") == buyer_id],
        "payment_terms_agreements": [{k: o.get(k) for k in ("offered_at", "status", "text", "accepted_at", "accepted_name")} for o in store.list_terms(buyer_id)],
        "bank_payments_matched_to_you": [{k: c.get(k) for k in ("txn_date", "amount_paise", "utr", "narration", "payer_name", "payer_vpa")} for c in (store.get_credit(i) for i in store.credits_of_buyer(buyer_id)) if c],
        "purposes": PURPOSES, "retention": RETENTION_DAYS,
    }


def erase_buyer(store, buyer_id: str, actor: str) -> Dict[str, Any]:
    """Anonymise a buyer. Idempotent. Returns what was removed and what was kept."""
    b = store.get_buyer(buyer_id)
    if b is None:
        raise LookupError("buyer not found")
    with store.db.transaction():
        removed = store.anonymise_buyer(buyer_id)
        store.consent_record(buyer_id, "payment_reminders", "all", "erased", "privacy request", actor)
        store.audit(actor, "privacy.erase", buyer_id)
    return {"removed": removed, "kept": KEPT_ON_ERASURE}


def run_retention(store, now: Optional[datetime] = None) -> Dict[str, int]:
    now = now or datetime.now(timezone.utc)
    cut = lambda days: (now - timedelta(days=days)).isoformat(timespec="seconds")
    out = {
        "buyer_page_views": store.db.execute("DELETE FROM buyer_events WHERE tenant_id = ? AND kind = 'view' AND at < ?", (store.tid, cut(RETENTION_DAYS["buyer_page_views"]))),
        "delivered_webhooks": store.db.execute("DELETE FROM webhook_outbox WHERE tenant_id = ? AND status = 'sent' AND delivered_at < ?", (store.tid, cut(RETENTION_DAYS["delivered_webhooks"]))),
        "dead_webhooks": store.db.execute("DELETE FROM webhook_outbox WHERE tenant_id = ? AND status = 'dead' AND created_at < ?", (store.tid, cut(RETENTION_DAYS["dead_webhooks"]))),
        "dismissed_data_checks": store.db.execute("DELETE FROM anomalies WHERE tenant_id = ? AND status = 'dismissed' AND dismissed_at < ?", (store.tid, cut(RETENTION_DAYS["dismissed_data_checks"]))),
    }
    if any(out.values()):
        store.audit("system", "privacy.retention", json.dumps(out))
    return out


def register_csv(requests: List[Dict[str, Any]], today: str) -> str:
    """The grievance register: every request ever made, with its deadline and whether it was answered in time. No personal details beyond the buyer's business name."""
    import csv
    import io
    from .csvsafe import cell as _cell
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["request_id", "kind", "buyer", "received", "answer_by", "status", "closed_on", "days_to_close", "answered_in_time", "days_late_now", "outcome"])
    for r in requests:
        rec_, due, done = r["created_at"][:10], r["due_at"][:10], (r.get("handled_at") or "")[:10]
        d = lambda a, b: (datetime.fromisoformat(a) - datetime.fromisoformat(b)).days
        closed = r["status"] != "open"
        w.writerow([r["id"], r["kind"], _cell(r.get("buyer_name") or ""), rec_, due, r["status"], done, d(done, rec_) if closed and done else "",
                    ("yes" if done <= due else "no") if closed and done else "", d(today, due) if not closed and due < today else "", _cell((r.get("outcome") or "")[:200])])
    return buf.getvalue()
