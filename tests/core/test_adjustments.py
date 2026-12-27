from datetime import date, timedelta

import pytest

from dueclock.core.adjustments import Adjustment
from dueclock.core.clock import InvoiceFacts, SupplierFacts, evaluate
from dueclock.core.rates import RateEntry, RateTable
from dueclock.core.rulings import Rulings

T = RateTable([RateEntry(date(2020, 1, 1), 4.0, True)], date(2027, 6, 1))           # 4% x 3 = 12% a year = 1% a month
SUP = SupplierFacts("MICRO", "MANUFACTURING", date(2020, 1, 1))
BASE = date(2027, 1, 1)
DUE = BASE + timedelta(days=15)
AS_OF = DUE + timedelta(days=60)                                                   # two full monthly rests


def run(adjs, outstanding, rl=Rulings(), original=100000.0, as_of=AS_OF):
    return evaluate(InvoiceFacts(BASE, outstanding, BASE, None, False, 0, original, tuple(adjs)), SUP, as_of, T, rulings=rl)


def day(n):
    return DUE + timedelta(days=n)


def test_no_adjustments_matches_the_closed_form():
    assert run([], 100000.0).interest == pytest.approx(2010.00, abs=0.01)
    assert run([Adjustment("payment", day(-5), 0.0)], 100000.0).interest == pytest.approx(2010.00, abs=0.01)             # zero event: same path, same answer


def test_part_payment_principal_first_then_interest_first():
    pf = run([Adjustment("payment", day(30), 50000.0)], 50000.0)
    assert pf.interest == pytest.approx(1510.00, abs=0.01) and pf.principal_outstanding == pytest.approx(50000.0) and pf.interest_paid == 0 and pf.adjustments_used == 1
    assert "PAYMENT_ALLOCATION_UNRULED" in pf.review_flags
    inf = run([Adjustment("payment", day(30), 50000.0)], 50000.0, Rulings(payment_allocation="interest_first", reviewer="A", reviewed_on="2026-12-01"))
    assert inf.interest == pytest.approx(510.00, abs=0.01) and inf.interest_paid == pytest.approx(1000.0, abs=0.01) and inf.principal_outstanding == pytest.approx(51000.0)
    assert "PAYMENT_ALLOCATION_UNRULED" not in inf.review_flags


def test_full_principal_payment_leaves_only_interest():
    r = run([Adjustment("payment", day(30), 100000.0)], 0.0)
    assert r.principal_outstanding == 0 and r.interest == 0 and not r.is_overdue                    # nothing left to chase...
    assert r.settled_interest == pytest.approx(1000.00, abs=0.01)                                  # ...but 30 days of interest accrued before it was paid


def test_credit_note_from_date_vs_retroactive():
    cn = [Adjustment("credit_note", day(30), 20000.0)]
    assert run(cn, 80000.0).interest == pytest.approx(1810.00, abs=0.01) and "CREDIT_NOTE_TIMING_UNRULED" in run(cn, 80000.0).review_flags
    retro = run(cn, 80000.0, Rulings(credit_note_timing="retroactive", reviewer="A", reviewed_on="2026-12-01"))
    assert retro.interest == pytest.approx(1608.00, abs=0.01) and "CREDIT_NOTE_TIMING_UNRULED" not in retro.review_flags


def test_payment_before_the_due_date_just_shrinks_the_bill():
    assert run([Adjustment("advance", day(-5), 40000.0)], 60000.0).interest == pytest.approx(1206.00, abs=0.01)


def test_missing_history_is_treated_as_paid_on_the_due_date_and_flagged():
    r = run([Adjustment("tds", day(70), 0.0)], 60000.0)                            # an event exists, but 40,000 of reduction has no record
    assert r.interest == pytest.approx(1206.00, abs=0.01) and "ADJUSTMENT_HISTORY_INCOMPLETE" in r.review_flags


def test_approximate_dates_are_flagged_and_overpayment_never_goes_negative():
    r = run([Adjustment("payment", day(10), 150000.0, True)], 0.0)
    assert "ADJUSTMENT_DATES_APPROXIMATE" in r.review_flags and r.principal_outstanding == 0 and r.interest == 0 and r.settled_interest >= 0


def test_through_period_uses_each_months_rate():
    t2 = RateTable([RateEntry(date(2020, 1, 1), 4.0, True), RateEntry(day(30), 2.0, True)], date(2027, 6, 1))
    f = InvoiceFacts(BASE, 100000.0, BASE, None, False, 0, 100000.0, (Adjustment("payment", day(5), 0.0),))
    base = evaluate(InvoiceFacts(BASE, 100000.0, BASE), SUP, AS_OF, t2, rulings=Rulings(rate_policy="through_period", reviewer="A", reviewed_on="2026-12-01"))
    ev = evaluate(f, SUP, AS_OF, t2, rulings=Rulings(rate_policy="through_period", reviewer="A", reviewed_on="2026-12-01"))
    assert ev.interest == pytest.approx(base.interest, abs=0.01) and ev.interest < 2010
