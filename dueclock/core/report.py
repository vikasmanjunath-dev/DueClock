"""Board report (F-057): one printable page of where the receivables stand, how the numbers were reached and what is still unsettled.

Built from the same analytics and engine as the rest of the product, so it cannot disagree with the screens. The basis block says which
rule set, bank-rate table and reviewer rulings were in force and lists every legal question still open, so a reader knows how much weight
the interest figures carry.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

from .clock import ENGINE_VERSION
from .rates import RateTable
from .rules import RULESETS
from . import rulings as _rulings


def basis(rates: RateTable) -> Dict[str, Any]:
    rl = _rulings.current()
    return {"engine": ENGINE_VERSION, "rule_set": RULESETS[-1].id, "rates_confirmed": rates.fully_confirmed, "rates_verified_through": rates.verified_through.isoformat() if rates.verified_through else None,
            "rate_rows": len(rates.entries), "rulings_in_force": rl.decided(), "rulings_ref": rl.ref, "rulings_open": rl.undecided(), "reviewer": rl.reviewer or None}


def build(company: str, as_of: str, analytics: Dict[str, Any], views: Sequence[Dict[str, Any]], rates: RateTable, anomalies_open: int, top_n: int = 10) -> Dict[str, Any]:
    open_views = [v for v in views if v["outstanding"] > 0]
    covered = [v for v in open_views if v["clock"]["covered"]]
    overdue = sorted((v for v in open_views if v["clock"]["overdue_days"] > 0), key=lambda v: -(v["outstanding"] * (1 + v["clock"]["overdue_days"] / 30)))
    return {
        "company": company, "as_of": as_of,
        "headline": {"outstanding": round(sum(v["outstanding"] for v in open_views), 2), "invoices": len(open_views), "buyers": analytics["concentration"]["buyers"],
                     "overdue": round(sum(v["outstanding"] for v in overdue), 2), "overdue_invoices": len(overdue),
                     "interest_accrued": round(sum(v["clock"]["interest"] for v in covered), 2), "dso_90_days": analytics["dso_90_days"], "data_checks_open": anomalies_open},
        "ageing": analytics["ageing"], "top_buyers": analytics["concentration"]["top"], "league": analytics["league"][:top_n], "year_end": analytics["year_end"],
        "top_overdue": [{"invoice": f"{v['buyer_name']} / {v['invoice_number']}", "outstanding": v["outstanding"], "due_date": v["clock"]["due_date"], "overdue_days": v["clock"]["overdue_days"],
                         "interest": v["clock"]["interest"] if v["clock"]["covered"] else None, "flags": v["clock"]["review_flags"]} for v in overdue[:top_n]],
        "basis": basis(rates),
    }
