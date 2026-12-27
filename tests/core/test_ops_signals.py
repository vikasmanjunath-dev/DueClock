"""T-210..T-213: scheduler age on /v1/ready and counters for refused requests, blocked webhooks and failed sign-ins."""
import time

from fastapi.testclient import TestClient

from dueclock.core.api import create_core_app
from dueclock.core.metrics import REGISTRY, evaluate
from dueclock.core.webhooks import deliver_due


def make(tmp_path, **kw):
    app = create_core_app(str(tmp_path), **kw)
    return app, TestClient(app, follow_redirects=False)


def count(name, **labels):
    return REGISTRY.counter_sum(name, **labels)


def test_ready_reports_how_long_ago_the_scheduler_ran(tmp_path):
    REGISTRY.reset()
    _, c = make(tmp_path)
    assert c.get("/v1/ready").json()["scheduler_last_run_age_s"] is None
    REGISTRY.set("dueclock_scheduler_last_run_timestamp", time.time() - 90)
    assert 89 <= c.get("/v1/ready").json()["scheduler_last_run_age_s"] <= 120


def test_refused_requests_are_counted_by_reason(tmp_path):
    REGISTRY.reset()
    app, c = make(tmp_path, api_rate_per_min=1)
    _, key = app.state.control.create_tenant("Acme")
    codes = [c.get("/v1/invoices", headers={"X-API-Key": key}).status_code for _ in range(3)]
    assert codes == [200, 429, 429] and count("dueclock_refused_requests_total", reason="rate_limit") == 2


def test_many_failed_sign_ins_raise_an_alert(tmp_path):
    REGISTRY.reset()
    _, c = make(tmp_path)
    for _ in range(3):
        assert c.post("/app/login", content="key=dc_wrong", headers={"content-type": "application/x-www-form-urlencoded"}).status_code == 401
    assert count("dueclock_failed_signins_total") == 3
    names = lambda: [a["name"] for a in evaluate(REGISTRY, time.time())]
    assert "FailedSigninSpike" not in names()
    REGISTRY.inc("dueclock_failed_signins_total", v=30)
    assert "FailedSigninSpike" in names()


def test_a_webhook_to_an_internal_address_is_counted(tmp_path):
    REGISTRY.reset()
    app, _ = make(tmp_path)
    tid, _key = app.state.control.create_tenant("Acme")
    store = app.state.control.store_for(app.state.control.context_by_id(tid))
    store.add_webhook_endpoint("https://hooks.example.com/x", ["reminder.sent"])
    store.emit("reminder.sent", {"invoice_id": "i"})
    assert deliver_due(store, resolver=lambda h: ["10.0.0.5"])["sent"] == 0
    assert count("dueclock_webhook_blocked_total") == 1
