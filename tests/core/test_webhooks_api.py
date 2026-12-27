import json
import subprocess
import sys
import os
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from dueclock.core import webhooks as W
from dueclock.core.api import create_core_app
from dueclock.core.messaging import MockSender
from tests.core.test_reminders import Env, rec

PUBLIC = lambda host: ["93.184.216.34"]
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_signature_round_trip_replay_window_and_tamper():
    body = b'{"id":"e1"}'
    h = W.sign("whsec_x", body, 1000)
    assert W.verify_signature("whsec_x", body, h, now=1100) and not W.verify_signature("whsec_x", body + b" ", h, now=1100) and not W.verify_signature("other", body, h, now=1100)
    assert not W.verify_signature("whsec_x", body, h, now=1000 + 301) and not W.verify_signature("whsec_x", body, "garbage", now=1000) and not W.verify_signature("whsec_x", body, "", now=1000)


def test_ssrf_guard():
    v = lambda url, addrs=("93.184.216.34",): W.validate_url(url, lambda h: list(addrs))
    assert v("https://hooks.example.com/dc") == ""
    assert "https" in v("http://hooks.example.com/dc") and "https" in v("ftp://x") and "valid" in v("https://user:pw@hooks.example.com/") and "valid" in v("https:///nohost")
    for ip in ("127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", "0.0.0.0", "172.16.0.9"):
        assert "private" in v("https://evil.example.com/", (ip,))
    assert "does not resolve" in W.validate_url("https://nope.invalid/", lambda h: (_ for _ in ()).throw(OSError()))


def mk(tmp_path, **kw):
    app = create_core_app(str(tmp_path), today_fn=lambda: datetime(2027, 1, 20).date(), **kw)
    c = TestClient(app)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    return app, c, h, key


class Recv:
    def __init__(self, statuses=None):
        self.calls, self.statuses = [], list(statuses or [])

    def __call__(self, req: httpx.Request):
        self.calls.append(req)
        return httpx.Response(self.statuses.pop(0) if self.statuses else 200)


def run(store, recv, now):
    return W.deliver_due(store, now, httpx.Client(transport=httpx.MockTransport(recv)), PUBLIC)


def test_endpoint_api_validation_secret_once_and_isolation(tmp_path, monkeypatch):
    app, c, h, key = mk(tmp_path)
    monkeypatch.setattr(W, "_resolve", PUBLIC)
    monkeypatch.setattr(W.validate_url, "__defaults__", (PUBLIC,))
    r = c.post("/v1/webhook-endpoints", json={"url": "https://hooks.example.com/dc", "events": ["invoice.created"]}, headers=h)
    assert r.status_code == 200 and r.json()["secret"].startswith("whsec_")
    lst = c.get("/v1/webhook-endpoints", headers=h).json()
    assert len(lst["endpoints"]) == 1 and "secret" not in lst["endpoints"][0] and "invoice.created" in lst["events"]
    for body in ({"url": "http://hooks.example.com/dc"}, {"url": "https://hooks.example.com/dc", "events": ["nope"]}):
        assert c.post("/v1/webhook-endpoints", json=body, headers=h).status_code == 422
    _, other = app.state.control.create_tenant("Other")
    assert c.get("/v1/webhook-endpoints", headers={"X-API-Key": other}).json()["endpoints"] == [] and c.delete(f"/v1/webhook-endpoints/{r.json()['id']}", headers={"X-API-Key": other}).status_code == 404
    assert c.delete(f"/v1/webhook-endpoints/{r.json()['id']}", headers=h).status_code == 200 and c.post("/v1/webhook-endpoints", json={"url": "https://x.example.com"}).status_code == 401


def test_events_flow_deliver_signed_and_retry_then_die(tmp_path):
    app, c, h, key = mk(tmp_path)
    store = app.state.control.store_for(app.state.control.authenticate(key))
    ep = store.add_webhook_endpoint("https://hooks.example.com/dc", ["invoice.created", "invoice.paid", "buyer.promise"])
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith", amount=1000, pending_amount=1000)]}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith", amount=1000, pending_amount=0)]}, headers=h)
    iid = c.get("/v1/invoices?include_paid=true", headers=h).json()["invoices"][0]["id"]
    store.add_event(iid, None, "promise", {"date": "2027-01-25"})
    pend = store.list_webhook_deliveries("pending")
    assert sorted(p["event_type"] for p in pend) == ["buyer.promise", "invoice.created", "invoice.paid"]                    # invoice.updated not subscribed
    now = datetime(2027, 1, 20, tzinfo=timezone.utc)
    recv = Recv()
    assert run(store, recv, now) == {"sent": 3, "retry": 0, "dead": 0}
    req = recv.calls[0]
    body = req.content
    assert W.verify_signature(ep["secret"], body, req.headers["x-dueclock-signature"], now=int(__import__("time").time())) and json.loads(body)["type"] in ("invoice.created", "invoice.paid", "buyer.promise")
    assert req.headers["x-dueclock-event"] and req.headers["x-dueclock-delivery"] and store.list_webhook_deliveries("sent")
    # failing endpoint: backoff, then dead and auto-disabled
    store.emit("webhook.test", {})
    store.db.execute("UPDATE webhook_endpoints SET events = '*' WHERE tenant_id = ?", (store.tid,))
    store.emit("webhook.test", {})
    bad = Recv([500] * 20)
    t = now
    for attempt in range(W.MAX_ATTEMPTS):
        res = run(store, bad, t)
        t += timedelta(days=2)
    assert res["dead"] >= 1 and store.list_webhook_deliveries("dead")
    assert store.get_webhook_endpoint(ep["id"])["consecutive_dead"] >= 1


def test_backoff_schedule_and_internal_urls_never_called(tmp_path):
    app, c, h, key = mk(tmp_path)
    store = app.state.control.store_for(app.state.control.authenticate(key))
    store.add_webhook_endpoint("https://hooks.example.com/dc", ["*"])
    store.emit("webhook.test", {})
    now = datetime(2027, 1, 20, tzinfo=timezone.utc)
    recv = Recv([503])
    assert run(store, recv, now)["retry"] == 1
    row = store.list_webhook_deliveries()[0]
    assert row["status"] == "pending" and row["attempts"] == 1 and row["next_attempt_at"] == (now + timedelta(minutes=1)).isoformat(timespec="seconds") and "503" in row["last_error"]
    assert run(store, recv, now)["sent"] == 0 and len(recv.calls) == 1                           # not due yet
    store.db.execute("UPDATE webhook_endpoints SET url = ? WHERE tenant_id = ?", ("https://internal.example.com/", store.tid))
    internal = Recv()
    res = W.deliver_due(store, now + timedelta(minutes=2), httpx.Client(transport=httpx.MockTransport(internal)), lambda host: ["10.1.2.3"])
    assert res["dead"] == 1 and internal.calls == []                                             # re-checked at delivery time: DNS rebinding cannot reach the inside


def test_run_endpoint_and_other_events(tmp_path, monkeypatch):
    e = Env(tmp_path, records=[rec(1, date_="2027-01-01")])
    store = e.store
    store.add_webhook_endpoint("https://hooks.example.com/dc", ["*"])
    e.run()
    kinds = {d["event_type"] for d in store.list_webhook_deliveries()}
    assert "reminder.sent" in kinds


def test_rate_limit_429_with_retry_after_and_health_exempt(tmp_path):
    app, c, h, key = mk(tmp_path, api_rate_per_min=5)
    codes = [c.get("/v1/invoices", headers=h).status_code for _ in range(8)]
    assert codes[:4] == [200] * 4 and 429 in codes[4:]        # the supplier PUT in mk() already used one
    r = c.get("/v1/invoices", headers=h)
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1 and all(c.get("/v1/health").status_code == 200 for _ in range(10))
    _, other = app.state.control.create_tenant("Other")
    assert c.get("/v1/invoices", headers={"X-API-Key": other}).status_code == 200                 # per key, not global


def test_sandbox_tenant_never_sends_and_has_data(tmp_path):
    from dueclock.core.sandbox import seed
    app, c, h, key = mk(tmp_path, sender=MockSender())
    store = app.state.control.store_for(app.state.control.authenticate(key))
    info = seed(store, datetime(2027, 1, 20).date())
    assert info["invoices"] == 12 and store.get_setting("sandbox") == "1"
    r = c.post("/v1/reminders/run", headers=h).json()
    assert r["status"] == "sandbox" and r["sent"] == 0 and len(app.state.engine.sender.sent) == 0
    assert len(c.get("/v1/invoices", headers=h).json()["invoices"]) >= 9 and c.get("/v1/worklist", headers=h).json()["count"] >= 1


def test_python_sdk_against_the_app(tmp_path):
    sys.path.insert(0, os.path.join(ROOT, "sdk", "python"))
    import dueclock_client as SDK
    app, c, h, key = mk(tmp_path)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith", amount=100000, pending_amount=100000)]}, headers=h)
    dc = SDK.DueClock("http://testserver", key, http=c)
    inv = dc.invoices()["invoices"][0]
    assert inv["invoice_number"] == "I1" and dc.certificate(inv["id"])["result"]["interest"] > 0 and dc.worklist()["count"] == 1
    dc.add_adjustment(inv["id"], "payment", "2027-01-10", 1000)
    assert dc.upload_evidence(inv["id"], "POD", "p.pdf", b"%PDF-1.4\n%%EOF")["kind"] == "POD" and dc.evidence_bundle(inv["id"])[:2] == b"PK"
    with pytest.raises(SDK.ApiError) as e:
        dc.invoice("nope")
    assert e.value.status == 404
    bad = SDK.DueClock("http://testserver", "dc_wrong", http=c)
    with pytest.raises(SDK.ApiError) as e:
        bad.invoices()
    assert e.value.status == 401
    body = b'{"a":1}'
    assert SDK.verify_webhook("s", body, W.sign("s", body)) and not SDK.verify_webhook("s", body + b"x", W.sign("s", body))


@pytest.mark.skipif(subprocess.run(["which", "node"], capture_output=True).returncode != 0, reason="node not installed")
def test_js_sdk_verifies_python_signatures():
    body = b'{"id":"e1","type":"invoice.created"}'
    good = W.sign("whsec_abc", body)
    script = f"""import {{ verifyWebhook }} from {json.dumps('file://' + os.path.join(ROOT, 'sdk', 'js', 'dueclock.mjs'))};
const body = Buffer.from({json.dumps(body.decode())});
console.log(JSON.stringify([verifyWebhook("whsec_abc", body, {json.dumps(good)}), verifyWebhook("whsec_abc", Buffer.from("x"), {json.dumps(good)}), verifyWebhook("bad", body, {json.dumps(good)}), verifyWebhook("whsec_abc", body, "t=1,v1=00")]));"""
    out = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip()) == [True, False, False, False]


def _two_endpoints(tmp_path, n_events=3):
    app, c, h, key = mk(tmp_path)
    store = app.state.control.store_for(app.state.control.authenticate(key))
    store.add_webhook_endpoint("https://slow.example.com/dc", ["*"])
    store.add_webhook_endpoint("https://ok.example.com/dc", ["*"])
    for _ in range(n_events):
        store.emit("webhook.test", {})
    return store, datetime(2027, 1, 20, tzinfo=timezone.utc)


def test_a_timing_out_endpoint_is_tried_once_per_pass_and_does_not_block_the_others(tmp_path):
    store, now = _two_endpoints(tmp_path)
    calls = []

    def recv(req: httpx.Request):
        calls.append(req.url.host)
        if req.url.host == "slow.example.com":
            raise httpx.ReadTimeout("slow", request=req)
        return httpx.Response(200)
    res = W.deliver_due(store, now, httpx.Client(transport=httpx.MockTransport(recv)), PUBLIC)
    assert calls.count("slow.example.com") == 1 and calls.count("ok.example.com") == 3          # one attempt at the hung endpoint, the healthy one fully served
    assert res["sent"] == 3 and res["retry"] == 1
    untouched = [d for d in store.list_webhook_deliveries() if d["status"] == "pending" and d["attempts"] == 0]
    assert len(untouched) == 2                                                                     # the other two rows for it wait for the next pass, attempts not burned


def test_a_malformed_response_or_error_type_does_not_abort_the_pass_and_the_time_budget_stops_new_deliveries(tmp_path):
    store, now = _two_endpoints(tmp_path, 2)

    def recv(req: httpx.Request):
        if req.url.host == "slow.example.com":
            raise httpx.InvalidURL("bad")                                                          # not an httpx.HTTPError
        return httpx.Response(200)
    res = W.deliver_due(store, now, httpx.Client(transport=httpx.MockTransport(recv)), PUBLIC)
    assert res["sent"] == 2 and res["retry"] == 2
    ticks = iter(range(0, 1000, 100))                                                              # each clock reading is 100 s later: the 90 s budget is gone after the first row
    store2, now2 = _two_endpoints(tmp_path / "b", 3)
    calls = []
    res2 = W.deliver_due(store2, now2, httpx.Client(transport=httpx.MockTransport(lambda r: calls.append(1) or httpx.Response(200))), PUBLIC, clock=lambda: next(ticks))
    assert calls == [] and res2 == {"sent": 0, "retry": 0, "dead": 0}                              # budget spent before the first delivery: all stay due
