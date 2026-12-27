"""D14: properties of the interest calculation that must hold for any amounts and dates."""
from datetime import date, timedelta
from fractions import Fraction

from hypothesis import given, settings, strategies as st

from dueclock.core.adjustments import Adjustment, simulate, without_repeats

DUE = date(2027, 1, 1)
RATE = lambda k: Fraction(165, 10000) / 12 * 10
money = st.integers(min_value=1, max_value=10_000_000).map(lambda p: p / 100)
days = st.integers(min_value=1, max_value=900)
pays = st.lists(st.tuples(st.sampled_from(["payment", "tds", "credit_note"]), days, money), max_size=5)


def run(original, after, adjustments, allocation="principal_first"):
    return simulate(original, DUE, DUE + timedelta(days=after), RATE, [Adjustment(k, DUE + timedelta(days=d), x) for k, d, x in adjustments], allocation=allocation)


def total(r):
    return r["principal_outstanding"] + r["interest_outstanding"]


@settings(max_examples=60, deadline=None)
@given(money, days, days, pays, st.sampled_from(["principal_first", "interest_first"]))
def test_waiting_longer_never_means_less_is_owed(original, a, b, adjustments, allocation):
    early, late = sorted((a, b))
    adjustments = [x for x in adjustments if x[1] <= early]              # a payment made between the two dates rightly lowers the later figure
    assert total(run(original, late, adjustments, allocation)) >= total(run(original, early, adjustments, allocation)) - 1e-6


@settings(max_examples=60, deadline=None)
@given(money, days, pays, st.tuples(days, money), st.sampled_from(["principal_first", "interest_first"]))
def test_one_more_payment_never_increases_what_is_owed_and_nothing_goes_negative(original, after, adjustments, extra, allocation):
    before, then = run(original, after, adjustments, allocation), run(original, after, adjustments + [("payment", extra[0], extra[1])], allocation)
    assert total(then) <= total(before) + 1e-6
    assert min(then.values()) >= 0


records = st.lists(st.tuples(st.sampled_from(["manual", "bank", "tally"]), st.integers(1, 30), st.integers(1, 500)), max_size=6)


@settings(max_examples=200, deadline=None)
@given(records, st.integers(0, 1500))
def test_dropping_repeats_never_takes_off_less_than_the_invoice_came_down(entries, reduction):
    rows = [{"source": s, "kind": "payment", "paise": p, "event_date": f"2027-03-{d:02d}"} for s, d, p in entries]
    before = [dict(r) for r in rows]
    out = without_repeats(rows, reduction)
    assert rows == before                                                                    # nothing stored is altered
    given_total, kept_total = sum(r["paise"] for r in rows), sum(r["paise"] for r in out)
    assert min(given_total, reduction) <= kept_total <= given_total
    assert sum(r["paise"] for r in out if r["source"] == "bank") == sum(r["paise"] for r in rows if r["source"] == "bank")     # bank evidence is never dropped
