import re
import time

import pytest

from dueclock.core import metrics as M, synthetic
from dueclock.core.metrics import REGISTRY, Registry, evaluate
from tests.core.test_reminders import Env, rec


@pytest.fixture(autouse=True)
def clean():
    REGISTRY.reset()
    yield
    REGISTRY.reset()


def test_registry_renders_prometheus_text_with_buckets_and_no_label_injection():
    r = Registry()
    r.inc("dueclock_http_requests_total", {"route": '/v1/x"{evil}', "status": "2xx"}, 3)
    r.observe("dueclock_http_request_seconds", 0.07, {"route": "/a"})
    r.observe("dueclock_http_request_seconds", 3.0, {"route": "/a"})
    r.set("dueclock_scheduler_interval_seconds", 3600)
    t = r.render()
    assert 'dueclock_http_requests_total{route="/v1/x{evil}",status="2xx"} 3' in t and "# TYPE dueclock_http_request_seconds histogram" in t
    assert 'dueclock_http_request_seconds_bucket{route="/a",le="0.1"} 1' in t and 'le="+Inf"} 2' in t and "dueclock_http_request_seconds_count{route=\"/a\"} 2" in t
    assert r.latency_quantile(0.5) == 0.1 and r.latency_quantile(0.99) == 5.0 and Registry().latency_quantile(0.5) is None


def test_metrics_endpoint_is_off_without_a_token_and_labels_are_route_templates(tmp_path, monkeypatch):
    e = Env(tmp_path)
    monkeypatch.delenv("DUECLOCK_METRICS_TOKEN", raising=False)
    assert e.c.get("/v1/metrics").status_code == 404
    monkeypatch.setenv("DUECLOCK_METRICS_TOKEN", "m-secret-token")
    assert e.c.get("/v1/metrics").status_code == 401 and e.c.get("/v1/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    iid = e.invoices()["INV/1"]["id"]
    e.c.get(f"/v1/invoices/{iid}", headers=e.h)
    e.c.get("/p/not-a-real-token-123")
    e.c.get("/no/such/page/at/all")
    text = e.c.get("/v1/metrics", headers={"Authorization": "Bearer m-secret-token"}).text
    assert 'route="/v1/invoices/{invoice_id}",status="2xx"' in text and iid not in text and "not-a-real-token" not in text and 'route="unmatched"' in text and e.h["X-API-Key"] not in text
    assert e.c.get("/v1/slo", headers={"Authorization": "Bearer m-secret-token"}).json() == {"status": "ok", "alerts": []}


def test_fault_drill_alerts_fire_and_clear():
    now = time.time()
    assert evaluate(REGISTRY, now) == []                                                         # nothing observed: nothing alarming
    for _ in range(95):
        REGISTRY.inc("dueclock_http_requests_total", {"route": "/a", "status": "2xx"})
        REGISTRY.observe("dueclock_http_request_seconds", 0.04, {"route": "/a"})
    assert evaluate(REGISTRY, now) == []
    for _ in range(5):
        REGISTRY.inc("dueclock_http_requests_total", {"route": "/a", "status": "5xx"})
    assert [a["name"] for a in evaluate(REGISTRY, now)] == ["HighErrorRate"]                      # 5% server errors
    REGISTRY.reset()
    for _ in range(30):
        REGISTRY.inc("dueclock_http_requests_total", {"route": "/a", "status": "2xx"})
        REGISTRY.observe("dueclock_http_request_seconds", 2.0, {"route": "/a"})
    assert [a["name"] for a in evaluate(REGISTRY, now)] == ["SlowRequests"]
    REGISTRY.reset()
    REGISTRY.set("dueclock_scheduler_interval_seconds", 3600)
    REGISTRY.set("dueclock_scheduler_last_run_timestamp", now - 3600 * 2)
    assert evaluate(REGISTRY, now) == []                                                          # two intervals late: not yet
    REGISTRY.set("dueclock_scheduler_last_run_timestamp", now - 3600 * 4)
    a = evaluate(REGISTRY, now)
    assert [x["name"] for x in a] == ["SchedulerStalled"] and "240 minutes" in a[0]["detail"]
    REGISTRY.reset()
    for res in ("error", "error", "ok"):
        REGISTRY.inc("dueclock_reminder_runs_total", {"result": res})
    assert [x["name"] for x in evaluate(REGISTRY, now)] == ["ReminderRunsFailing"]


def test_a_failing_endpoint_in_the_app_trips_the_alert(tmp_path, monkeypatch):
    monkeypatch.setenv("DUECLOCK_METRICS_TOKEN", "t")
    e = Env(tmp_path)
    def boom(*a, **k):
        raise RuntimeError("fault drill")
    e.app.state.control.db.one = boom                                                             # the database goes away
    from fastapi.testclient import TestClient
    c = TestClient(e.app, raise_server_exceptions=False)
    codes = [c.get("/v1/ready").status_code for _ in range(25)]
    assert set(codes) == {503}                                                                   # readiness reports unavailable, as designed
    for _ in range(25):
        e.app.state.control.db.one = boom
        c.get("/v1/invoices", headers=e.h)                                                       # unhandled errors become 500s
    assert any(a["name"] == "HighErrorRate" for a in c.get("/v1/slo", headers={"Authorization": "Bearer t"}).json()["alerts"])


def test_scheduler_run_sets_freshness_gauges_and_counters(tmp_path):
    e = Env(tmp_path)
    from dueclock.core.scheduler import ReminderScheduler
    s = ReminderScheduler(e.app.state.control, e.app.state.engine, interval_s=600)
    s.run_once()
    assert REGISTRY.counter_sum("dueclock_reminder_runs_total", result="ok") == 1 and REGISTRY.gauge("dueclock_scheduler_interval_seconds") == 600
    assert time.time() - REGISTRY.gauge("dueclock_scheduler_last_run_timestamp") < 5 and evaluate(REGISTRY, time.time()) == []


def test_synthetic_checks_pass_against_the_app_and_report_each_failure(tmp_path):
    e = Env(tmp_path)
    def get(url):
        r = e.c.get(url.replace("http://t", ""))
        return r.status_code, r.text
    res = synthetic.run(get, "http://t")
    assert all(r["ok"] for r in res) and len(res) == len(synthetic.CHECKS), res
    bad = synthetic.run(lambda u: (500, "boom"), "http://t")
    assert not any(r["ok"] for r in bad) and "expected 200, got 500" in bad[0]["error"]
    def raising(u):
        raise ConnectionError("down")
    assert synthetic.run(raising, "http://t")[0]["error"] == "ConnectionError"
    assert "took" in synthetic.run(get, "http://t", slow_ms=-1)[0]["error"]


def test_alert_rules_file_matches_the_slo_table():
    assert open("deploy/alerts.yml").read() == M.alert_rules_yaml()
    assert f"> {M.SLO['p95_seconds']:g}" in M.alert_rules_yaml() and "SchedulerStalled" in M.alert_rules_yaml()


def test_alert_emails_once_per_window_clear_on_recovery_and_retry_on_failure(tmp_path):
    import time
    from dueclock.core import alerting
    from dueclock.core.channels import MockChannel
    from dueclock.core.messaging import SendResult
    from dueclock.core.store import ControlPlane
    cp, mail, now = ControlPlane(str(tmp_path)), MockChannel(), time.time()
    def fire():
        REGISTRY.reset()
        for _ in range(95):
            REGISTRY.inc("dueclock_http_requests_total", {"route": "/a", "status": "2xx"})
        for _ in range(5):
            REGISTRY.inc("dueclock_http_requests_total", {"route": "/a", "status": "5xx"})
    assert alerting.deliver(cp, REGISTRY, now, mail, "ops@example.com") == []                      # healthy: nothing sent
    fire()
    assert alerting.deliver(cp, REGISTRY, now, mail, "ops@example.com") == ["HighErrorRate"]
    assert mail.sent[0]["to"] == "ops@example.com" and "HighErrorRate" in mail.sent[0]["subject"] and "5 of 100" in mail.sent[0]["text"] and "Zenith" not in mail.sent[0]["text"]
    assert alerting.deliver(cp, REGISTRY, now + 3600, mail, "ops@example.com") == [] and len(mail.sent) == 1              # still firing: not repeated within 6 hours
    assert alerting.deliver(cp, REGISTRY, now + 7 * 3600, mail, "ops@example.com") == ["HighErrorRate"]                       # reminded after the window
    REGISTRY.reset()
    alerting.deliver(cp, REGISTRY, now + 7 * 3600 + 60, mail, "ops@example.com")                                              # recovery clears the memory
    fire()
    assert alerting.deliver(cp, REGISTRY, now + 7 * 3600 + 120, mail, "ops@example.com") == ["HighErrorRate"] and len(mail.sent) == 3
    class Down:
        def send_text(self, **k):
            return SendResult(False, error="smtp down")
    cp.clear_lease("alert:HighErrorRate")
    assert alerting.deliver(cp, REGISTRY, now, Down(), "ops@example.com") == []
    assert alerting.deliver(cp, REGISTRY, now, mail, "ops@example.com") == ["HighErrorRate"]                                  # a failed send is retried at the next run


def test_scheduler_run_sends_alerts_only_when_configured(tmp_path, monkeypatch):
    from dueclock.core.channels import MockChannel
    from dueclock.core.scheduler import ReminderScheduler
    e = Env(tmp_path)
    mail = MockChannel()
    e.app.state.engine.channel_senders = {"email": mail}
    REGISTRY.reset()
    for _ in range(50):
        REGISTRY.inc("dueclock_http_requests_total", {"route": "/a", "status": "5xx"})
    s = ReminderScheduler(e.app.state.control, e.app.state.engine)
    monkeypatch.delenv("DUECLOCK_ALERT_EMAIL", raising=False)
    s.run_once()
    assert mail.sent == []
    monkeypatch.setenv("DUECLOCK_ALERT_EMAIL", "ops@example.com")
    s.run_once()
    assert [m["subject"] for m in mail.sent if "HighErrorRate" in m["subject"]] == ["[DueClock page] HighErrorRate"]


def test_snapshots_from_several_processes_are_combined(tmp_path):
    folder = str(tmp_path / "metrics")
    a, b, own = Registry(), Registry(), Registry()
    for r, n in ((a, 3), (b, 4), (own, 5)):
        r.inc("dueclock_http_requests_total", {"route": "/x", "status": "2xx"}, n)
        r.observe("dueclock_http_request_seconds", 0.04, {"route": "/x"})
    a.set("dueclock_scheduler_last_run_timestamp", 100.0)
    b.set("dueclock_scheduler_last_run_timestamp", 250.0)
    a.set("dueclock_backup_drill_ok", 1.0)
    b.set("dueclock_backup_drill_ok", 0.0)
    M.publish(a, folder, "web", 1, now=1000.0)
    M.publish(b, folder, "worker", 2, now=1000.0)
    M.publish(own, folder, "web", 3, now=1000.0)                                  # the reading process's own file is ignored: it uses the live registry
    own.inc("dueclock_http_requests_total", {"route": "/x", "status": "2xx"}, 1)
    out = M.aggregate(own, folder, "web", 3, now=1100.0)
    assert out.counter_sum("dueclock_http_requests_total") == 3 + 4 + 6
    assert out.gauge("dueclock_scheduler_last_run_timestamp") == 250.0 and out.gauge("dueclock_backup_drill_ok") == 0.0     # newest run; any failing drill shows
    assert "dueclock_http_request_seconds_count{route=\"/x\"} 3" in out.render()
    old = M.aggregate(own, folder, "web", 3, now=1000.0 + M.LIVE_S + 1)           # silent processes: counters stay, gauges drop out
    assert old.counter_sum("dueclock_http_requests_total") == 13 and old.gauge("dueclock_backup_drill_ok") is None
    gone = M.aggregate(own, folder, "web", 3, now=1000.0 + M.KEEP_S + 1)
    assert gone.counter_sum("dueclock_http_requests_total") == 6
    (tmp_path / "metrics" / "junk.json").write_text("{not json")
    assert M.aggregate(own, folder, "web", 3, now=1100.0).counter_sum("dueclock_http_requests_total") == 13        # a damaged file is skipped
    assert M.aggregate(own, str(tmp_path / "nowhere"), "web", 3).counter_sum("dueclock_http_requests_total") == 6


def test_metrics_endpoint_combines_processes_only_when_switched_on(tmp_path, monkeypatch):
    e = Env(tmp_path)
    monkeypatch.setenv("DUECLOCK_METRICS_TOKEN", "t")
    other = Registry()
    other.set("dueclock_scheduler_last_run_timestamp", 1234.0)
    M.publish(other, str(tmp_path / "metrics"), "worker", 99)
    hdr = {"Authorization": "Bearer t"}
    monkeypatch.delenv("DUECLOCK_METRICS_MULTIPROC", raising=False)
    assert "dueclock_scheduler_last_run_timestamp 1234" not in e.c.get("/v1/metrics", headers=hdr).text
    monkeypatch.setenv("DUECLOCK_METRICS_MULTIPROC", "1")
    assert "dueclock_scheduler_last_run_timestamp 1234" in e.c.get("/v1/metrics", headers=hdr).text


def test_queue_gauges_fire_and_clear_the_backlog_alerts():
    now = time.time()
    REGISTRY.set("dueclock_webhook_pending", 50)
    REGISTRY.set("dueclock_reminders_failed_24h", 25)
    assert evaluate(REGISTRY, now) == []                                                           # at the limit is fine
    REGISTRY.set("dueclock_webhook_pending", 51)
    assert [a["name"] for a in evaluate(REGISTRY, now)] == ["WebhookBacklog"]
    REGISTRY.set("dueclock_reminders_failed_24h", 26)
    assert [a["name"] for a in evaluate(REGISTRY, now)] == ["WebhookBacklog", "ReminderSendsFailing"]
    REGISTRY.set("dueclock_webhook_pending", 0)
    REGISTRY.set("dueclock_reminders_failed_24h", 0)
    assert evaluate(REGISTRY, now) == []
    assert "alert: WebhookBacklog" in M.alert_rules_yaml() and "alert: ReminderSendsFailing" in M.alert_rules_yaml()


def test_a_scheduler_pass_publishes_the_queue_gauges_from_the_database(tmp_path):
    from datetime import datetime, timedelta, timezone
    from dueclock.core.scheduler import ReminderScheduler
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    e.store.add_webhook_endpoint("https://hooks.example.com/dc", ["*"])
    e.store.emit("webhook.test", {})
    old = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(timespec="seconds")
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(timespec="seconds")
    e.store.db.execute("UPDATE webhook_outbox SET created_at = ?, next_attempt_at = ? WHERE tenant_id = ?", (old, future, e.store.tid))   # queued 3 h ago, not due: stays pending
    e.store.db.execute("INSERT INTO reminder_events (id, tenant_id, invoice_id, step, channel, status, sent_at, detail) VALUES ('x', ?, 'i1', 'S1', 'whatsapp', 'failed', ?, 'boom')",
                       (e.store.tid, datetime.now(timezone.utc).isoformat(timespec="seconds")))
    REGISTRY.reset()
    ReminderScheduler(e.app.state.control, e.app.state.engine, first_delay_s=0).run_once()
    assert REGISTRY.gauge("dueclock_webhook_pending") == 1 and REGISTRY.gauge("dueclock_reminders_failed_24h") >= 1
    REGISTRY.reset()


def test_publishing_removes_snapshot_files_of_long_dead_processes(tmp_path):
    import os
    folder = tmp_path / "metrics"
    r = Registry()
    r.inc("dueclock_http_requests_total", {"route": "/x", "status": "2xx"})
    M.publish(r, str(folder), "web", 1)
    M.publish(r, str(folder), "web", 2)
    old = time.time() - (M.KEEP_S + 7200)
    os.utime(folder / "web-1.json", (old, old))                                   # process 1 has been silent for more than a day and an hour
    M.publish(r, str(folder), "web", 3)
    assert sorted(os.listdir(folder)) == ["web-2.json", "web-3.json"]
