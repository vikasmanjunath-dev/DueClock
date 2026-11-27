"""Boundary cases that mutation testing showed the other tests did not pin down (F-064)."""
from datetime import date

from dueclock.core.clock import InvoiceFacts, SupplierFacts, evaluate
from dueclock.core.rates import RateEntry, RateTable
from dueclock.core.rulings import Rulings

T = RateTable([RateEntry(date(2020, 1, 1), 6.0, True)], date(2027, 3, 1))
D = date(2027, 1, 1)


def ev(inv, sup, as_of=date(2027, 3, 1)):
    return evaluate(inv, sup, as_of, T, rulings=Rulings())


def test_exactly_45_agreed_days_is_not_flagged_as_capped():
    sup = SupplierFacts("MICRO", "MANUFACTURING", date(2020, 1, 1))
    assert "AGREEMENT_CAPPED" not in ev(InvoiceFacts(D, 1000.0, D, None, True, 45), sup).review_flags
    r = ev(InvoiceFacts(D, 1000.0, D, None, True, 46), sup)
    assert "AGREEMENT_CAPPED" in r.review_flags and r.effective_days == 45


def test_no_interest_line_and_no_interest_before_the_due_date():
    sup = SupplierFacts("MICRO", "MANUFACTURING", date(2020, 1, 1))
    r = ev(InvoiceFacts(D, 1000.0, D), sup, as_of=date(2027, 1, 16))                  # due today: not overdue
    assert r.interest == 0 and not r.is_overdue and not any("interest" in t for t in r.trace)


def test_registration_on_the_supply_date_is_not_after_supply():
    inv = InvoiceFacts(D, 1000.0, D)
    assert "REGISTERED_AFTER_SUPPLY" not in ev(inv, SupplierFacts("MICRO", "MANUFACTURING", D)).review_flags
    assert "REGISTERED_AFTER_SUPPLY" in ev(inv, SupplierFacts("MICRO", "MANUFACTURING", date(2027, 1, 2))).review_flags
