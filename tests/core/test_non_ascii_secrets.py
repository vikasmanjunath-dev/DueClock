"""A non-ASCII character in a token, signature or header is a refusal. `hmac.compare_digest` raises TypeError on such text, which answered 500 (B-049)."""
from tests.core.test_owner_ui import Env
from tests.core.test_users_roles import FORM

BAD = "é".encode("latin-1")                                                                 # how a raw header byte arrives


def test_headers_query_values_and_csrf_fields_with_non_ascii_are_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("DUECLOCK_CRON_SECRET", "c" * 40)
    monkeypatch.setenv("CRON_SECRET", "c" * 40)
    monkeypatch.setenv("DUECLOCK_METRICS_TOKEN", "m" * 40)
    monkeypatch.setenv("DUECLOCK_WHATSAPP_APP_SECRET", "w" * 40)
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "w" * 40)
    monkeypatch.setenv("DUECLOCK_WHATSAPP_VERIFY_TOKEN", "v" * 40)
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "v" * 40)
    e = Env(tmp_path)
    e.login()
    got = []
    for path in ("/v1/metrics", "/v1/slo", "/v1/cron/reminders"):
        got.append(e.c.get(path, headers={"Authorization": b"Bearer " + BAD}).status_code)
    got.append(e.c.post("/v1/webhooks/whatsapp", content=b"{}", headers={"X-Hub-Signature-256": BAD}).status_code)
    got.append(e.c.post("/v1/webhooks/sms", content=b"{}", headers={"X-DueClock-Signature": BAD, "Authorization": b"Bearer " + BAD}).status_code)
    got.append(e.c.get("/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=%C3%A9&hub.challenge=1").status_code)
    got.append(e.c.get("/v1/invoices", headers={"X-API-Key": BAD}).status_code)
    got.append(e.c.post("/app/settings", content="csrf=%C3%A9", headers=FORM).status_code)
    got.append(e.c.post("/app/payments/import", content="csrf=%C3%A9", headers=FORM).status_code)
    assert [s for s in got if s >= 500] == [], got
