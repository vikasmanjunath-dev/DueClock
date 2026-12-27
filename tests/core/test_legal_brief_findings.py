"""Faults found while preparing the brief for the reviewing accountant."""
from datetime import date

from dueclock.core.explain import explain
from dueclock.core.rates import RateTable
from dueclock.core.scan import run_scan
from tests.core.test_reminders import Env, rec


def test_the_bank_rate_raised_on_4_december_2026_is_in_the_table():
    t = RateTable.default()
    assert (t.rate_on(date(2026, 12, 3)), t.rate_on(date(2026, 12, 4))) == (5.75, 6.25)


def bill(agreed):
    return {"vendor": "V", "bill_no": "1", "bill_date": date(2026, 9, 1), "amount": 1000.0, "pending": 1000.0, "agreed_days": agreed, "category": "MICRO", "activity": "MANUFACTURING"}


def test_the_scanner_caps_a_long_agreement_at_45_days_instead_of_ignoring_it():
    result = run_scan([bill(60), bill(45), bill(0)], date(2026, 12, 1))
    due = [b["due_date"] for b in result.bills]
    assert due[0] == due[1] == "2026-10-16" and due[2] == "2026-09-16"
