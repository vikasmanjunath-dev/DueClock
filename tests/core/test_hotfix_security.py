"""Security fixes carried back to main; one test per fault (IDs are BUGS.md entries)."""
import logging

import pytest
from fastapi.testclient import TestClient

from dueclock.core.api import create_core_app

SECRET = b"k" * 32


def make(tmp_path, **env):
    app = create_core_app(data_dir=str(tmp_path), token_secret=SECRET, public_base_url="https://x.test", wa_app_secret="s", wa_verify_token="v")
    cp = app.state.control
    tid, key = cp.create_tenant("T")
    return app, cp, tid, key, TestClient(app, base_url="https://x.test", raise_server_exceptions=False)


def test_b010_oversized_and_undeclared_bodies_are_refused(tmp_path):
    *_, c = make(tmp_path)
    assert c.post("/app/login", content=b"k" * (12 * 1024 * 1024 + 1)).status_code == 413
    assert c.post("/v1/connector/sync", content=b"x" * (25 * 1024 * 1024 + 1)).status_code == 413
    assert c.post("/p/x/promise", content=iter([b"date=1"])).status_code == 411


def test_b012_every_response_has_baseline_headers(tmp_path):
    *_, c = make(tmp_path)
    for r in (c.get("/v1/health"), c.post("/app/login", content=b"k" * (12 * 1024 * 1024 + 1))):
        assert r.headers["x-content-type-options"] == "nosniff" and r.headers["referrer-policy"] == "no-referrer"
        assert "strict-transport-security" in r.headers


def test_b013_access_log_hides_link_tokens_and_keeps_its_shape():
    from dueclock.core.redact import RedactFilter
    args = ("1.2.3.4:5", "GET", "/p/v1.abcdefghijklmnop.sig", "1.1", 200)
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', args, None)
    RedactFilter().filter(rec)
    assert len(rec.args) == 5 and "abcdefgh" not in rec.getMessage()


def test_b014_public_posts_are_limited_per_address(tmp_path):
    *_, c = make(tmp_path)
    codes = [c.post("/exposure-scan/r/x/delete", follow_redirects=False).status_code for _ in range(61)]
    assert codes[-2:] == [303, 429]


def test_b091_a_forged_forwarded_for_does_not_reset_the_login_limit(tmp_path, monkeypatch):
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
    monkeypatch.setenv("DUECLOCK_TRUST_PROXY", "1")
    app, *_ = make(tmp_path)
    c = TestClient(ProxyHeadersMiddleware(app, trusted_hosts="*"))
    codes = [c.post("/app/login", data={"key": "bad"}, headers={"X-Forwarded-For": f"10.0.0.{i}, 9.9.9.9"}).status_code for i in range(11)]
    assert codes[-1] == 429


def test_b062_non_ascii_credentials_are_refused_not_a_500(tmp_path, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "abc")
    _, _, _, key, c = make(tmp_path)
    bad = "\u00e9".encode("latin1")
    assert c.get("/v1/cron/reminders", headers={"authorization": b"Bearer " + bad}).status_code == 401
    assert c.get("/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=%C3%A9").status_code == 403
    assert c.post("/v1/webhooks/whatsapp", content=b"{}", headers={"X-Hub-Signature-256": bad}).status_code == 403
    c.post("/app/login", data={"key": key})
    assert c.post("/app/logout", data={"csrf": "\u00e9"}).status_code == 403


def test_b060_rotating_the_key_ends_browser_sessions(tmp_path):
    _, cp, tid, key, c = make(tmp_path)
    c.post("/app/login", data={"key": key})
    assert c.get("/app", follow_redirects=False).status_code == 200
    cp.rotate_key(tid)
    assert c.get("/app", follow_redirects=False).status_code == 303


def test_b039_rotating_an_unknown_tenant_fails(tmp_path):
    _, cp, *_ = make(tmp_path)
    with pytest.raises(ValueError):
        cp.rotate_key("nope")


def _buyers(cp, tid):
    store = cp.store_for(cp.context_by_id(tid))
    ids = [store.upsert_buyer("A", None, "9845012345"), store.upsert_buyer("B", None, "+91 98450 12345")]
    for i in ids:
        store.set_opt_in(i, "test")
    return store, ids


def test_b117_a_stop_covers_every_record_with_the_number(tmp_path):
    _, cp, tid, _, _ = make(tmp_path)
    store, ids = _buyers(cp, tid)
    from dueclock.core.buyer_assistant import opt_out_number
    from dueclock.core.messaging import normalize_mobile
    opt_out_number(store, normalize_mobile("9845012345"), "2026-12-01T10:00:00+00:00", also=ids[0], actor="seller")      # what every screen and route calls
    assert all(store.get_buyer(i)["opted_out_at"] for i in ids)


def test_b088_a_stop_reply_withdraws_consent(tmp_path):
    import hashlib
    import hmac

    from dueclock.core.ingest import ingest_sync
    _, cp, tid, _, c = make(tmp_path)
    store, ids = _buyers(cp, tid)
    body = b'{"entry":[{"changes":[{"value":{"messages":[{"from":"919845012345","type":"text","text":{"body":"STOP"}}]}}]}]}'
    sig = "sha256=" + hmac.new(b"s", body, hashlib.sha256).hexdigest()
    assert c.post("/v1/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sig}).status_code == 200
    assert not any(store.get_buyer(i)["opted_out_at"] for i in ids)          # a number this business never messaged cannot be used to stop it
    ingest_sync(store, {"records": [dict(guid="g1", invoice_number="INV/1", invoice_date="2026-09-10", buyer_name="A", amount=1000, pending_amount=1000)]})
    store.claim_step(store.list_invoices(True)[0]["id"], "S1", "whatsapp", "t", "en", "2026-12-01T10:00:00+00:00")
    assert c.post("/v1/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sig}).status_code == 200
    assert all(store.get_buyer(i)["opted_out_at"] for i in ids)


def test_b045_workflows_are_least_privilege_and_pinned():
    import pathlib
    for f in pathlib.Path(__file__).parents[2].glob(".github/workflows/*.yml"):
        text = f.read_text()
        assert "contents: read" in text and "@master" not in text
