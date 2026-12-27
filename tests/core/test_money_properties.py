"""Interest never falls as days pass, a settlement is never negative, and a repeated id in one sync has one defined outcome (T-224, T-225, T-228)."""
from datetime import date, timedelta

from hypothesis import given, settings, strategies as st

from dueclock.core import rulings
from dueclock.core.evaluation import evaluate_row, facts_from_row
from dueclock.core.rates import RateTable
from dueclock.core.settlement import settle
from tests.core.test_reminders import Env, rec

SUP = {"category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-10"}
days = st.dates(min_value=date(2021, 1, 1), max_value=date(2030, 12, 31))
money = st.floats(min_value=0.01, max_value=1e9, allow_nan=False).map(lambda x: round(x, 2)).filter(lambda x: x > 0)


def row(issued, amount):
    return {"invoice_number": "I", "invoice_date": issued.isoformat(), "delivery_date": issued.isoformat(), "acceptance_date": None, "amount_paise": round(amount * 100),
            "outstanding_paise": round(amount * 100), "agreed_credit_days": None, "buyer_agreement": 0, "buyer_agreed_days": None, "amount_known": 1, "invoice_date": issued.isoformat()}


@settings(max_examples=200, deadline=None)
@given(days, money, st.integers(0, 900), st.integers(1, 400))
def test_interest_never_falls_as_time_passes(issued, amount, later, step):
    rates = RateTable.default()
    a = evaluate_row(row(issued, amount), SUP, issued + timedelta(days=later), rates).interest
    b = evaluate_row(row(issued, amount), SUP, issued + timedelta(days=later + step), rates).interest
    assert 0 <= a <= b + 0.005


@settings(max_examples=200, deadline=None)
@given(days, money, st.integers(0, 900), st.one_of(st.none(), money), st.floats(0, 100), st.floats(0, 100))
def test_no_amount_in_a_settlement_is_negative(issued, amount, later, part, waive, discount):
    rates = RateTable.default()
    facts, sup = facts_from_row(row(issued, amount), SUP)
    try:
        out = settle(facts, sup, issued + timedelta(days=later), rates, rulings.current(), pay_amount=part, waive_interest_pct=waive, early_discount_pct=discount)
    except ValueError:
        return                                                             # refused with a reason is a defined answer

    def walk(x, path=""):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, f"{path}.{k}")
        elif isinstance(x, list):
            for v in x:
                walk(v, path)
        elif isinstance(x, float):
            assert x >= -0.005, (path, x, out)

    walk(out)


def test_a_repeated_invoice_in_one_sync_keeps_the_last_and_counts_it_once_each(tmp_path):
    e = Env(tmp_path)
    r = e.sync([rec(2, pending=900), rec(2, pending=400)]).json()
    assert (r["inserted"], r["updated"], r["status"]) == (1, 1, "ok")
    assert e.invoices()["INV/2"]["outstanding"] == 400 and len(e.invoices()) == 2
