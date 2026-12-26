from datetime import date

from fastapi.testclient import TestClient

from dueclock.core import promises as PM
from dueclock.core import forecast as FC, predict as P
from dueclock.core.api import create_core_app

TODAY = date(2027, 3, 1)
D = date


def test_outcomes():
    assert PM.outcome(D(2027, 2, 10), D(2027, 2, 1), D(2027, 2, 10), TODAY) == "kept"
    assert PM.outcome(D(2027, 2, 10), D(2027, 2, 1), D(2027, 2, 12), TODAY) == "kept"                 # two days of grace
    assert PM.outcome(D(2027, 2, 10), D(2027, 2, 1), D(2027, 2, 13), TODAY) == "broken"
    assert PM.outcome(D(2027, 2, 10), D(2027, 2, 1), None, TODAY) == "broken"
    assert PM.outcome(D(2027, 3, 10), D(2027, 2, 25), None, TODAY) == "pending"
    assert PM.outcome(D(2027, 2, 10), D(2027, 2, 11), D(2027, 2, 9), TODAY) == "broken"               # paid before the promise was made: not their promise kept


def test_reliability_is_softened_by_a_neutral_prior():
    assert PM.reliability(0, 0) == 0.6 and PM.reliability(1, 0) < 0.8 and PM.reliability(0, 1) > 0.3
    assert PM.reliability(9, 1) >= 0.85 and PM.reliability(1, 9) < 0.2


def test_by_buyer_groups_and_counts():
    pr = [dict(invoice_id="i1", buyer_id="b", promised_on=D(2027, 2, 10), made_on=D(2027, 2, 1)), dict(invoice_id="i2", buyer_id="b", promised_on=D(2027, 2, 10), made_on=D(2027, 2, 1)),
          dict(invoice_id="i3", buyer_id="c", promised_on=D(2027, 3, 20), made_on=D(2027, 2, 28))]
    r = PM.by_buyer(pr, {"i1": D(2027, 2, 9)}, TODAY)
    assert r["b"]["kept"] == 1 and r["b"]["broken"] == 1 and r["b"]["promises"] == 2 and r["c"]["pending"] == 1 and r["c"]["p_keep"] == 0.6


def test_forecast_uses_each_buyers_reliability():
    m = P.Model([P.Obs("x", 200)] * 10)
    base = dict(outstanding=100000.0, due_date=TODAY - __import__("datetime").timedelta(days=10), overdue_days=10, buyer_id="x", promised_date=TODAY + __import__("datetime").timedelta(days=9))
    keeps, breaks = FC.forecast([{**base, "promise_p": 0.95}], m, TODAY, runs=200), FC.forecast([{**base, "promise_p": 0.05}], m, TODAY, runs=200)
    assert keeps["weeks"][1]["expected"] > 90000 and breaks["weeks"][1]["expected"] < 10000


def test_end_to_end_stats_in_api_page_forecast_and_worklist(tmp_path):
    app = create_core_app(str(tmp_path), today_fn=lambda: TODAY)
    c = TestClient(app, follow_redirects=False)
    _, key = app.state.control.create_tenant("Acme")
    h, form = {"X-API-Key": key}, {"content-type": "application/x-www-form-urlencoded"}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    rec = lambda g, n, pend: dict(guid=g, invoice_number=n, invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith", amount=10000, pending_amount=pend)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [rec("a", "I1", 10000), rec("b", "I2", 10000), rec("c", "I3", 10000)]}, headers=h)
    ids = {i["invoice_number"]: i["id"] for i in c.get("/v1/invoices", headers=h).json()["invoices"]}
    store = app.state.control.store_for(app.state.control.authenticate(key))
    for n, promised in (("I1", "2027-02-10"), ("I2", "2027-02-12")):                       # two past promises
        store.add_event(ids[n], None, "promise", {"date": promised}, at="2027-02-05T10:00:00+00:00")
    store.add_adjustment(ids["I1"], "payment", "2027-02-10", 1000000, "manual", "m1")        # I1 paid in full on the promised day: kept
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [rec("a", "I1", 0), rec("b", "I2", 10000), rec("c", "I3", 10000)]}, headers=h)
    stats = app.state.promise_stats(store, TODAY)
    b = next(iter(stats.values()))
    assert (b["kept"], b["broken"], b["pending"]) == (1, 1, 0) and b["p_keep"] == PM.reliability(1, 1)
    c.post("/app/login", content=f"key={key}", headers=form)
    assert "Promises by this buyer: 1 kept, 1 broken" in c.get(f"/app/invoices/{ids['I3']}").text
    wl = c.get("/v1/worklist", headers=h).json()["items"]
    assert any("kept 1 of 2 past promises" in " ".join(x["why"]) for x in wl)
