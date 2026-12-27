"""Settlement and what-if calculator (F-016): what would the buyer owe, and what does the seller give up, under an offer?

Offers: pay in full on a date with part of the interest waived and/or an early-payment discount on the principal; or make a part payment
and see what remains. Part payments are shown under BOTH allocation rules (interest first / principal first) because which one applies is a
reviewer question (ruling Q10); ``allocation_ruled`` says whether it has been decided. Nothing here is saved or sent.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Any, Dict, Optional

from .adjustments import Adjustment
from .clock import ClockResult, InvoiceFacts, SupplierFacts, evaluate
from .rates import RateTable
from .rulings import UNDECIDED, Rulings


def _owed(r: ClockResult, facts: InvoiceFacts) -> Dict[str, float]:
    principal = r.principal_outstanding if r.principal_outstanding is not None else r.outstanding
    return {"principal": round(principal, 2), "interest": round(r.interest + (r.settled_interest or 0.0) if r.covered else 0.0, 2)}


def _with_rule(rl: Rulings, allocation: str) -> Rulings:
    return replace(rl, payment_allocation=allocation, reviewer=rl.reviewer or "what-if", reviewed_on=rl.reviewed_on or "what-if")


def settle(facts: InvoiceFacts, supplier: SupplierFacts, as_of: date, rates: RateTable, rulings: Rulings, *, pay_on: Optional[date] = None,
           pay_amount: Optional[float] = None, waive_interest_pct: float = 0.0, early_discount_pct: float = 0.0) -> Dict[str, Any]:
    if not (0 <= waive_interest_pct <= 100 and 0 <= early_discount_pct <= 100):
        raise ValueError("percentages must be between 0 and 100")
    pay_on = pay_on or as_of
    if pay_amount is not None and pay_amount <= 0:
        raise ValueError("payment amount must be positive")
    at = evaluate(facts, supplier, pay_on, rates, rulings=rulings)
    owed = _owed(at, facts)
    out: Dict[str, Any] = {
        "as_of": as_of.isoformat(), "pay_on": pay_on.isoformat(), "covered": at.covered, "coverage": at.coverage, "due_date": at.due_date.isoformat(), "overdue_days": at.overdue_days,
        "owed_on_pay_date": {**owed, "total": round(owed["principal"] + owed["interest"], 2)}, "review_flags": at.review_flags,
        "allocation_ruled": rulings.payment_allocation != UNDECIDED,
    }
    waived = round(owed["interest"] * waive_interest_pct / 100.0, 2)
    discount = round(owed["principal"] * early_discount_pct / 100.0, 2)
    out["full_settlement"] = {"interest_waived": waived, "early_payment_discount": discount, "payable": round(owed["principal"] + owed["interest"] - waived - discount, 2),
                              "seller_gives_up": round(waived + discount, 2),
                              "note": ("early-payment discount applied after the due date" if discount and pay_on > at.due_date else "")}
    if pay_amount is not None:
        parts: Dict[str, Any] = {}
        for rule in ("principal_first", "interest_first"):
            rl = _with_rule(rulings, rule)
            f2 = replace(facts, adjustments=tuple(facts.adjustments) + (Adjustment("payment", pay_on, pay_amount),),
                         original_amount=facts.original_amount if facts.original_amount is not None else facts.outstanding + sum(a.amount for a in facts.adjustments),
                         outstanding=max(0.0, facts.outstanding - pay_amount))
            after = evaluate(f2, supplier, max(as_of, pay_on), rates, rulings=rl)          # a payment dated ahead counts from its date
            o = _owed(after, f2)
            parts[rule] = {"principal_remaining": o["principal"], "interest_remaining": o["interest"], "total_remaining": round(o["principal"] + o["interest"], 2),
                           "interest_paid_by_this_payment": after.interest_paid}
        out["part_payment"] = {"amount": round(pay_amount, 2), "if_applied": parts, "applied_rule": rulings.payment_allocation if out["allocation_ruled"] else "undecided: both shown"}
    return out
