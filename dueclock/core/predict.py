"""Payment-delay model (F-029): when will this buyer actually pay?

Not machine learning, on purpose: with a few dozen paid invoices a transparent, conditioned empirical distribution beats anything fancier and
can be explained in one sentence. For each open invoice:
- history = how many days after the due date each earlier invoice of this buyer was paid (negative = early);
- a buyer with little history borrows strength from the whole portfolio (the portfolio's observations carry a total weight of ``prior_weight``
  invoices), so a new buyer gets the portfolio pattern and a long-standing buyer gets their own;
- the distribution is conditioned on what is already known: an invoice that is 20 days late has not been paid yet, so only outcomes of 20 days
  or more count.
Output: median lateness, a 10th to 90th percentile range, and the chance of payment within 14 and 30 days from now.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

DEFAULT_PRIOR_WEIGHT = 3.0
NO_HISTORY_LATE = 15          # used only when there is no history at all: a plain, flagged default
TAIL_EXTRA_DAYS = 14          # when the invoice is later than anything seen: assume another fortnight


@dataclass(frozen=True)
class Obs:
    buyer_id: str
    late_days: int            # payment date minus due date
    exact: bool = True        # False: the payment date was a best guess


@dataclass(frozen=True)
class Prediction:
    expected_late_days: int
    low_late_days: int
    high_late_days: int
    p_14: float
    p_30: float
    buyer_obs: int
    portfolio_obs: int
    method: str               # buyer_history | blended | portfolio | default | beyond_history
    note: str = ""


class Model:
    def __init__(self, obs: Sequence[Obs], prior_weight: float = DEFAULT_PRIOR_WEIGHT):
        self.by: Dict[str, List[int]] = {}
        self.all: List[int] = []
        for o in obs:
            self.by.setdefault(o.buyer_id, []).append(o.late_days)
            self.all.append(o.late_days)
        self.prior_weight = prior_weight

    def weighted(self, buyer_id: str) -> List[Tuple[int, float]]:
        own = self.by.get(buyer_id, [])
        w_glob = self.prior_weight / len(self.all) if self.all else 0.0
        return [(v, 1.0) for v in own] + [(v, w_glob) for v in self.all]


def _quantile(pairs: List[Tuple[int, float]], q: float) -> int:
    pairs = sorted(pairs)
    total = sum(w for _, w in pairs)
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= q * total - 1e-12:
            return v
    return pairs[-1][0]


def predict(model: Model, buyer_id: str, overdue_days_now: int) -> Prediction:
    od = max(0, overdue_days_now)
    n_buyer, n_all = len(model.by.get(buyer_id, [])), len(model.all)
    if n_all == 0:
        return Prediction(max(od, NO_HISTORY_LATE), max(od, 0), max(od, NO_HISTORY_LATE) + 30, 0.4, 0.7, 0, 0, "default", "no payment history yet: a plain default, not a prediction")
    pool = model.weighted(buyer_id)
    live = [(v, w) for v, w in pool if v >= od]
    mass_live = sum(w for _, w in live)
    if mass_live <= 1e-9:
        e = od + TAIL_EXTRA_DAYS
        return Prediction(e, od + 1, e + 30, 0.3, 0.55, n_buyer, n_all, "beyond_history", "later than any past payment: assuming another two weeks")
    med, lo, hi = _quantile(live, 0.5), _quantile(live, 0.1), _quantile(live, 0.9)
    within = lambda h: round(sum(w for v, w in live if v <= od + h) / mass_live, 3)
    method = "buyer_history" if n_buyer >= 5 else ("blended" if n_buyer else "portfolio")
    return Prediction(med, lo, hi, within(14), within(30), n_buyer, n_all, method)


def baseline_mean(model: Model, buyer_id: str) -> float:
    """The naive predictor the model must beat: the buyer's average lateness (portfolio average for a new buyer)."""
    own = model.by.get(buyer_id)
    pool = own if own else model.all
    return sum(pool) / len(pool) if pool else float(NO_HISTORY_LATE)


def sample(model: Model, buyer_id: str, overdue_days_now: int, rng) -> int:
    """One random draw of the lateness (days after the due date) at which this invoice gets paid, from the same conditioned distribution as ``predict``."""
    od = max(0, overdue_days_now)
    live = [(v, w) for v, w in model.weighted(buyer_id) if v >= od]
    total = sum(w for _, w in live)
    if total <= 1e-9:
        return od + rng.randint(1, 30) if model.all else od + rng.randint(1, 45)
    x, acc = rng.random() * total, 0.0
    for v, w in sorted(live):
        acc += w
        if acc >= x:
            return v
    return live[-1][0]
