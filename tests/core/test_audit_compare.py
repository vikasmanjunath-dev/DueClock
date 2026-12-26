"""A secret or token containing non-ASCII text is refused like any other wrong one; it used to raise inside the constant-time comparison (a 500)."""
import json

from dueclock.core import certificate, webhooks
from tests.core.test_reminders import Env

FORM = {"content-type": "application/x-www-form-urlencoded"}
BAD = "Ã©-nope".encode("latin-1")             # header bytes outside ASCII
QBAD = "%C3%A9"


def test_non_ascii_headers_are_refused_not_crashed(tmp_path, monkeypatch):
    monkeypatch.setenv("DUECLOCK_METRICS_TOKEN", "m-secret")
    monkeypatch.setenv("DUECLOCK_CRON_SECRET", "c-secret")
    monkeypatch.setenv("DUECLOCK_SMS_WEBHOOK_SECRET", "s-secret")
    e = Env(tmp_path)
    auth = {"Authorization": b"Bearer " + BAD}
    assert e.c.get("/v1/metrics", headers=auth).status_code == 401
    assert e.c.get("/v1/cron/reminders", headers=auth).status_code == 401
    assert e.c.post("/v1/webhooks/sms", content=b"{}", headers={"X-Signature": BAD}).status_code == 403
    assert e.c.post("/v1/webhooks/whatsapp", content=b"{}", headers={"X-Hub-Signature-256": BAD}).status_code == 403
    assert e.c.get(f"/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token={QBAD}").status_code == 403


def test_non_ascii_form_token_is_refused_on_owner_screens(tmp_path):
    e = Env(tmp_path)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    assert e.c.post("/app/logout", content="csrf=" + QBAD, headers=FORM).status_code == 403
    assert e.c.get("/app").status_code == 200


def test_receivers_and_certificate_check_say_no_to_non_ascii_signatures():
    assert webhooks.verify_signature("s", b"{}", "t=100,v1=é", now=100) is False
    cert = {"content_hash": "x", "signature": "é"}
    assert certificate.verify(cert, b"k")["signature"] == "INVALID"
