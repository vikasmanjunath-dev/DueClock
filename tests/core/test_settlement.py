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
