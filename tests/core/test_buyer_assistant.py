import csv
import hashlib
import hmac
import json
from datetime import date

import pytest

from dueclock.core import buyer_assistant as BA
from tests.core.test_reminders import Env, rec

TODAY = date(2027, 1, 11)                                   # a Monday


def sample():
    with open("tests/core/buyer_intents_sample.csv", encoding="utf-8") as f:
        return [(r["text"], r["intent"]) for r in csv.DictReader(f)]


def test_intent_accuracy_on_the_labelled_sample():
    rows = sample()
    assert len(rows) >= 85
    wrong = [(t, want, BA.classify(t, TODAY)[0]) for t, want in rows if BA.classify(t, TODAY)[0] != want]
    acc = 1 - len(wrong) / len(rows)
    assert acc >= 0.95, (acc, wrong)
    for intent in BA.INTENTS:
        assert any(w == intent for _, w in rows), intent                                    # every intent is represented
    assert all(BA.classify(t, TODAY)[0] != "unknown" for t, w in rows if w == "stop")        # and a stop request is never missed


def test_dates_in_plain_words():
    d = lambda s: BA.parse_date(s, TODAY)
    assert d("20 Jan") == date(2027, 1, 20) and d("Jan 20th") == date(2027, 1, 20) and d("28/01") == date(2027, 1, 28) and d("by 25th") == date(2027, 1, 25)
    assert d("tomorrow") == date(2027, 1, 12) and d("kal") == date(2027, 1, 12) and d("parso") == date(2027, 1, 13) and d("in 5 days") == date(2027, 1, 16) and d("next week") == date(2027, 1, 18)
    assert d("friday") == date(2027, 1, 15) and d("monday") == date(2027, 1, 18) and d("end of month") == date(2027, 1, 31)
    assert d("5 Jan") == date(2028, 1, 5) and d("31 feb") is None and d("hello") is None and d("32nd") is None            # past dates roll to next year; impossible ones are refused


def wa(e, phone, text, ref=None, secret="appsecret"):
    msg = {"from": phone, "type": "text", "text": {"body": text}}
    if ref:
        msg["context"] = {"id": ref}
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": [msg]}}]}]}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return e.c.post("/v1/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sig, "content-type": "application/json"})


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    e.run()
    ev = e.store.events_for_steps(e.invoices()["INV/1"]["id"])[0]
    ref = ev["provider_message_id"]
    assert ref
    return e, ref, e.invoices()["INV/1"]["id"]


def last(e):
    return e.sender.texts[-1]["text"]


def test_buyer_reply_runs_each_intent_through_the_same_rules_as_the_page(env):
    e, ref, iid = env
    phone = "919845012345"                                                                    # the number the reminder went to (+91 98450 12345)
    wa(e, phone, "what is the status", ref)
    assert "INV/1" in last(e) and "Rs 1,00,000.00 outstanding" in last(e) and "/p/" in last(e)
    wa(e, phone, "send me the link", ref)
    assert "UPI" in last(e) and "/p/" in last(e)
    wa(e, phone, "I will pay on 20 Jan", ref)
    assert "20 Jan 2027" in last(e) and e.store.get_invoice(iid)["promised_date"] == "2027-01-20"
    wa(e, phone, "I will pay", ref)
    assert last(e).startswith("Which date will you pay")
    wa(e, phone, "pay on 30 Dec", ref)
    assert "Which date" in last(e) or "20 Jan" not in last(e)                                  # a date a year away is refused
    assert e.store.get_invoice(iid)["promised_date"] == "2027-01-20"
    wa(e, phone, "call me", ref)
    assert "get in touch" in last(e) and any(ev["kind"] == "recon" for ev in e.store.events_for_invoice(iid))
    wa(e, phone, "goods not received", ref)
    assert "goods not received" in last(e) and e.store.get_invoice(iid)["status"] == "DISPUTED"
    assert any(ev["kind"] == "dispute" and ev["payload"]["reason"] == "Goods not received" for ev in e.store.events_for_invoice(iid))
    n = len(e.store.events_for_invoice(iid))
    wa(e, phone, "wrong amount", ref)
    assert len(e.store.events_for_invoice(iid)) == n                                           # already disputed: not recorded twice
    wa(e, phone, "I will pay on 22 Jan", ref)
    assert "disputed" in last(e) and e.store.get_invoice(iid)["promised_date"] == "2027-01-20"
    assert any(a["action"] == "assistant.reply" and a["actor"] == "buyer" for a in e.store.audit_entries())


def test_paid_claim_and_stop(env):
    e, ref, iid = env
    phone = "919845012345"
    wa(e, phone, "I have already paid via NEFT", ref)
    assert "already paid" in last(e) and e.store.get_invoice(iid)["status"] == "DISPUTED"
    wa(e, phone, "please stop messaging me", ref)
    assert "will not send you payment reminders" in last(e)
    assert e.store.get_invoice(iid)["opted_out_at"] and e.run()["sent"] == 0
    assert any(h["action"] == "consent.withdrawn" or "opt_out" in h["action"] for h in e.store.audit_entries())


def test_silence_for_strangers_forwards_unknown_references_and_bad_signatures(env):
    e, ref, iid = env
    n = len(e.sender.texts)
    assert wa(e, "919845012345", "status").status_code == 200 and len(e.sender.texts) == n                  # no reply context: silence
    wa(e, "919845012345", "status", "wamid.unknown")
    wa(e, "918888800000", "status", ref)                                                                    # another number replying to a forwarded reminder
    assert len(e.sender.texts) == n
    assert wa(e, "919845012345", "status", ref, secret="wrong").status_code == 403
    e.store.db.execute("UPDATE invoices SET status = 'PAID', outstanding_paise = 0 WHERE id = ?", (iid,))
    wa(e, "919845012345", "how much", ref)
    assert "settled" in last(e)
    wa(e, "919845012345", "gibberish text here", ref)
    assert "settled" in last(e)


def test_unknown_gets_the_menu(env):
    e, ref, iid = env
    wa(e, "919845012345", "hmm will check", ref)
    assert "STATUS" in last(e) and "STOP" in last(e) and e.store.get_invoice(iid)["status"] != "DISPUTED"


def test_native_script_words_are_understood_and_replies_use_the_buyers_language(env, monkeypatch):
    e, ref, iid = env
    cls = lambda t: BA.classify(t, TODAY)
    assert cls("कृपया संदेश बंद करो")[0] == "stop" and cls("ಸಂದೇಶ ಬೇಡ")[0] == "stop"
    assert cls("मुझे कॉल करें")[0] == "human" and cls("ಕರೆ ಮಾಡಿ")[0] == "human"
    assert cls("भुगतान हो गया है")[0] == "paid_claim" and cls("ನಾನು ಪಾವತಿಸಿದ್ದೇನೆ")[0] == "paid_claim"
    assert cls("सामान नहीं मिला") == ("dispute", {"reason": "Goods not received"}) and cls("तपाईं")[0] == "unknown"
    assert cls("पेमेंट लिंक भेजें")[0] == "pay" and cls("बकाया कितना है")[0] == "status"
    assert BA.say("hi", "stop", seller="X").startswith("समझ गए") and BA.say("kn", "stop", seller="X").startswith("ಅರ್ಥವಾಯಿತು") and BA.say("fr", "stop", seller="X").startswith("Understood")
    assert set(BA.REPLY) >= {"stop", "settled", "human", "paid_claim", "dispute", "ask_date", "disputed_first", "promise", "pay", "status", "overdue", "due_on", "unknown"}
    for k, v in BA.REPLY.items():
        assert len(v) == 3 and all(v), k
    phone = "919845012345"
    bid = e.store.get_invoice(iid)["buyer_id"]
    e.store.set_language(bid, "hi")
    wa(e, phone, "बकाया कितना है", ref)
    assert "बकाया" in last(e) and "INV/1" in last(e) and "/p/" in last(e)
    wa(e, phone, "I will pay on 20 Jan", ref)
    assert "धन्यवाद" in last(e) and "20 जन" in last(e)
    monkeypatch.setenv("DUECLOCK_ENV", "production")                                                   # unreviewed language: English only
    wa(e, phone, "what is the status", ref)
    assert "outstanding" in last(e)
