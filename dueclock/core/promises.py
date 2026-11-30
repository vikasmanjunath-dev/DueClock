"""Promise reliability (F-023): does this buyer do what they say?

Every date a buyer promises on their page becomes a record; once the date has passed (plus two days of grace) it is *kept* if the invoice was
fully paid by then and *broken* otherwise. A buyer's reliability is the share kept, softened toward a neutral prior while there are few
promises, so one broken promise does not brand a buyer and a first kept one does not make them trustworthy. The score feeds the cash forecast
and the worklist; it is information for the owner, never shown to the buyer.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, Iterable, Optional

GRACE_DAYS = 2
PRIOR_KEPT = 0.6          # assumed share kept before any evidence
PRIOR_WEIGHT = 2.0        # worth this many promises of evidence


def outcome(promised_on: date, made_on: date, paid_on: Optional[date], today: date) -> str:
    """kept | broken | pending"""
    if paid_on is not None and made_on <= paid_on <= promised_on + timedelta(days=GRACE_DAYS):
        return "kept"
    return "broken" if today > promised_on + timedelta(days=GRACE_DAYS) else "pending"


def reliability(kept: int, broken: int) -> float:
    return round((kept + PRIOR_KEPT * PRIOR_WEIGHT) / (kept + broken + PRIOR_WEIGHT), 3)


def by_buyer(promises: Iterable[Dict[str, Any]], paid_on: Dict[str, Optional[date]], today: date) -> Dict[str, Dict[str, Any]]:
    """promises: invoice_id, buyer_id, promised_on (date), made_on (date). paid_on: invoice_id -> date the invoice was fully paid, or None."""
    out: Dict[str, Dict[str, Any]] = {}
    for p in promises:
        o = outcome(p["promised_on"], p["made_on"], paid_on.get(p["invoice_id"]), today)
        b = out.setdefault(p["buyer_id"], {"kept": 0, "broken": 0, "pending": 0})
        b[o] += 1
    for b in out.values():
        b["promises"] = b["kept"] + b["broken"] + b["pending"]
        b["p_keep"] = reliability(b["kept"], b["broken"])
    return out
