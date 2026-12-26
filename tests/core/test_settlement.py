from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from dueclock.core.api import create_core_app
from dueclock.core.clock import InvoiceFacts, SupplierFacts
from dueclock.core.rates import RateEntry, RateTable
from dueclock.core.rulings import Rulings
from dueclock.core.settlement import settle

T = RateTable([RateEntry(date(2020, 1, 1), 4.0, True)], date(2027, 6, 1))           # 12% a year, 1% a month
SUP = SupplierFacts("MICRO", "MANUFACTURING", date(2020, 1, 1))
BASE = date(2027, 1, 1)
DUE = BASE + timedelta(days=15)
F = InvoiceFacts(BASE, 100000.0, BASE)


def test_full_settlement_with_waiver_and_discount():
    r = settle(F, SUP, DUE + timedelta(days=60), T, Rulings(), waive_interest_pct=50, early_discount_pct=1)
    assert r["owed_on_pay_date"] == {"principal": 100000.0, "interest": pytest.approx(2010.0, abs=0.01), "total": pytest.approx(102010.0, abs=0.01)}
    fs = r["full_settlement"]
    assert fs["interest_waived"] == pytest.approx(1005.0, abs=0.01) and fs["early_payment_discount"] == 1000.0 and fs["payable"] == pytest.approx(100005.0, abs=0.01)
    assert fs["seller_gives_up"] == pytest.approx(2005.0, abs=0.01) and "after the due date" in fs["note"]
    assert "part_payment" not in r


def test_pay_date_changes_the_amount_and_before_due_has_no_interest():
    early = settle(F, SUP, DUE + timedelta(days=60), T, Rulings(), pay_on=DUE - timedelta(days=3))
    assert early["owed_on_pay_date"]["interest"] == 0 and early["overdue_days"] == 0
    assert settle(F, SUP, DUE + timedelta(days=60), T, Rulings(), pay_on=DUE + timedelta(days=30))["owed_on_pay_date"]["interest"] == pytest.approx(1000.0, abs=0.01)


def test_part_payment_shows_both_allocation_rules_until_ruled():
    r = settle(F, SUP, DUE + timedelta(days=30), T, Rulings(), pay_amount=40000.0)
    pp = r["part_payment"]
    assert not r["allocation_ruled"] and "both shown" in pp["applied_rule"]
    pf, inf = pp["if_applied"]["principal_first"], pp["if_applied"]["interest_first"]
    assert pf["principal_remaining"] == 60000.0 and pf["interest_remaining"] == pytest.approx(1000.0, abs=0.01) and pf["interest_paid_by_this_payment"] == 0
    assert inf["principal_remaining"] == pytest.approx(61000.0, abs=0.01) and inf["interest_remaining"] == 0 and inf["interest_paid_by_this_payment"] == pytest.approx(1000.0, abs=0.01)
    ruled = settle(F, SUP, DUE + timedelta(days=30), T, Rulings(payment_allocation="interest_first", reviewer="A", reviewed_on="2026-12-01"), pay_amount=40000.0)
    assert ruled["allocation_ruled"] and ruled["part_payment"]["applied_rule"] == "interest_first"


def test_not_covered_seller_owes_no_interest_and_bad_input_is_refused():
    r = settle(F, SupplierFacts("MICRO", "TRADING", date(2020, 1, 1)), DUE + timedelta(days=60), T, Rulings())
    assert not r["covered"] and r["owed_on_pay_date"]["interest"] == 0
    for kw in ({"waive_interest_pct": 101}, {"early_discount_pct": -1}, {"pay_amount": 0}):
        with pytest.raises(ValueError):
            settle(F, SUP, DUE, T, Rulings(), **kw)


def test_api(tmp_path):
    app = create_core_app(str(tmp_path), today_fn=lambda: date(2027, 3, 20))
    c = TestClient(app)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith", amount=100000, pending_amount=100000)]}, headers=h)
    iid = c.get("/v1/invoices", headers=h).json()["invoices"][0]["id"]
    r = c.post(f"/v1/invoices/{iid}/settlement", json={"pay_amount": 20000, "waive_interest_pct": 100}, headers=h).json()
    assert r["owed_on_pay_date"]["interest"] > 0 and r["full_settlement"]["interest_waived"] == r["owed_on_pay_date"]["interest"] and set(r["part_payment"]["if_applied"]) == {"principal_first", "interest_first"}
    assert c.post(f"/v1/invoices/{iid}/settlement", json={"waive_interest_pct": 150}, headers=h).status_code == 422
    assert c.post("/v1/invoices/nope/settlement", json={}, headers=h).status_code == 404 and c.post(f"/v1/invoices/{iid}/settlement", json={}).status_code == 401


def test_paying_all_the_principal_leaves_exactly_the_interest_under_principal_first():
    r = settle(F, SUP, DUE + timedelta(days=30), T, Rulings(), pay_amount=100000.0)["part_payment"]["if_applied"]
    pf = r["principal_first"]
    assert pf == {"principal_remaining": 0.0, "interest_remaining": pytest.approx(1000.0, abs=0.01), "total_remaining": pytest.approx(1000.0, abs=0.01), "interest_paid_by_this_payment": 0.0}
    assert r["interest_first"]["interest_remaining"] == 0.0 and r["interest_first"]["total_remaining"] == pytest.approx(1000.0, abs=0.01)     # same total, different split


def test_smallest_payments_are_accepted_and_zero_is_refused():
    for amount in (0.5, 1.0):
        assert settle(F, SUP, DUE + timedelta(days=30), T, Rulings(), pay_amount=amount)["part_payment"]["amount"] == amount
    for bad in (0.0, -1.0):
        with pytest.raises(ValueError):
            settle(F, SUP, DUE + timedelta(days=30), T, Rulings(), pay_amount=bad)


def test_the_late_discount_note_needs_both_a_discount_and_a_pay_date_after_the_due_date():
    late, early = DUE + timedelta(days=30), DUE - timedelta(days=2)
    assert "after the due date" in settle(F, SUP, late, T, Rulings(), early_discount_pct=1)["full_settlement"]["note"]
    assert settle(F, SUP, late, T, Rulings(), early_discount_pct=0)["full_settlement"]["note"] == ""            # late but no discount
    assert settle(F, SUP, early, T, Rulings(), early_discount_pct=1)["full_settlement"]["note"] == ""           # a discount but paid in time
    assert settle(F, SUP, late, T, Rulings(), pay_on=early, early_discount_pct=1)["full_settlement"]["note"] == ""


def test_partial_payment_totals_add_principal_and_interest_exactly():
    r = settle(F, SUP, DUE + timedelta(days=30), T, Rulings(), pay_amount=40000.0)["part_payment"]["if_applied"]
    assert r["principal_first"]["total_remaining"] == pytest.approx(61000.0, abs=0.005) and r["interest_first"]["total_remaining"] == pytest.approx(61000.0, abs=0.005)


def test_an_invoice_with_earlier_payments_is_settled_like_one_with_its_original_amount_stated():
    from dueclock.core.clock import Adjustment
    earlier = Adjustment("payment", DUE + timedelta(days=10), 40000.0)
    implicit = InvoiceFacts(BASE, 60000.0, BASE, adjustments=(earlier,))
    explicit = InvoiceFacts(BASE, 60000.0, BASE, adjustments=(earlier,), original_amount=100000.0)
    a = settle(implicit, SUP, DUE + timedelta(days=60), T, Rulings(), pay_amount=10000.0)
    b = settle(explicit, SUP, DUE + timedelta(days=60), T, Rulings(), pay_amount=10000.0)
    assert a["part_payment"] == b["part_payment"] and a["owed_on_pay_date"] == b["owed_on_pay_date"]
    assert a["part_payment"]["if_applied"]["principal_first"]["principal_remaining"] == 50000.0


def test_percentages_are_capped_at_100_and_amounts_round_to_paise():
    for kw in ({"waive_interest_pct": 100.5}, {"early_discount_pct": 100.5}, {"waive_interest_pct": -0.1}):
        with pytest.raises(ValueError):
            settle(F, SUP, DUE + timedelta(days=30), T, Rulings(), **kw)
    assert settle(F, SUP, DUE + timedelta(days=30), T, Rulings(), waive_interest_pct=100, early_discount_pct=100)["full_settlement"]["payable"] == 0.0
    r = settle(F, SUP, DUE + timedelta(days=30), T, Rulings(), waive_interest_pct=33.3333, early_discount_pct=0.3333, pay_amount=100.567)
    assert r["full_settlement"]["interest_waived"] == 333.33 and r["full_settlement"]["early_payment_discount"] == 333.3 and r["part_payment"]["amount"] == 100.57       # whole paise


def test_no_late_note_on_the_due_date_itself():
    assert settle(F, SUP, DUE, T, Rulings(), early_discount_pct=1)["full_settlement"]["note"] == ""
