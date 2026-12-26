"""T-160, T-161: no paisa appears or vanishes, and due dates behave across leap days, year ends and IST midnight."""
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction

from hypothesis import given, settings, strategies as st

from dueclock.core.adjustments import Adjustment, simulate
from dueclock.core.api import ist_today
from dueclock.core.evaluation import evaluate_row
from dueclock.core.matching import _fifo
from dueclock.core.rates import RateTable
from tests.core.test_money_properties import SUP, row

paise = st.integers(1, 10**11)


@given(st.lists(paise, min_size=1, max_size=8), paise)
def test_allocating_a_credit_keeps_every_paisa(open_amounts, credit):
    invs = [{"id": str(i), "invoice_number": str(i), "invoice_date": "2026-01-01", "effective_paise": p} for i, p in enumerate(open_amounts)]
    out = _fifo(invs, credit)
    assert sum(a["paise"] for a in out) == min(credit, sum(open_amounts))
    assert all(0 < a["paise"] <= open_amounts[int(a["invoice_id"])] for a in out)


@settings(max_examples=60, deadline=None)
@given(paise, st.lists(st.tuples(st.integers(-10, 200), st.integers(1, 10**10)), max_size=5), st.sampled_from(["principal_first", "interest_first"]))
def test_payments_are_split_between_principal_and_interest_without_loss(original, payments, rule):
    due = date(2024, 1, 15)
    adj = [Adjustment("payment", due + timedelta(days=d), p / 100) for d, p in payments]
    out = simulate(original / 100, due, due + timedelta(days=200), lambda k: Fraction(15, 1000), adj, allocation=rule)
    paid = sum(p for _, p in payments) / 100
    used = original / 100 - out["principal_outstanding"] + out["interest_paid"]
    assert -0.005 <= used <= paid + 0.005
    if out["principal_outstanding"] > 0.005 and rule == "principal_first":
        assert abs(used - paid) < 0.01                                 # nothing left unused while principal is still owed


@given(st.sampled_from([date(2023, 12, 31), date(2024, 1, 14), date(2024, 2, 28), date(2024, 2, 29), date(2025, 2, 28), date(2026, 3, 31)]), st.integers(0, 500))
def test_overdue_days_advance_by_exactly_one_a_day(issued, later):
    rates, day = RateTable.default(), issued + timedelta(days=later)
    a = evaluate_row(row(issued, 1000), SUP, day, rates)
    b = evaluate_row(row(issued, 1000), SUP, day + timedelta(days=1), rates)
    assert a.due_date == b.due_date and a.due_date > issued
    assert b.overdue_days - a.overdue_days == (1 if day >= a.due_date else 0)


def test_the_day_turns_at_indian_midnight():
    assert ist_today(datetime(2026, 12, 31, 18, 29, tzinfo=timezone.utc)) == date(2026, 12, 31)
    assert ist_today(datetime(2026, 12, 31, 18, 30, tzinfo=timezone.utc)) == date(2027, 1, 1)
