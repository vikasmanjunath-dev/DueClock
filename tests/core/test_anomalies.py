from datetime import date

from fastapi.testclient import TestClient

from dueclock.core import anomalies as A
from dueclock.core.api import create_core_app

TODAY = date(2027, 6, 1)


def old(**k):
    return {**dict(amount_paise=10000000, outstanding_paise=10000000, invoice_date="2027-05-01", invoice_number="I1", buyer_id="b1"), **k}


def test_classify_change_each_kind_and_quiet_when_nothing_changed():
    assert A.classify_change(old(), old()) == []
    kinds = {k for k, _, _ in A.classify_change(old(), old(amount_paise=9000000, outstanding_paise=11000000, invoice_date="2027-05-02", invoice_number="I2", buyer_id="b2"))}
    assert kinds == {"AMOUNT_CHANGED", "BALANCE_INCREASED", "DATE_CHANGED", "NUMBER_CHANGED", "BUYER_CHANGED"}
    assert A.classify_change(old(), old(amount_paise=9000000), amount_known=False) == []           # the report gives no original amount: not a change
    assert A.classify_change(old(), old(outstanding_paise=5000000)) == []                             # a payment is normal


def test_classify_new():
    assert [k for k, _, _ in A.classify_new({"invoice_date": "2027-07-01"}, TODAY, False)] == ["FUTURE_DATED"]
    assert [k for k, _, _ in A.classify_new({"invoice_date": "2027-01-01"}, TODAY, False)] == ["LATE_ENTRY"]
    assert A.classify_new({"invoice_date": "2027-01-01"}, TODAY, True) == [] and A.classify_new({"invoice_date": "2027-05-30"}, TODAY, False) == []


def test_find_duplicates():
    r = lambda i, n, b="b1", a=100, d="2027-05-01": dict(id=i, invoice_number=n, invoice_date=d, buyer_id=b, amount_paise=a)
    got = {(i, k) for i, k, _, _ in A.find_duplicates([r("1", "A1"), r("2", "A2"), r("3", "B1", a=200), r("4", "C1", "b2"), r("5", "c1", "b3"), r("6", "D1"), r("7", "d1", d="2027-05-09")])}
    assert ("2", "DUPLICATE_SUSPECT") in got and ("5", "NUMBER_REUSED") in got and ("7", "DUPLICATE_NUMBER") in got and not any(i in ("1", "3", "4") for i, _ in got)
    assert A.ref("K", "x") == A.ref("K", "x") and A.ref("K", "x") != A.ref("K", "y")


def rec(guid, num, amount, pending, d="2027-05-20", buyer="Zenith"):
    return dict(guid=guid, invoice_number=num, invoice_date=d, delivery_date=d, buyer_name=buyer, amount=amount, pending_amount=pending)


def sync(c, h, recs):
    assert c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": recs}, headers=h).status_code == 200


def test_flow_through_sync_api_and_dismiss(tmp_path):
    app = create_core_app(str(tmp_path), today_fn=lambda: TODAY)
    c = TestClient(app, follow_redirects=False)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    sync(c, h, [rec("a", "I1", 100000, 100000, "2026-01-01"), rec("b", "I2", 80000, 50000)])
    assert c.get("/v1/anomalies", headers=h).json()["anomalies"] == []                       # first import: an old invoice is history, not a late entry
    store = app.state.control.store_for(app.state.control.authenticate(key))
    store.db.execute("UPDATE invoices SET created_at = '2026-01-01T00:00:00+00:00' WHERE tenant_id = ?", (store.tid,))        # pretend onboarding was long ago
    sync(c, h, [rec("a", "I1", 100000, 100000, "2026-01-01"), rec("b", "I2", 80000, 50000), rec("c", "I3", 80000, 80000), rec("d", "I9", 70000, 70000, "2027-01-01")])
    kinds = sorted(a["kind"] for a in c.get("/v1/anomalies", headers=h).json()["anomalies"])
    assert kinds == ["DUPLICATE_SUSPECT", "LATE_ENTRY"]
    sync(c, h, [rec("b", "I2", 80000, 60000), rec("c", "I3", 80000, 80000)])                  # pending of I2 rises (payment reversed)
    assert "BALANCE_INCREASED" in {a["kind"] for a in c.get("/v1/anomalies", headers=h).json()["anomalies"]}
    n = len(c.get("/v1/anomalies", headers=h).json()["anomalies"])
    sync(c, h, [rec("b", "I2", 80000, 60000), rec("c", "I3", 80000, 80000)])                  # same data again: no repeats
    assert len(c.get("/v1/anomalies", headers=h).json()["anomalies"]) == n
    first = c.get("/v1/anomalies", headers=h).json()["anomalies"][0]
    assert first["meaning"] and c.post(f"/v1/anomalies/{first['id']}/dismiss", headers=h).status_code == 200 and c.post(f"/v1/anomalies/{first['id']}/dismiss", headers=h).status_code == 404
    assert len(c.get("/v1/anomalies", headers=h).json()["anomalies"]) == n - 1 and len(c.get("/v1/anomalies?status=dismissed", headers=h).json()["anomalies"]) == 1
    assert c.get("/v1/anomalies").status_code == 401 and c.get("/v1/anomalies?status=x", headers=h).status_code == 422
    c.post("/app/login", content=f"key={key}", headers={"content-type": "application/x-www-form-urlencoded"})
    assert "data check(s) from Tally need a look" in c.get("/app").text
    page = c.get("/app/insights").text
    assert "Data checks" in page and "Looks fine" in page
    import re
    token = re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)
    aid = re.search(r"/app/anomalies/([0-9a-f]+)/dismiss", page).group(1)
    assert c.post(f"/app/anomalies/{aid}/dismiss", content=f"csrf={token}", headers={"content-type": "application/x-www-form-urlencoded"}).status_code == 303
    assert c.post(f"/app/anomalies/{aid}/dismiss", content="", headers={"content-type": "application/x-www-form-urlencoded"}).status_code == 403
