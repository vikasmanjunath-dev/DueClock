import random

import pytest

from dueclock.core import predict as P


def obs(buyer, vals):
    return [P.Obs(buyer, v) for v in vals]


def test_buyer_history_dominates_once_there_is_enough():
    m = P.Model(obs("slow", [40] * 10) + obs("fast", [0] * 10))
    s, f = P.predict(m, "slow", 0), P.predict(m, "fast", 0)
    assert s.expected_late_days == 40 and s.method == "buyer_history" and f.expected_late_days == 0 and f.p_14 > 0.8 and s.p_14 < 0.2        # the portfolio prior (weight 3) keeps both off 0 and 1
    assert s.buyer_obs == 10 and s.portfolio_obs == 20


def test_new_buyer_gets_the_portfolio_pattern_and_a_thin_one_a_blend():
    m = P.Model(obs("a", [10] * 6) + obs("b", [30] * 6) + obs("thin", [60]))
    new, thin = P.predict(m, "unknown", 0), P.predict(m, "thin", 0)
    assert new.method == "portfolio" and 10 <= new.expected_late_days <= 30 and new.buyer_obs == 0
    assert thin.method == "blended" and thin.expected_late_days >= new.expected_late_days


def test_conditioning_on_already_being_late():
    m = P.Model(obs("x", [0, 0, 0, 0, 0, 60, 60, 60]))
    assert P.predict(m, "x", 0).expected_late_days == 0 and P.predict(m, "x", 10).expected_late_days == 60 and P.predict(m, "x", 10).p_30 == 0.0 and P.predict(m, "x", 40).p_30 == 1.0
    beyond = P.predict(m, "x", 90)
    assert beyond.method == "beyond_history" and beyond.expected_late_days == 104 and 0 < beyond.p_30 < 1


def test_no_history_is_a_flagged_default_and_ranges_are_ordered():
    d = P.predict(P.Model([]), "x", 3)
    assert d.method == "default" and "not a prediction" in d.note and d.expected_late_days == 15
    m = P.Model(obs("x", list(range(-5, 60, 5))))
    p = P.predict(m, "x", 0)
    assert p.low_late_days <= p.expected_late_days <= p.high_late_days and 0 <= p.p_14 <= p.p_30 <= 1


def synthetic(n_per_buyer=40, seed=11):
    r = random.Random(seed)
    dists = {"punctual": lambda: int(r.gauss(2, 3)), "slow": lambda: int(r.gauss(40, 12)), "bimodal": lambda: 0 if r.random() < 0.6 else int(r.gauss(65, 10)),
             "erratic": lambda: int(r.expovariate(1 / 25)), "early": lambda: int(r.gauss(-4, 2))}
    return {b: [f() for _ in range(n_per_buyer)] for b, f in dists.items()}


def _mae(seed, od, n=120, train=84, pw=P.DEFAULT_PRIOR_WEIGHT):
    data = synthetic(n_per_buyer=n, seed=seed)
    m = P.Model([P.Obs(b, v) for b, vs in data.items() for v in vs[:train]], pw)
    test = [(b, v) for b, vs in data.items() for v in vs[train:] if v >= od]
    return (sum(abs(P.predict(m, b, od).expected_late_days - v) for b, v in test) / len(test), sum(abs(P.baseline_mean(m, b) - v) for b, v in test) / len(test))


def test_beats_the_buyer_average_on_held_out_invoices():
    """Statistical claim over 20 random portfolios (a single small sample is noise): lower error on average and in most portfolios."""
    res = [_mae(seed, 0) for seed in range(1, 21)]
    assert sum(m / b for m, b in res) / len(res) < 0.97 and sum(m < b for m, b in res) >= 14


def test_conditioning_helps_for_invoices_that_are_already_late():
    res = [_mae(seed, 20) for seed in range(1, 21)]
    assert sum(m / b for m, b in res) / len(res) < 0.8 and sum(m < b for m, b in res) >= 18


def test_probabilities_are_calibrated_on_synthetic_data():
    data = synthetic(n_per_buyer=300, seed=9)
    m = P.Model([P.Obs(b, v) for b, vs in data.items() for v in vs[:200]])
    held = [(b, v) for b, vs in data.items() for v in vs[200:]]
    pred = {b: P.predict(m, b, 0) for b in data}
    for b in data:
        actual = sum(1 for bb, v in held if bb == b and v <= 14) / sum(1 for bb, _ in held if bb == b)
        assert abs(actual - pred[b].p_14) < 0.15, (b, actual, pred[b].p_14)
