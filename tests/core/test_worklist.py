from datetime import date

from fastapi.testclient import TestClient

from dueclock.core import worklist as W
from dueclock.core.api import create_core_app

TODAY = date(2027, 2, 1)


def it(name, out, od, **k):
    base = dict(invoice=name, invoice_id=name, buyer=name, outstanding=out, overdue_days=od, days_remaining=-od, daily_interest=0.0, covered=True, status="PENDING", promised_date=None,
                opted_in=True, today=TODAY, year_end_risk=False, decision={"action": "none", "step": None, "reason": "NO_STEP_DUE"})
    base.update(k)
    return base


def test_ranking_follows_stakes_lateness_and_blockers():
    items = [it("small_late", 10000, 60), it("big_late", 500000, 45), it("big_promise_pending", 900000, 40, promised_date=date(2027, 2, 10)),
             it("big_disputed", 900000, 40, status="DISPUTED"), it("broken_promise", 200000, 20, promised_date=date(2027, 1, 25)), it("not_due_far", 100000, 0, days_remaining=20)]
    r = W.build(items)
    names = [x["invoice"] for x in r["items"]]
    assert names[0] == "big_late" and names.index("broken_promise") < names.index("small_late") and "not_due_far" not in names
    assert min(names.index("big_promise_pending"), names.index("big_disputed")) > names.index("small_late") and set(names[-2:]) == {"big_promise_pending", "big_disputed"}
    act = {x["invoice"]: x["action"] for x in r["items"]}
    assert act["big_late"].startswith("Call the buyer") and "not kept" in act["broken_promise"] and act["big_promise_pending"].startswith("Wait") and act["big_disputed"].startswith("Resolve")
    assert [x["rank"] for x in r["items"]] == list(range(1, len(names) + 1)) and r["count"] == 5


def test_actions_for_consent_reminders_year_end_and_interest():
    r = {x["invoice"]: x for x in W.build([
        it("noconsent", 100000, 5, opted_in=False), it("due", 100000, 5, decision={"action": "send", "step": "S3", "reason": "DUE"}),
        it("queued", 100000, 5, decision={"action": "wait", "step": "S3", "reason": "DAILY_CAP"}), it("soon", 50000, 0, days_remaining=2),
        it("ye", 100000, 0, days_remaining=10, year_end_risk=True, decision={"action": "none", "step": None, "reason": "NO_STEP_DUE"}),
        it("interest", 100000, 30, daily_interest=40.0, decision={"action": "send", "step": "S4", "reason": "DUE"}), it("notcov", 100000, 30, covered=False)])["items"]}
    assert "consent" in r["noconsent"]["action"] and '"3 days late" reminder goes out' in r["due"]["action"] and "queued (daily cap)" in r["queued"]["action"] and "Due in 2" in r["soon"]["action"]
    assert r["ye"]["year_end_risk"] and "31 March" in r["ye"]["action"]
    assert any("a day" in w for w in r["interest"]["why"]) and "not on the statutory clock" in r["notcov"]["action"]


def test_api_dashboard_card_and_page(tmp_path):
    app = create_core_app(str(tmp_path), today_fn=lambda: TODAY)
    c = TestClient(app, follow_redirects=False)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [
        dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith", amount=100000, pending_amount=100000),
        dict(guid="b", invoice_number="I2", invoice_date="2027-01-10", delivery_date="2027-01-10", buyer_name="Kaveri", amount=30000, pending_amount=30000)]}, headers=h)
    w = c.get("/v1/worklist", headers=h).json()
    assert w["count"] == 2 and w["items"][0]["invoice"].startswith("Zenith") and "consent" in w["items"][0]["action"] and c.get("/v1/worklist").status_code == 401
    assert c.get("/v1/worklist?limit=1", headers=h).json()["items"].__len__() == 1 and c.get("/v1/worklist?limit=0", headers=h).status_code == 422
    c.post("/app/login", content=f"key={key}", headers={"content-type": "application/x-www-form-urlencoded"})
    assert "<h2>Today</h2>" in c.get("/app").text and "All 2 invoices needing attention" in c.get("/app").text
    p = c.get("/app/worklist").text
    assert "Nothing needs attention" not in p and "Zenith / I1" in p
