"""F-006: the production clock must agree with the independent calculator (tests/core/xcheck.py) on thousands of random invoices."""
from datetime import date, timedelta

from hypothesis import HealthCheck, given, settings, strategies as st

from dueclock.core.clock import InvoiceFacts, RatePolicy, SupplierFacts, evaluate
from dueclock.core.rates import RateEntry, RateTable
from tests.core.xcheck import x_evaluate

CATS = ["MICRO", "SMALL", "MEDIUM", "LARGE", "UNKNOWN"]
ACTS = ["MANUFACTURING", "SERVICES", "TRADING", "UNKNOWN"]
dates = st.dates(min_value=date(2018, 1, 1), max_value=date(2028, 12, 31))


@st.composite
def rate_rows(draw):
    ds = sorted(draw(st.sets(st.dates(min_value=date(2017, 1, 1), max_value=date(2028, 1, 1)), min_size=1, max_size=8)))
    return [(d, draw(st.sampled_from([4.25, 4.65, 5.15, 5.5, 5.75, 6.0, 6.25, 6.5, 6.75, 7.0, 9.0]))) for d in ds]


@settings(max_examples=3000, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(cat=st.sampled_from(CATS), act=st.sampled_from(ACTS), inv=dates, lag=st.integers(-3, 20), has_deliv=st.booleans(),
       out=st.floats(0, 5e7, allow_nan=False).map(lambda v: round(v, 2)), agr=st.booleans(), days=st.integers(-5, 120),
       offset=st.integers(-10, 400), rows=rate_rows(), through=st.booleans())
def test_production_clock_matches_independent_calculator(cat, act, inv, lag, has_deliv, out, agr, days, offset, rows, through):
    deliv = inv + timedelta(days=max(lag, 0)) if has_deliv else None
    base = deliv or inv
    as_of = base + timedelta(days=offset)
    table = RateTable([RateEntry(d, r, True) for d, r in rows])
    got = evaluate(InvoiceFacts(inv, out, deliv, None, agr, days), SupplierFacts(cat, act, date(2017, 1, 1)), as_of, table,
                   rate_policy=RatePolicy.THROUGH_PERIOD if through else RatePolicy.AT_DUE_DATE)
    want = x_evaluate(cat, act, inv, deliv, out, agr, days, as_of, rows, through)
    assert got.coverage == want["coverage"]
    assert got.due_date.isoformat() == want["due_date"]
    assert got.overdue_days == want["overdue_days"]
    assert abs(got.annual_interest_rate_pct - want["rate_pct"]) < 1e-9
    assert got.disallowance_exposure == want["exposure"]
    assert abs(got.interest - want["interest"]) <= 0.011, (got.interest, want["interest"])


@settings(max_examples=1500, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(inv=dates, original=st.integers(1000, 5_000_000), n_events=st.integers(1, 4), data=st.data(), offset=st.integers(20, 300), rows=rate_rows(), through=st.booleans(),
       alloc=st.sampled_from(["principal_first", "interest_first"]), cn=st.sampled_from(["from_date", "retroactive"]))
def test_interest_with_adjustments_matches_independent_model(inv, original, n_events, data, offset, rows, through, alloc, cn):
    from dueclock.core.adjustments import Adjustment
    from dueclock.core.rulings import Rulings
    from tests.core.xcheck import x_adjusted
    due = inv + timedelta(days=15)
    as_of = due + timedelta(days=offset)
    evs = [(due + timedelta(days=data.draw(st.integers(-20, offset))), data.draw(st.sampled_from(["payment", "tds", "advance", "credit_note"])),
            data.draw(st.integers(1, original)) * 1.0) for _ in range(n_events)]
    reduced = sum(a for _, _, a in evs)
    outstanding = max(0.0, original - reduced)
    table = RateTable([RateEntry(d, r, True) for d, r in rows])
    rl = Rulings(payment_allocation=alloc, credit_note_timing=cn, rate_policy="through_period" if through else "at_due_date", reviewer="t", reviewed_on="2026-12-01")
    facts = InvoiceFacts(inv, outstanding, inv, None, False, 0, float(original), tuple(Adjustment(k, d, a) for d, k, a in evs))
    got = evaluate(facts, SupplierFacts("MICRO", "MANUFACTURING", date(2017, 1, 1)), as_of, table, rulings=rl)
    p, i_unpaid, i_paid = x_adjusted(float(original), due, as_of, rows, evs, through, alloc, cn)
    if got.is_overdue:
        assert abs(got.interest - i_unpaid) <= 0.02, (got.interest, i_unpaid)
        assert abs(got.interest_paid - i_paid) <= 0.02 and abs(got.principal_outstanding - p) <= 0.02
