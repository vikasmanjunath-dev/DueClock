"""Request id, rate-limit headers and build id (T-119, T-121, T-113)."""
import logging

from fastapi.testclient import TestClient

from dueclock.core import reqid
from tests.core.test_reminders import Env, rec


def test_every_response_has_a_request_id_and_a_valid_inbound_one_is_kept(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    a, b = e.c.get("/v1/health"), e.c.get("/v1/health")
    assert len(a.headers["x-request-id"]) == 16 and a.headers["x-request-id"] != b.headers["x-request-id"]
    assert e.c.get("/v1/health", headers={"X-Request-ID": "client-id-12345"}).headers["x-request-id"] == "client-id-12345"
    for bad in ("short", "has space in it 123", "x" * 200, "a;b;c;d;e;f;g;h", "<script>alert(1)</script>"):
        got = e.c.get("/v1/health", headers={"X-Request-ID": bad}).headers["x-request-id"]
        assert got != bad and len(got) == 16
    for path in ("/v1/invoices", "/nope", "/app/login", "/p/bad-token"):                                    # errors and pages too
        assert e.c.get(path, headers=e.h).headers.get("x-request-id")


def test_log_records_carry_the_request_id(tmp_path, monkeypatch):
    from dueclock.core import store as S
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    c = TestClient(e.app, raise_server_exceptions=False)
    seen = []

    class H(logging.Handler):
        def emit(self, record):
            seen.append((record.name, record.getMessage(), getattr(record, "request_id", "MISSING")))

    h = H(logging.DEBUG)
    logging.getLogger().addHandler(h)
    monkeypatch.setattr(S.Database, "query", lambda self, sql, params=(): (_ for _ in ()).throw(KeyError("x")))
    try:
        c.get("/v1/invoices", headers={**e.h, "X-Request-ID": "trace-me-0001"})
    finally:
        logging.getLogger().removeHandler(h)
    errs = [r for n, m, r in seen if n == "dueclock.api" and "unhandled error" in m]
    assert errs == ["trace-me-0001"], seen
    assert all(r != "MISSING" for _, _, r in seen)
    assert reqid.current() == "-"                                                                         # nothing leaks out of the request


def test_a_server_error_quotes_the_request_id_as_its_reference(tmp_path, monkeypatch):
    from dueclock.core import store as S
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    c = TestClient(e.app, raise_server_exceptions=False)
    monkeypatch.setattr(S.Database, "query", lambda self, sql, params=(): (_ for _ in ()).throw(KeyError("x")))
    r = c.get("/v1/invoices", headers={**e.h, "X-Request-ID": "support-ref-0042"})
    assert r.status_code == 500 and r.json()["reference"] == "support-ref-0042"


def test_rate_limit_headers_count_down_and_the_429_carries_them(tmp_path):
    from dueclock.core.api import create_core_app
    app2 = create_core_app(str(tmp_path / "rl"), api_rate_per_min=5)
    tid, key = app2.state.control.create_tenant("Limited")
    c = TestClient(app2)
    h = {"X-API-Key": key}
    seen = [c.get("/v1/invoices", headers=h) for _ in range(5)]
    assert [r.headers["x-ratelimit-remaining"] for r in seen] == ["4", "3", "2", "1", "0"] and all(r.headers["x-ratelimit-limit"] == "5" for r in seen)
    assert 0 < int(seen[0].headers["x-ratelimit-reset"]) <= 12
    blocked = c.get("/v1/invoices", headers=h)
    assert blocked.status_code == 429 and blocked.headers["x-ratelimit-remaining"] == "0" and int(blocked.headers["retry-after"]) >= 1
    assert "x-ratelimit-limit" not in c.get("/v1/health").headers


def test_ready_reports_the_build(tmp_path, monkeypatch):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    monkeypatch.delenv("SOURCE_VERSION", raising=False)
    monkeypatch.delenv("VERCEL_GIT_COMMIT_SHA", raising=False)
    monkeypatch.delenv("DUECLOCK_BUILD_ID", raising=False)
    body = e.c.get("/v1/ready").json()
    assert set(body) == {"status", "build", "scheduler_last_run_age_s"}        # the age is covered by test_ops_signals.py
    assert (body["status"], body["build"]) == ("ready", "dev")
    monkeypatch.setenv("DUECLOCK_BUILD_ID", "abc1234")
    assert e.c.get("/v1/ready").json()["build"] == "abc1234"


def test_verify_deployment_prints_the_build(tmp_path, monkeypatch):
    import importlib.util
    import pathlib
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    monkeypatch.setenv("DUECLOCK_BUILD_ID", "9f8e7d6")
    spec = importlib.util.spec_from_file_location("vd", pathlib.Path(__file__).resolve().parents[2] / "scripts" / "verify_deployment.py")
    vd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vd)
    res = vd.run(TestClient(e.app, base_url="http://127.0.0.1"), "http://127.0.0.1")
    assert any(n == "/v1/ready" and "build 9f8e7d6" in d for _, n, d in res), res
