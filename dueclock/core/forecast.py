"""13-week cash forecast (F-031): how much is likely to arrive each week, with a range.

Each open invoice's payment day is drawn many times from the buyer's conditioned payment-delay distribution (predict.py); the draws are added
up per week, and the 10th, 50th and 90th percentile of those totals give the range. A buyer who has promised a date pays on it with
the probability in ``promise_p`` (the buyer's learned reliability from promises.py, ``PROMISE_KEPT`` until there is evidence); otherwise the history applies.
Seeded, so the same inputs always give the same forecast.
"""
from __future__ import annotations

import hashlib
import random
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Sequence

from . import predict as P

PROMISE_KEPT = 0.6
WEEKS = 13
RUNS = 400


def _q(vals: List[float], q: float) -> float:
    vals = sorted(vals)
    return vals[min(len(vals) - 1, int(q * len(vals)))]


MIN_RUNS, WORK_BUDGET = 100, 400_000


def adaptive_runs(n_items: int) -> int:
    """400 simulated runs for ordinary books; fewer for very large ones so the page stays quick (work = invoices x runs <= 400,000, never below 100 runs)."""
    return max(MIN_RUNS, min(RUNS, WORK_BUDGET // max(1, n_items)))


def forecast(items: Sequence[Dict[str, Any]], model: P.Model, as_of: date, weeks: int = WEEKS, runs: Optional[int] = None) -> Dict[str, Any]:
    """items: outstanding, due_date (date), overdue_days, buyer_id, promised_date (date or None). ``runs`` defaults to ``adaptive_runs(len(items))``."""
    runs = runs or adaptive_runs(len(items))
    seed = int(hashlib.sha256(f"{as_of}|{len(items)}|{sum(i['outstanding'] for i in items):.2f}".encode()).hexdigest()[:12], 16)
    rng = random.Random(seed)
    totals = [[0.0] * weeks for _ in range(runs)]
    beyond = [0.0] * runs
    for it in items:
        for r in range(runs):
            promised: Optional[date] = it.get("promised_date")
            if promised and promised >= as_of and rng.random() < it.get("promise_p", PROMISE_KEPT):
                pay = promised
            else:
                pay = it["due_date"] + timedelta(days=P.sample(model, it["buyer_id"], it["overdue_days"], rng))
            pay = max(pay, as_of)
            w = (pay - as_of).days // 7
            if w < weeks:
                totals[r][w] += it["outstanding"]
            else:
                beyond[r] += it["outstanding"]
    rows, cum = [], [0.0] * runs
    for w in range(weeks):
        col = [totals[r][w] for r in range(runs)]
        for r in range(runs):
            cum[r] += col[r]
        rows.append({"week": w + 1, "from": (as_of + timedelta(days=7 * w)).isoformat(), "to": (as_of + timedelta(days=7 * w + 6)).isoformat(),
                     "expected": round(sum(col) / runs, 2), "low": round(_q(col, 0.1), 2), "median": round(_q(col, 0.5), 2), "high": round(_q(col, 0.9), 2),
                     "cumulative_expected": round(sum(cum) / runs, 2), "cumulative_low": round(_q(cum, 0.1), 2), "cumulative_high": round(_q(cum, 0.9), 2)})
    total = sum(i["outstanding"] for i in items)
    return {"as_of": as_of.isoformat(), "weeks": rows, "outstanding": round(total, 2), "expected_within_horizon": rows[-1]["cumulative_expected"] if rows else 0.0,
            "expected_beyond_horizon": round(sum(beyond) / runs, 2), "assumptions": [f"a buyer who promised a date pays on it with a probability learned from their past promises (starting at {int(PROMISE_KEPT * 100)}%)",
            "each buyer's own payment history, blended with the portfolio when thin", f"{runs} simulated runs; range = 10th to 90th percentile"]}
