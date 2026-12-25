"""Properties the statute requires of any interest figure, whatever the rates and dates (T-099..T-101)."""
from datetime import date, timedelta

from hypothesis import given, settings, strategies as st

from dueclock.core.clock import InvoiceFacts, SupplierFacts, evaluate
from dueclock.core.rates import RateEntry, RateTable

SUPPLIER = SupplierFacts("MICRO", "MANUFACTURING", date(2017, 1, 1))
RATES = RateTable([RateEntry(date(2017, 1, 1), 6.5, True)])
dates = st.dates(min_value=date(2018, 1, 1), max_value=date(2030, 12, 31))
money = st.floats(1, 5e8, allow_nan=False).map(lambda v: round(v, 2))


def owed(amount, invoiced, as_of):
    return evaluate(InvoiceFacts(invoiced, amount), SUPPLIER, as_of, RATES).interest


@settings(max_examples=1000, deadline=None)
@given(amount=money, invoiced=dates, days=st.integers(0, 2000), more=st.integers(1, 400))
def test_interest_never_falls_as_days_pass(amount, invoiced, days, more):
    early = owed(amount, invoiced, invoiced + timedelta(days=days))
    assert 0 <= early <= owed(amount, invoiced, invoiced + timedelta(days=days + more))


@settings(max_examples=1000, deadline=None)
@given(amount=money, invoiced=dates, days=st.integers(0, 2000), share=st.floats(0, 1))
def test_owing_less_never_costs_more_interest(amount, invoiced, days, share):
    as_of = invoiced + timedelta(days=days)
    assert owed(round(amount * share, 2), invoiced, as_of) <= owed(amount, invoiced, as_of) + 0.01
