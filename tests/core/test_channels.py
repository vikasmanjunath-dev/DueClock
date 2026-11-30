import smtplib

import httpx
import pytest

from dueclock.core import channels as ch
from dueclock.core.messaging import MockSender, SendResult
from tests.core.test_reminders import Env, rec

PERM_FAIL = SendResult(False, error="code 131026: undeliverable")


def contact(e, buyer_id, **body):
    r = e.c.put(f"/v1/buyers/{buyer_id}/contact", json=body, headers=e.h)
    assert r.status_code == 200, r.text
    return r


def setup(tmp_path, wa=None, sms=None, email=None, records=None):
    cs = {k: v for k, v in (("sms", sms), ("email", email)) if v is not None}
    e = Env(tmp_path, sender=wa, records=records, channel_senders=cs)
    return e, next(iter(e.invoices().values()))["buyer_id"]


def events(e):
    return e.store.db.query("SELECT step, channel, status, error FROM reminder_events WHERE tenant_id = ?", (e.store.tid,))


def test_whatsapp_stays_the_default(tmp_path):
    sms = ch.MockChannel("sms")
    e, b = setup(tmp_path, sms=sms)
    contact(e, b, consent_channels=["sms"])
    r = e.run()
    assert r["sent"] == 1 and len(e.sender.sent) == 1 and sms.sent == [] and events(e)[0]["channel"] == "whatsapp"


def test_preferred_channel_wins_and_text_carries_the_link(tmp_path):
    sms = ch.MockChannel("sms")
    e, b = setup(tmp_path, sms=sms)
    contact(e, b, preferred_channel="sms", consent_channels=["sms"])
    r = e.run()
    assert r["sent"] == 1 and e.sender.sent == [] and len(sms.sent) == 1
    m = sms.sent[0]
    assert m["to"] == "919845012345" and "http://buyer.test/p/" in m["text"] and "INV/1" in m["text"] and m["template_key"] == "S1" and events(e)[0]["channel"] == "sms"


def test_fallback_to_the_next_channel_when_whatsapp_fails_for_good(tmp_path):
    sms = ch.MockChannel("sms")
    e, b = setup(tmp_path, wa=MockSender(script=[PERM_FAIL]), sms=sms)
    contact(e, b, consent_channels=["sms"])
    r = e.run()
    assert r["sent"] == 1 and r["fallbacks"] == 1 and r["failed"] == 0
    assert len(e.sender.sent) == 1 and len(sms.sent) == 1                                  # one try each, one message delivered
    ev = events(e)
    assert len(ev) == 1 and ev[0]["channel"] == "sms" and ev[0]["status"] == "sent"
    assert e.run()["sent"] == 0 and len(sms.sent) == 1                                      # step already claimed: no second message


def test_no_fallback_without_consent_or_address(tmp_path):
    sms = ch.MockChannel("sms")
    e, b = setup(tmp_path, wa=MockSender(script=[PERM_FAIL]), sms=sms)              # sms sender exists but the buyer never agreed to SMS
    r = e.run()
    assert r["failed"] == 1 and r["fallbacks"] == 0 and sms.sent == [] and events(e)[0]["status"] == "failed"


def test_email_only_buyer_and_invalid_email(tmp_path):
    mail = ch.MockChannel("email")
    e, b = setup(tmp_path, email=mail, records=[rec(1, mobile=None)])
    contact(e, b, email="accounts@zenith.example", consent_channels=["email"])
    r = e.run()
    assert r["sent"] == 1 and mail.sent[0]["to"] == "accounts@zenith.example" and "Payment reminder: invoice INV/1 from Precision Metal Works" == mail.sent[0]["subject"]
    assert e.c.put(f"/v1/buyers/{b}/contact", json={"email": "not-an-email"}, headers=e.h).status_code == 422


def test_retryable_failure_retries_on_the_same_channel_without_falling_back(tmp_path):
    sms = ch.MockChannel("sms")
    e, b = setup(tmp_path, wa=MockSender(script=[SendResult(False, error="HTTP 500", retryable=True)]), sms=sms)
    contact(e, b, consent_channels=["sms"])
    r = e.run()
    assert r["retried"] == 1 and r["fallbacks"] == 0 and sms.sent == [] and events(e)[0]["status"] == "retry"


def test_contact_api_validation_and_scope(tmp_path):
    e, b = setup(tmp_path)
    for body in ({"consent_channels": ["telegram"]}, {"preferred_channel": "pigeon"}, {"consent_channels": ["email"]}):
        assert e.c.put(f"/v1/buyers/{b}/contact", json=body, headers=e.h).status_code == 422
    assert e.c.put("/v1/buyers/nope/contact", json={}, headers=e.h).status_code == 404 and e.c.put(f"/v1/buyers/{b}/contact", json={}).status_code == 401


def test_ingest_stores_buyer_email(tmp_path):
    r = rec(1)
    r["buyer_email"] = "accounts@zenith.example"
    e, b = setup(tmp_path, records=[r])
    assert next(iter(e.invoices().values()))["buyer_id"] and e.store.db.one("SELECT email FROM buyers WHERE id = ?", (b,))["email"] == "accounts@zenith.example"


def test_sms_sender_classifies_gateway_answers():
    def mk(status, body=None):
        return ch.SmsSender("https://sms.test/send", "Bearer x", "DUECLK", {"S1": "tpl-1"}, client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(status, json=body or {}))))
    ok = mk(200, {"id": "m1"}).send_text(to="+91 98450 12345", text="hi", template_key="S1")
    assert ok.ok and ok.provider_id == "m1"
    assert mk(429).send_text(to="9845012345", text="x", template_key="S1").retryable and mk(503).send_text(to="9845012345", text="x", template_key="S1").retryable
    assert mk(401).send_text(to="9845012345", text="x", template_key="S1").fatal
    r = mk(400).send_text(to="9845012345", text="x", template_key="S1")
    assert not r.ok and not r.retryable and not r.fatal
    assert "no DLT template" in mk(200).send_text(to="9845012345", text="x", template_key="S9").error and mk(200).send_text(to="123", text="x", template_key="S1").error == "invalid mobile"
    boom = ch.SmsSender("https://sms.test", "x", "S", {"S1": "t"}, client=httpx.Client(transport=httpx.MockTransport(lambda req: (_ for _ in ()).throw(httpx.ConnectError("down")))))
    assert boom.send_text(to="9845012345", text="x", template_key="S1").retryable


def test_email_sender_classifies_smtp_errors(monkeypatch):
    class FakeSMTP:
        mode = "ok"
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, **k): pass
        def login(self, u, p):
            if FakeSMTP.mode == "auth": raise smtplib.SMTPAuthenticationError(535, b"bad")
        def send_message(self, m):
            if FakeSMTP.mode == "refused": raise smtplib.SMTPRecipientsRefused({"a@b.co": (550, b"no")})
            if FakeSMTP.mode == "down": raise smtplib.SMTPServerDisconnected("gone")
            if FakeSMTP.mode == "temp": raise smtplib.SMTPResponseException(451, b"try later")
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    s = ch.EmailSender("smtp.test", 587, "u", "p", "dueclock@x.example")
    out = {}
    for mode in ("ok", "auth", "refused", "down", "temp"):
        FakeSMTP.mode = mode
        out[mode] = s.send_text(to="a@b.co", text="hello", subject="s")
    assert out["ok"].ok and out["auth"].fatal and not out["refused"].ok and not out["refused"].retryable and out["down"].retryable and out["temp"].retryable
    assert s.send_text(to="bad", text="x").error == "invalid email address"


def test_env_config_and_text_rendering():
    assert ch.channel_senders_from_env({}) == {}
    got = ch.channel_senders_from_env({"DUECLOCK_SMTP_HOST": "h", "DUECLOCK_SMTP_FROM": "a@b.co", "DUECLOCK_SMS_URL": "u", "DUECLOCK_SMS_AUTH": "a", "DUECLOCK_SMS_SENDER": "s", "DUECLOCK_SMS_TEMPLATE_IDS": '{"S1": "t1"}'})
    assert set(got) == {"email", "sms"} and got["sms"].template_ids == {"S1": "t1"}
    vars_ = ["Zenith", "Acme", "INV/1", "1,00,000.00", "16 Jan 2027"]
    assert "the link below" in ch.render_text("S1", "en", vars_, "https://x/p/t") and ch.render_text("S1", "hi", vars_, "https://x/p/t").endswith("https://x/p/t")
    assert "{{" not in ch.render_text("S1", "kn", vars_, None)


def _wa_failed(e, mid):
    from tests.core.test_reminders import sig, status_payload
    b = status_payload(mid, "failed", [{"code": 131026, "title": "Message undeliverable"}])
    assert e.c.post("/v1/webhooks/whatsapp", content=b, headers=sig(b)).status_code == 200


def test_undeliverable_receipt_triggers_a_fallback_on_the_next_run(tmp_path):
    sms = ch.MockChannel("sms")
    e, b = setup(tmp_path, sms=sms)
    contact(e, b, consent_channels=["sms"])
    assert e.run()["sent"] == 1 and sms.sent == []
    mid = e.store.db.query("SELECT provider_message_id AS m FROM reminder_events WHERE tenant_id = ?", (e.store.tid,))[0]["m"]
    _wa_failed(e, mid)
    assert events(e)[0]["status"] == "failed"
    r = e.run()
    assert r["fallbacks"] == 1 and len(sms.sent) == 1 and "http://buyer.test/p/" in sms.sent[0]["text"]
    ev = events(e)
    assert len(ev) == 1 and ev[0]["channel"] == "sms" and ev[0]["status"] == "sent"
    assert e.run()["fallbacks"] == 0 and len(sms.sent) == 1                                 # only once


def test_no_second_channel_closes_the_marker_without_resending(tmp_path):
    e, b = setup(tmp_path)
    e.run()
    mid = e.store.db.query("SELECT provider_message_id AS m FROM reminder_events WHERE tenant_id = ?", (e.store.tid,))[0]["m"]
    _wa_failed(e, mid)
    assert e.run()["fallbacks"] == 0 and len(e.sender.sent) == 1 and not e.store.pending_fallbacks() and events(e)[0]["status"] == "failed"


def test_sms_delivery_receipts_are_signed_and_update_status(tmp_path):
    import hashlib, hmac, json
    sms = ch.MockChannel("sms")
    e, b = setup(tmp_path, sms=sms, wa=None)
    contact(e, b, preferred_channel="sms", consent_channels=["sms"])
    e.run()
    mid = e.store.db.query("SELECT provider_message_id AS m FROM reminder_events WHERE tenant_id = ?", (e.store.tid,))[0]["m"]
    body = json.dumps({"id": mid, "status": "delivered"}).encode()
    sign = lambda raw, secret="s3cret": {"X-Signature": hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()}
    assert e.c.post("/v1/webhooks/sms", content=body, headers=sign(body)).status_code == 403             # no secret configured yet
    import os
    os.environ["DUECLOCK_SMS_WEBHOOK_SECRET"] = "s3cret"
    try:
        assert e.c.post("/v1/webhooks/sms", content=body, headers=sign(body, "wrong")).status_code == 403
        assert e.c.post("/v1/webhooks/sms", content=body, headers=sign(body)).json() == {"updated": 1} and events(e)[0]["status"] == "delivered"
        bad = json.dumps({"id": mid, "status": "failed", "error": "DND"}).encode()
        assert e.c.post("/v1/webhooks/sms", content=bad, headers=sign(bad)).json() == {"updated": 1} and events(e)[0]["status"] == "failed"
        assert e.c.post("/v1/webhooks/sms", content=b"junk", headers=sign(b"junk")).status_code == 400
        assert e.c.post("/v1/webhooks/sms", content=json.dumps({"id": "unknown", "status": "delivered"}).encode(), headers=sign(json.dumps({"id": "unknown", "status": "delivered"}).encode())).json() == {"updated": 0}
    finally:
        del os.environ["DUECLOCK_SMS_WEBHOOK_SECRET"]
