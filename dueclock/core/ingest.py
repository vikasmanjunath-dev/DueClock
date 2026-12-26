"""Idempotent connector sync: validate each record, upsert buyers and invoices, log the run.

A bad record never fails the whole sync; it is counted and reported. Running the same payload twice
changes nothing. The seller-controlled 'written agreement' flag lives on the buyer and is never
overwritten by Tally data.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, ValidationError

from .limits import MAX_RUPEES, BoundedDate
from .metrics import REGISTRY

from .store import TenantStore, now_iso

MAX_RECORDS = 5000


class SyncRecord(BaseModel):
    guid: Optional[str] = Field(default=None, max_length=200)                    # lengths: a value past ~2.7 KB cannot be indexed on PostgreSQL and failed the whole sync (B-049)
    invoice_number: str = Field(min_length=1, max_length=100)
    invoice_date: BoundedDate
    delivery_date: Optional[BoundedDate] = None
    buyer_name: str = Field(min_length=1, max_length=300)
    buyer_gstin: Optional[str] = Field(default=None, max_length=15)
    buyer_mobile: Optional[str] = Field(default=None, max_length=30)
    buyer_email: Optional[str] = Field(default=None, max_length=254)
    amount: float = Field(gt=0, le=MAX_RUPEES, allow_inf_nan=False)
    pending_amount: float = Field(ge=0, le=MAX_RUPEES, allow_inf_nan=False)
    agreed_credit_days: int = Field(default=0, ge=0, le=3650)
    amount_known: bool = True      # False when the source gives only the pending balance


def invoice_key(rec: SyncRecord) -> str:
    if rec.guid:
        return rec.guid.strip()
    raw = f"{rec.invoice_number.strip().lower()}|{' '.join(rec.buyer_name.lower().split())}|{rec.invoice_date.isoformat()}"
    return "h_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:24]


def ingest_sync(store: TenantStore, payload: Dict[str, Any], today=None) -> Dict[str, Any]:
    started = now_iso()
    store.today = today                                     # the server's idea of today (tests inject one); None means the wall clock
    raw_records: List[Dict[str, Any]] = payload.get("records") or []
    if len(raw_records) > MAX_RECORDS:
        raise ValueError(f"too many records in one sync (max {MAX_RECORDS})")
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    errors: List[Dict[str, Any]] = []
    seen: set = set()
    with store.db.transaction():
        for idx, raw in enumerate(raw_records):
            try:
                rec = SyncRecord.model_validate(raw)
            except ValidationError as e:
                if any(str(x).endswith("amount") for x in e.errors()[0]["loc"]):
                    REGISTRY.inc("dueclock_refused_amounts_total", {"source": "sync"})
                errors.append({"index": idx, "invoice_number": (raw or {}).get("invoice_number"), "error": e.errors()[0]["msg"]})
                continue
            key = invoice_key(rec)
            repeat = key in seen                        # the last line wins; a lower figure in it corrects the earlier line, it is not a payment
            seen.add(key)
            buyer_id = store.upsert_buyer(rec.buyer_name, rec.buyer_gstin, rec.buyer_mobile, rec.buyer_email)
            outcome, _ = store.upsert_invoice({
                "tally_guid": key, "invoice_number": rec.invoice_number.strip(), "invoice_date": rec.invoice_date.isoformat(),
                "delivery_date": rec.delivery_date.isoformat() if rec.delivery_date else None, "buyer_id": buyer_id,
                "amount": rec.amount, "pending_amount": rec.pending_amount, "agreed_credit_days": rec.agreed_credit_days,
                "amount_known": rec.amount_known, "buyer_gstin": rec.buyer_gstin, "corrects_same_upload": repeat,
            })
            counts[outcome] += 1
            if outcome in ("inserted", "updated"):
                ev = ("invoice.paid" if rec.pending_amount <= 0 and outcome == "updated" else "invoice." + ("created" if outcome == "inserted" else "updated"))
                held = store.get_buyer(buyer_id)
                shown = held["name"] if held["name_key"].startswith("erased:") else rec.buyer_name
                store.emit(ev, {"invoice_number": rec.invoice_number.strip(), "buyer": shown, "amount": rec.amount, "outstanding": rec.pending_amount})
        store.detect_duplicates()
        status = "ok" if not errors else ("partial" if sum(counts.values()) else "failed")
        sync_id = store.record_sync(
            connector_version=payload.get("connector_version"), tally_version=payload.get("tally_version"), os=payload.get("os"),
            started_at=started, status=status, received=len(raw_records), errors=len(errors), error_detail=str(errors[:20]) if errors else None,
            **counts,
        )
    return {"sync_id": sync_id, "status": status, "received": len(raw_records), **counts, "errors": errors}
