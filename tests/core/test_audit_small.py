"""Small branches in the explanation, data doctor, rule-change comparison, Tally and PDF readers, reconciliation and delivery webhooks."""
import hashlib
import hmac
import sys
import types

import pytest

from dueclock.core import coverage_doctor, explain, extract, reconcile, tally_parse
from tests.core.test_reminders import Env


def _signed(body: bytes) -> dict:
    return {"X-Hub-Signature-256": "sha256=" + hmac.new(b"appsecret", body, hashlib.sha256).hexdigest(), "content-type": "application/json"}


def test_whatsapp_webhook_rejects_bad_signature_bad_json_and_unknown_messages(tmp_path):
    e = Env(tmp_path)
    assert e.c.post("/v1/webhooks/whatsapp", content=b"{}", headers={"content-type": "application/json"}).status_code == 403
    assert e.c.post("/v1/webhooks/whatsapp", content=b"{not json", headers=_signed(b"{not json")).status_code == 400
    body = b'{"entry":[{"changes":[{"value":{"statuses":[{"id":"wamid.unknown","status":"read"}]}}]}]}'
    r = e.c.post("/v1/webhooks/whatsapp", content=body, headers=_signed(body))
    assert r.status_code == 200 and r.json()["updated"] == 0
    assert e.c.get("/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=1").status_code == 403
    assert e.c.post("/v1/invoices/nope/resume", headers=e.h).status_code == 404


def test_an_agreement_without_days_is_explained_and_flagged():
    from datetime import date
    from dueclock.core.clock import InvoiceFacts, SupplierFacts, evaluate
    from dueclock.core.rates import RateTable
    r = evaluate(InvoiceFacts(invoice_date=date(2026, 1, 1), outstanding=1000.0, has_written_agreement=True, agreed_credit_days=0),
                 SupplierFacts("MICRO", "MANUFACTURING", date(2024, 1, 10)), date(2026, 6, 1), RateTable.default())
    c = r.to_dict()
    assert "AGREEMENT_DAYS_INVALID" in c["review_flags"], c["review_flags"]
    assert any("without a number of days" in step["text"] for step in explain.explain(c)["steps"])
    assert any(f["code"] == "DAYS" for f in coverage_doctor.diagnose(c, {"category": "MICRO", "activity": "MANUFACTURING"}))


def test_tally_bills_with_missing_fields_are_reported_not_guessed():
    xml = ("<ENVELOPE><BILLFIXED><BILLDATE>20260101</BILLDATE></BILLFIXED>"
           "<BILLFIXED><BILLDATE>20260101</BILLDATE><BILLREF>A1</BILLREF><BILLPARTY>Zed</BILLPARTY></BILLFIXED></ENVELOPE>")
    res = tally_parse.parse_tally_response(xml)
    assert not res.records and any("missing date, reference or party" in x for x in res.errors) and any("no closing balance" in x for x in res.errors), res.errors
    assert tally_parse.parse_amount("Rs.") is None and tally_parse.parse_amount("abc") is None


def test_pdf_reading_explains_what_is_missing_or_damaged(monkeypatch):
    monkeypatch.setitem(sys.modules, "pypdf", None)
    with pytest.raises(ValueError, match="needs the optional 'pypdf'"):
        extract.to_text(b"%PDF-1.4", "a.pdf")

    def broken(_):
        raise RuntimeError("corrupt")

    monkeypatch.setitem(sys.modules, "pypdf", types.SimpleNamespace(PdfReader=broken))
    with pytest.raises(ValueError, match="damaged or password-protected"):
        extract.to_text(b"%PDF-1.4", "a.pdf")


def test_matching_a_missing_or_ignored_credit_does_nothing(tmp_path):
    e = Env(tmp_path)
    assert reconcile.suggest_for_credit(e.store, "nope") == []
    reconcile._refresh_credit(e.store, "nope")
    r = e.c.post("/v1/credits/import", json={"format": "rows", "rows": [{"date": "2027-01-05", "narration": "UPI/x", "credit": "500"}]}, headers=e.h)
    assert r.status_code == 200, r.text
    cid = e.c.get("/v1/credits", headers=e.h).json()["credits"][0]["id"]
    reconcile.ignore_credit(e.store, cid, "t")
    with pytest.raises(reconcile.ReconError, match="ignored"):
        reconcile.assign_manually(e.store, cid, [], "t")
    assert reconcile.suggest_for_credit(e.store, cid) == []


def test_worker_loop_stops_on_a_signal(tmp_path, monkeypatch):
    import signal
    from dueclock.core import worker
    handlers, ran = {}, []

    class Fake:
        def _loop(self):
            handlers[signal.SIGTERM](signal.SIGTERM, None)
            ran.append("loop")

        def stop(self):
            ran.append("stop")

    monkeypatch.setattr(signal, "signal", lambda s, h: handlers.__setitem__(s, h))
    monkeypatch.setattr(worker, "build", lambda env: (Fake(), str(tmp_path)))
    monkeypatch.setattr("dueclock.core.redact.install", lambda: None)
    assert worker.main([], {"DUECLOCK_DATA_DIR": str(tmp_path)}) == 0 and ran == ["stop", "loop"] and signal.SIGINT in handlers
