"""Evaluate one stored invoice row with the clock engine (shared by the API and the reminder engine)."""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional

from .adjustments import Adjustment, without_repeats
from .clock import ClockResult, InvoiceFacts, SupplierFacts, evaluate
from .rates import RateTable
from .store import to_rupees


def _d(text: Optional[str]) -> Optional[date]:
    return date.fromisoformat(text) if text else None


def owed_and_records(row: Dict[str, Any]):
    """(paise still owed, payment records that count). Owed is Tally's balance less matched bank money, and less any recorded payment, TDS or credit note that Tally
    does not show yet: one entered by hand stops reminders and the interest clock at once. Records of the same money are counted once (without_repeats)."""
    owed = max(0, row["outstanding_paise"] - int(row.get("unposted_paise") or 0))
    records = without_repeats(row["adjustments"], row["amount_paise"] - owed) if row.get("adjustments") else []
    return max(0, min(owed, row["amount_paise"] - sum(int(a["paise"]) for a in records))), records


def facts_from_row(row: Dict[str, Any], supplier: Optional[Dict[str, Any]]):
    """(InvoiceFacts, SupplierFacts) exactly as the engine sees a stored invoice."""
    sup = SupplierFacts(
        category=(supplier or {}).get("category") or "UNKNOWN", activity=(supplier or {}).get("activity") or "UNKNOWN",
        udyam_registration_date=_d((supplier or {}).get("udyam_registration_date")),
    )
    owed_paise, records = owed_and_records(row)
    adjs = tuple(Adjustment(a["kind"], date.fromisoformat(a["event_date"]), to_rupees(a["paise"]), bool(a.get("approximate"))) for a in records)
    facts = InvoiceFacts(
        invoice_date=date.fromisoformat(row["invoice_date"]), delivery_date=_d(row["delivery_date"]), acceptance_date=_d(row.get("acceptance_date")),
        outstanding=to_rupees(owed_paise), has_written_agreement=bool(row["buyer_agreement"]), agreed_credit_days=int(row["agreed_credit_days"] or row.get("buyer_agreed_days") or 0),
        original_amount=to_rupees(row["amount_paise"]) if adjs else None, adjustments=adjs,
    )
    return facts, sup


def evaluate_row(row: Dict[str, Any], supplier: Optional[Dict[str, Any]], as_of: date, rates: RateTable) -> ClockResult:
    facts, sup = facts_from_row(row, supplier)
    return evaluate(facts, sup, as_of, rates)
