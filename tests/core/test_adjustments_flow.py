from datetime import date

import pytest
from fastapi.testclient import TestClient

from dueclock.core import certificate as cert
from dueclock.core.api import create_core_app
from dueclock.core.tokens import load_secret

TODAY = date(2027, 3, 20)


@pytest.fixture()
def env(tmp_path):
    app = create_core_app(str(tmp_path), today_fn=lambda: TODAY)
    c = TestClient(app)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    return app, c, h, key, tmp_path


def sync(c, h, pending, amount=100000):
    return c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [dict(
        guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith Tooling Systems Pvt Ltd", amount=amount, pending_amount=pending)]}, headers=h)


def inv(c, h):
    return c.get("/v1/invoices", headers=h).json()["invoices"][0]


def test_manual_adjustment_changes_interest_and_lists(env):
    app, c, h, key, _ = env
    sync(c, h, 100000)
    before = inv(c, h)
    iid = before["id"]
    sync(c, h, 50000)                                   # Tally shows half paid: recorded as an approximate payment dated today
    mid = inv(c, h)
    assert mid["clock"]["adjustments_used"] == 1 and "ADJUSTMENT_DATES_APPROXIMATE" in mid["clock"]["review_flags"]
    adjs = c.get(f"/v1/invoices/{iid}/adjustments", headers=h).json()["adjustments"]
    assert len(adjs) == 1 and adjs[0]["source"] == "tally" and adjs[0]["amount"] == 50000 and adjs[0]["approximate"] == 1
    # the owner knows the real date: replace the guess with the true payment date
    assert c.delete(f"/v1/invoices/{iid}/adjustments/{adjs[0]['id']}", headers=h).status_code == 200
    r = c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "payment", "date": "2027-02-01", "amount": 50000}, headers=h)
    assert r.status_code == 200
    exact = inv(c, h)["clock"]
    assert "ADJUSTMENT_DATES_APPROXIMATE" not in exact["review_flags"] and exact["adjustments_used"] == 1
    assert exact["principal_outstanding"] == 50000.0 and exact["interest"] > 0


def test_validation_scopes_and_audit(env):
    app, c, h, key, _ = env
    sync(c, h, 100000)
    iid = inv(c, h)["id"]
    for body in ({"kind": "gift", "date": "2027-02-01", "amount": 10}, {"kind": "payment", "date": "2027-02-01", "amount": 0}, {"kind": "payment", "date": "2028-01-01", "amount": 10}):
        assert c.post(f"/v1/invoices/{iid}/adjustments", json=body, headers=h).status_code == 422
    assert c.post(f"/v1/invoices/nope/adjustments", json={"kind": "payment", "date": "2027-02-01", "amount": 10}, headers=h).status_code == 404
    assert c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "payment", "date": "2027-02-01", "amount": 10}).status_code == 401
    store = app.state.control.store_for(app.state.control.authenticate(key))
    c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "tds", "date": "2027-02-01", "amount": 10}, headers=h)
    assert "adjustment.add" in [a["action"] for a in store.audit_entries()] and store.audit_verify()["ok"]


def test_bank_match_becomes_a_dated_payment_and_unconfirm_removes_it(env):
    from dueclock.core import reconcile
    from dueclock.core.bank_import import parse_csv
    app, c, h, key, _ = env
    sync(c, h, 100000)
    store = app.state.control.store_for(app.state.control.authenticate(key))
    csv = "Date,Narration,Withdrawal Amt,Deposit Amt\n01/02/27,UPI/412345678901/ZENITH TOOLING SYSTEMS/zenith@icici/INV I1,,\"40,000.00\"\n"
    reconcile.import_credits(store, parse_csv(csv))
    credit = store.list_credits()[0]
    m = store.matches_for_credit(credit["id"])[0]
    reconcile.confirm(store, m["id"], "owner")
    a = store.list_adjustments(inv(c, h)["id"])
    assert len(a) == 1 and a[0]["source"] == "bank" and a[0]["event_date"] == credit["txn_date"] and a[0]["paise"] == 4000000 and not a[0]["approximate"]
    clock = inv(c, h)["clock"]
    assert clock["adjustments_used"] == 1 and clock["principal_outstanding"] == 60000.0
    reconcile.unconfirm(store, m["id"], "owner")
    assert store.list_adjustments(inv(c, h)["id"]) == [] and inv(c, h)["clock"]["adjustments_used"] == 0


def test_certificate_with_adjustments_recomputes(env):
    app, c, h, key, tmp = env
    sync(c, h, 100000)
    iid = inv(c, h)["id"]
    c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "payment", "date": "2027-02-10", "amount": 30000}, headers=h)
    sync(c, h, 70000)                                  # Tally now agrees: no extra event
    got = c.get(f"/v1/invoices/{iid}/certificate", headers=h).json()
    assert got["inputs"]["invoice"]["adjustments"][0]["amount"] == 30000.0 and cert.verify(got, load_secret(str(tmp)))["ok"]
    got["inputs"]["invoice"]["adjustments"][0]["on"] = "2027-03-01"
    assert not cert.verify(got)["ok"]


def test_owner_screen_adds_replaces_and_removes_adjustments(env):
    import re
    app, c, h, key, _ = env
    sync(c, h, 100000)
    iid = inv(c, h)["id"]
    sync(c, h, 60000)                                                                     # Tally shows 40,000 paid: a guessed date
    form = {"content-type": "application/x-www-form-urlencoded"}
    c.post("/app/login", content=f"key={key}", headers=form, follow_redirects=False)
    page = c.get(f"/app/invoices/{iid}").text
    assert "Payments and adjustments" in page and "date is a guess" in page
    token = re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)
    aid = re.search(r"/adjustments/([0-9a-f]+)/delete", page).group(1)
    assert c.post(f"/app/invoices/{iid}/adjustments/{aid}/delete", content=f"csrf={token}", headers=form, follow_redirects=False).headers["location"].endswith("msg=adjustment_removed")
    r = c.post(f"/app/invoices/{iid}/adjustments", content=f"csrf={token}&kind=payment&date=2027-02-01&amount=40%2C000&note=cheque", headers=form, follow_redirects=False)
    assert r.headers["location"].endswith("msg=adjustment")
    page = c.get(f"/app/invoices/{iid}").text
    assert "cheque" in page and "date is a guess" not in page and inv(c, h)["clock"]["adjustments_used"] == 1
    for bad in ("kind=gift&date=2027-02-01&amount=5", "kind=payment&date=2099-01-01&amount=5", "kind=payment&date=2027-02-01&amount=-5", "kind=payment&date=bad&amount=5", "kind=payment&date=2027-02-01&amount=x"):
        assert "err=invalid" in c.post(f"/app/invoices/{iid}/adjustments", content=f"csrf={token}&{bad}", headers=form, follow_redirects=False).headers["location"]
    assert c.post(f"/app/invoices/{iid}/adjustments", content="kind=payment&date=2027-02-01&amount=5", headers=form, follow_redirects=False).status_code == 403
