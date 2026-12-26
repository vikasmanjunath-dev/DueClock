import re
from datetime import date

from fastapi.testclient import TestClient

from dueclock.core import onboarding as OB
from dueclock.core.api import create_core_app
from dueclock.core.messaging import MockSender

F0 = {"syncs": 0, "invoices": 0, "consented_buyers": 0, "links": 0, "credits": 0}
PROFILE = {"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2024-01-01", "upi_vpa": "acme@icici"}


def test_nothing_done_points_at_the_connector_and_progress_moves_in_order():
    r = OB.build(F0, None, False, False)
    assert r["next"] == "connector" and r["required_done"] == 0 and not r["complete"] and r["steps"][0]["link"]
    r = OB.build({**F0, "syncs": 1, "invoices": 5}, None, False, False)
    assert r["next"] == "profile" and r["required_done"] == 2
    r = OB.build({**F0, "syncs": 1, "invoices": 5}, {"business_name": "A", "category": "MICRO", "activity": "MANUFACTURING"}, False, False)
    assert r["next"] == "consent" and {s["key"]: s["done"] for s in r["steps"]}["profile_full"] is False


def test_complete_when_required_steps_are_done_and_optional_ones_do_not_block():
    r = OB.build({"syncs": 2, "invoices": 9, "consented_buyers": 1, "links": 1, "credits": 0}, PROFILE, False, True)
    assert r["complete"] and r["required_done"] == r["required_total"] == 5 and r["next"] == "sender" and 0 < r["percent"] < 100
    full = OB.build({"syncs": 2, "invoices": 9, "consented_buyers": 1, "links": 1, "credits": 3}, PROFILE, True, False)
    assert full["percent"] == 100 and full["next"] is None
    unknown = OB.build(F0, {"business_name": "A", "category": "UNKNOWN", "activity": "MANUFACTURING"}, False, False)
    assert {s["key"]: s["done"] for s in unknown["steps"]}["profile"] is False


def test_api_page_and_dashboard_banner_follow_real_state(tmp_path):
    app = create_core_app(str(tmp_path), today_fn=lambda: date(2027, 1, 20), sender=MockSender())
    c = TestClient(app, follow_redirects=False)
    _, key = app.state.control.create_tenant("Acme")
    h, form = {"X-API-Key": key}, {"content-type": "application/x-www-form-urlencoded"}
    o = c.get("/v1/onboarding", headers=h).json()
    assert o["next"] == "connector" and c.get("/v1/onboarding").status_code == 401
    c.post("/app/login", content=f"key={key}", headers=form)
    assert "Getting started: 0 of 5" in c.get("/app").text
    c.put("/v1/supplier", json={**PROFILE}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith", amount=1000, pending_amount=1000)]}, headers=h)
    o = c.get("/v1/onboarding", headers=h).json()
    assert o["next"] == "consent" and o["required_done"] == 3 and {s["key"]: s["done"] for s in o["steps"]}["sender"] is True
    inv = c.get("/v1/invoices", headers=h).json()["invoices"][0]
    c.put(f"/v1/buyers/{inv['buyer_id']}/opt-in", json={"source": "pilot_note"}, headers=h)
    c.post(f"/v1/invoices/{inv['id']}/link", headers=h)
    o = c.get("/v1/onboarding", headers=h).json()
    assert o["complete"] and "Getting started" not in c.get("/app").text
    page = c.get("/app/start").text
    assert "You are set up." in page and "Connect TallyPrime" in page and "Done" in page
