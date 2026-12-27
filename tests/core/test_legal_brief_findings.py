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


def test_a_bill_paid_after_the_year_ended_is_still_listed_for_that_year():
    from dueclock.core import analytics as A
    from dueclock.core.clock import Adjustment, InvoiceFacts, SupplierFacts

    def item(label, paid_on, amount=1000.0):
        facts = InvoiceFacts(date(2027, 1, 1), 1000.0, date(2027, 1, 1), adjustments=(Adjustment("payment", paid_on, amount),))
        return {"label": label, "buyer": "B", "facts": facts, "supplier": SupplierFacts("MICRO", "MANUFACTURING", date(2020, 1, 1))}

    plan = A.year_end_plan([item("late", date(2027, 4, 10)), item("part", date(2027, 4, 10), 400.0), item("in-year", date(2027, 3, 20))], date(2027, 5, 1), RateTable.default())
    assert [(r["invoice"], r["paid_after_year_end"]) for r in plan["paid_late_since_last_year_end"]] == [("late", 1000.0), ("part", 400.0)]
