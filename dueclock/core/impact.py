"""Change-impact report (F-015): what happens to the owner's receivables if a rate, a reviewer ruling or a rule set changes?

Recomputes every open invoice under the current configuration and under a proposed one and lists only what changed. Pure; the API wraps it
(POST /v1/impact) so the owner sees the effect before a change is activated, and a certificate-grade explanation afterwards.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .clock import InvoiceFacts, SupplierFacts, evaluate
from .rates import RateTable
from .rules import RuleSet
from .rulings import Rulings


@dataclass(frozen=True)
class Config:
    rates: RateTable
    rulings: Rulings = field(default_factory=Rulings)
    ruleset: Optional[RuleSet] = None


def compare(items: Sequence[Tuple[str, InvoiceFacts, SupplierFacts]], a: Config, b: Config, as_of: date) -> Dict[str, Any]:
    changed: List[Dict[str, Any]] = []
    tot_a = tot_b = 0.0
    for label, inv, sup in items:
        ra = evaluate(inv, sup, as_of, a.rates, rulings=a.rulings, ruleset=a.ruleset)
        rb = evaluate(inv, sup, as_of, b.rates, rulings=b.rulings, ruleset=b.ruleset)
        tot_a, tot_b = tot_a + ra.interest, tot_b + rb.interest
        diffs = {}
        if ra.due_date != rb.due_date:
            diffs["due_date"] = [ra.due_date.isoformat(), rb.due_date.isoformat()]
        if ra.coverage != rb.coverage:
            diffs["coverage"] = [ra.coverage, rb.coverage]
        if abs(ra.interest - rb.interest) >= 0.005:
            diffs["interest"] = [ra.interest, rb.interest]
        if set(ra.review_flags) != set(rb.review_flags):
            diffs["flags"] = [sorted(ra.review_flags), sorted(rb.review_flags)]
        if diffs:
            changed.append({"invoice": label, "interest_change": round(rb.interest - ra.interest, 2), **diffs})
    return {"as_of": as_of.isoformat(), "invoices": len(items), "changed": len(changed), "interest_before": round(tot_a, 2), "interest_after": round(tot_b, 2),
            "interest_change": round(tot_b - tot_a, 2), "details": changed}
