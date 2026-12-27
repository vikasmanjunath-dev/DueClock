import random
from datetime import date, timedelta

from fastapi.testclient import TestClient

from dueclock.core import forecast as FC, predict as P
from dueclock.core.api import create_core_app
from tests.core.test_predict import synthetic

AS_OF = date(2027, 3, 1)


def items_for(buyers, n_each=3, od=0, amount=100000.0):
    return [dict(outstanding=amount, due_date=AS_OF - timedelta(days=od), overdue_days=od, buyer_id=b, promised_date=None) for b in buyers for _ in range(n_each)]


def test_forecast_is_deterministic_and_totals_add_up():
    m = P.Model([P.Obs("a", 5)] * 5 + [P.Obs("b", 40)] * 5)
    f1, f2 = FC.forecast(items_for(["a", "b"]), m, AS_OF), FC.forecast(items_for(["a", "b"]), m, AS_OF)
    assert f1 == f2 and len(f1["weeks"]) == 13 and abs(f1["expected_within_horizon"] + f1["expected_beyond_horizon"] - f1["outstanding"]) < 1
    cum = [w["cumulative_expected"] for w in f1["weeks"]]
    assert cum == sorted(cum) and all(w["low"] <= w["median"] <= w["high"] for w in f1["weeks"])
    assert "60%" in " ".join(f1["assumptions"])


def test_timing_follows_the_buyers_history():
    m = P.Model([P.Obs("fast", 0)] * 10 + [P.Obs("slow", 100)] * 10)
    fast, slow = FC.forecast(items_for(["fast"]), m, AS_OF, runs=100), FC.forecast(items_for(["slow"]), m, AS_OF, runs=100)
    assert fast["expected_within_horizon"] > 0.8 * fast["outstanding"] and slow["expected_within_horizon"] < 0.25 * slow["outstanding"]        # the portfolio prior keeps both off the extremes


def test_promise_moves_money_to_the_promised_week():
    m = P.Model([P.Obs("x", 100)] * 10)
    it = items_for(["x"], 1, od=10)
    it[0]["promised_date"] = AS_OF + timedelta(days=9)
    f = FC.forecast(it, m, AS_OF, runs=300)
    assert 0.5 * 100000 < f["weeks"][1]["expected"] < 0.7 * 100000 and f["weeks"][1]["expected"] > f["weeks"][0]["expected"]        # week 2 holds the promised 60%


def test_calibration_against_known_behaviour():
    """Buyers really pay as the synthetic distributions say; the forecast built from a training sample must land close to what actually arrives."""
    data = synthetic(n_per_buyer=200, seed=21)
    m = P.Model([P.Obs(b, v) for b, vs in data.items() for v in vs[:150]])
    its = items_for(list(data), n_each=8, od=0)
    f = FC.forecast(its, m, AS_OF, runs=300)
    rng, realised = random.Random(5), []
    for _ in range(200):
        total = 0.0
        for it in its:
            late = rng.choice(data[it["buyer_id"]][150:])
            if (it["due_date"] + timedelta(days=late) - AS_OF).days < 91:
                total += it["outstanding"]
        realised.append(total)
    mean = sum(realised) / len(realised)
    assert abs(f["expected_within_horizon"] - mean) / mean < 0.08
    lo, hi = f["weeks"][-1]["cumulative_low"], f["weeks"][-1]["cumulative_high"]
    assert lo <= mean <= hi


def test_api_predictions_forecast_and_pages(tmp_path):
    app = create_core_app(str(tmp_path), today_fn=lambda: date(2027, 3, 1))
    c = TestClient(app, follow_redirects=False)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    rec = lambda g, n, d, amt, pend, b="Zenith": dict(guid=g, invoice_number=n, invoice_date=d, delivery_date=d, buyer_name=b, amount=amt, pending_amount=pend)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [rec("a", "I1", "2027-01-01", 100000, 100000), rec("b", "I2", "2027-02-01", 50000, 50000)]}, headers=h)
    r = c.get("/v1/predictions", headers=h).json()
    assert r["history_invoices"] == 0 and {p["method"] for p in r["predictions"]} == {"default"} and "not a promise" in r["caveat"]
    iid = next(p["invoice_id"] for p in r["predictions"] if p["invoice"].endswith("I1"))
    c.post("/app/login", content=f"key={key}", headers={"content-type": "application/x-www-form-urlencoded"})
    assert "No payment history yet" in c.get(f"/app/invoices/{iid}").text
    # a paid history appears: a payment recorded on a known date
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [rec("p%d" % i, "P%d" % i, "2026-11-01", 10000, 10000) for i in range(6)]}, headers=h)
    for inv in c.get("/v1/invoices", headers=h).json()["invoices"]:
        if inv["invoice_number"].startswith("P"):
            c.post(f"/v1/invoices/{inv['id']}/adjustments", json={"kind": "payment", "date": "2027-01-20", "amount": 10000}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [rec("p%d" % i, "P%d" % i, "2026-11-01", 10000, 0) for i in range(6)]}, headers=h)
    r2 = c.get("/v1/predictions", headers=h).json()
    assert r2["history_invoices"] == 6
    p1 = next(p for p in r2["predictions"] if p["invoice"].endswith("I1"))
    assert p1["method"] == "buyer_history" and p1["expected_late_days"] == 65 and p1["based_on_buyer_invoices"] == 6          # paid 65 days after the 16 Nov due date
    assert "Expected payment" in c.get(f"/app/invoices/{iid}").text
    f = c.get("/v1/forecast", headers=h).json()
    assert len(f["weeks"]) == 13 and f["history_invoices"] == 6 and c.get("/v1/forecast").status_code == 401 and c.get("/v1/predictions").status_code == 401
    page = c.get("/app/insights").text
    assert "Expected collections, next 13 weeks" in page
    wl = c.get("/v1/worklist", headers=h).json()["items"]
    assert any("usually pays about" in " ".join(x["why"]) for x in wl)


def test_run_count_shrinks_for_large_books_without_changing_the_answer_materially():
    assert [FC.adaptive_runs(n) for n in (0, 1, 1000, 2000, 4000, 5000, 100000)] == [400, 400, 400, 200, 100, 100, 100]
    m = P.Model([P.Obs(f"b{i % 20}", (i * 7) % 60) for i in range(200)])
    big = [dict(outstanding=1000.0 + i, due_date=AS_OF - timedelta(days=i % 90), overdue_days=i % 90, buyer_id=f"b{i % 20}", promised_date=None) for i in range(1500)]
    auto, full = FC.forecast(big, m, AS_OF), FC.forecast(big, m, AS_OF, runs=400)
    assert any("266 simulated runs" in a for a in auto["assumptions"]) and any("400 simulated runs" in a for a in full["assumptions"])
    drift = abs(auto["expected_within_horizon"] - full["expected_within_horizon"]) / full["expected_within_horizon"]
    assert drift < 0.02, drift                                                          # the expected total moves by under 2% when the run count drops by a third
