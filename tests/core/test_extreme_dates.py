"""Extreme dates (T-080): the statutory clock must never raise for any date the API can accept (year 1 to 9999, leap days, due dates that roll past the calendar)."""
from datetime import date

from hypothesis import given, settings, strategies as st

from dueclock.core.clock import InvoiceFacts, SupplierFacts, evaluate

SUP = SupplierFacts("MICRO", "MANUFACTURING", date(2020, 1, 1))
from dueclock.core.limits import MAX_DATE, MIN_DATE

DATES = st.dates(min_value=MIN_DATE, max_value=MAX_DATE)                                    # the range the API accepts (B-039)
NOW = st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 12, 31))               # the as-of date is the server clock: 2000-2100 is every date it can really be


@settings(max_examples=300, deadline=None)
@given(inv=DATES, as_of=NOW, delivery=st.one_of(st.none(), DATES), accept=st.one_of(st.none(), DATES), agreed=st.integers(0, 120), amt=st.floats(0.01, 1e11))
def test_evaluate_never_raises_on_any_calendar_date(inv, as_of, delivery, accept, agreed, amt):
    r = evaluate(InvoiceFacts(invoice_date=inv, outstanding=amt, delivery_date=delivery, acceptance_date=accept, has_written_agreement=agreed > 0, agreed_credit_days=agreed), SUP, as_of)
    assert r.coverage and (r.due_date is None or isinstance(r.due_date, date))


def test_the_calendar_edges_by_hand():
    for inv, as_of in [(MAX_DATE, MAX_DATE), (date(2100, 12, 1), MAX_DATE), (MIN_DATE, MIN_DATE), (date(2024, 2, 29), date(2028, 2, 29)),
                       (date(2023, 2, 28), date(2024, 2, 29)), (date(2026, 3, 31), date(2027, 3, 31))]:
        r = evaluate(InvoiceFacts(invoice_date=inv, outstanding=1000.0, has_written_agreement=True, agreed_credit_days=45), SUP, as_of)
        assert r.coverage


def test_the_api_refuses_or_handles_extreme_invoice_dates_without_a_server_error(tmp_path):
    from tests.core.test_reminders import Env, rec
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    for d in ["0001-01-01", "9999-12-31", "2024-02-29", "2023-02-29", "0000-00-00", "10000-01-01", "1900-01-01"]:
        r = e.sync([rec(2, date_=d)])
        assert r.status_code < 500, (d, r.status_code)
        inv = e.c.get("/v1/invoices?include_paid=true", headers=e.h)
        assert inv.status_code == 200, (d, inv.status_code, inv.text[:100])
        for path in ("/v1/report", "/v1/forecast", "/v1/onboarding", "/v1/impact"):
            assert e.c.get(path, headers=e.h).status_code < 500, (d, path)


def test_dates_outside_the_supported_calendar_are_row_errors_not_stored(tmp_path):
    from tests.core.test_reminders import Env, rec
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    for d in ["0001-01-01", "1999-12-31", "2101-01-01", "9999-12-31"]:
        r = e.sync([rec(2, date_=d)])
        assert r.status_code == 200 and len(r.json()["errors"]) == 1 and len(e.invoices()) == 1, (d, r.text[:200])
    assert e.sync([rec(3, date_="2000-01-01"), rec(4, date_="2100-12-31")]).json()["errors"] == []
    assert e.c.get("/v1/invoices?include_paid=true", headers=e.h).status_code == 200
