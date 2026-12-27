import hashlib
import hmac
import json
import re
from datetime import timedelta

from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import GOOD

FORM = {"content-type": "application/x-www-form-urlencoded"}
OWNER = "+919999911111"


def inbound(e, phone, text, secret="appsecret"):
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": [{"from": phone.lstrip("+"), "type": "text", "text": {"body": text}}]}}]}]}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return e.c.post("/v1/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sig, "content-type": "application/json"})


def replies(e):
    return [t["text"] for t in e.sender.texts]


def pair(e, phone=OWNER):
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get("/app/settings").text).group(1)
    r = e.c.post("/app/settings/bot/pair", content=f"csrf={tok}&mobile={phone.replace('+', '%2B')}", headers=FORM)
    page = e.c.get("/app/settings").text
    m = re.search(r"PAIR ([A-Z2-9]{8})", page)
    return tok, r, page, m.group(1) if m else None


def test_pairing_is_one_time_phone_bound_and_shown_once(tmp_path):
    e = Env(tmp_path)
    tok, r, page, code = pair(e)
    assert "msg=bot_code" in r.headers["location"] and code and "ending 1111" in page
    assert not re.search(r"PAIR [A-Z2-9]{8}", e.c.get("/app/settings").text)                       # shown once
    assert inbound(e, "+918888800000", f"PAIR {code}").status_code == 200 and replies(e) == []   # another phone cannot use it
    assert inbound(e, OWNER, "PAIR ZZZZ2222").status_code == 200 and replies(e) == []             # wrong code: silence
    assert inbound(e, OWNER, "who owes me?").status_code == 200 and replies(e) == []              # not paired yet: silence
    inbound(e, OWNER, f"pair {code.lower()}")
    assert replies(e) == ["Paired. Send HELP to see what you can do."]
    inbound(e, OWNER, f"PAIR {code}")
    assert len(replies(e)) == 1                                                                   # single use
    assert e.app.state.control.bot_phone(e.tid) == OWNER.lstrip("+") and any(a["action"] == "bot.paired" for a in e.store.audit_entries())
    assert OWNER not in json.dumps(e.store.audit_entries())                                       # the number is masked in the audit log
    assert "Paired phone: <b>" in e.c.get("/app/settings").text and OWNER[-4:] in e.c.get("/app/settings").text and OWNER not in e.c.get("/app/settings").text
    assert "bot_invalid" in e.c.post("/app/settings/bot/pair", content=f"csrf={tok}&mobile=123", headers=FORM).headers["location"]
    e.c.post("/app/settings/bot/unpair", content=f"csrf={tok}", headers=FORM)
    inbound(e, OWNER, "help")
    assert len(replies(e)) == 1 and e.app.state.control.bot_phone(e.tid) is None                  # unpaired: silence again


def test_code_expires(tmp_path):
    e = Env(tmp_path)
    cp = e.app.state.control
    from dueclock.core.owner_bot import code_hash
    cp.bot_new_pair(e.tid, code_hash("ABCD2345", OWNER.lstrip("+")), 900, now=1000)
    assert cp.bot_take_pair(code_hash("ABCD2345", OWNER.lstrip("+")), OWNER, now=2000) is None
    cp.bot_new_pair(e.tid, code_hash("ABCD2345", OWNER.lstrip("+")), 900, now=1000)
    assert cp.bot_take_pair(code_hash("ABCD2345", OWNER.lstrip("+")), OWNER, now=1500) == e.tid


def paired(tmp_path, **kw):
    e = Env(tmp_path, **kw)
    _, _, _, code = pair(e)
    inbound(e, OWNER, f"PAIR {code}")
    e.sender.texts.clear()
    return e


def test_reading_commands_and_reversible_pause(tmp_path):
    e = paired(tmp_path, records=[rec(1, date_="2026-12-10"), rec(2, buyer="Orbit Parts", date_="2026-11-01", amount=250000)])
    for text, needle in (("help", "DueClock commands"), ("Who owes me over 10 days?", "Orbit Parts"), ("today", "Chase first"), ("digest", "receivables on"), ("how much is overdue?", "overdue on 2 invoice"),
                         ("approvals", "No approvals waiting"), ("blah blah", "did not understand")):
        e.sender.texts.clear()
        assert inbound(e, OWNER, text).status_code == 200
        assert needle in replies(e)[0], (text, replies(e))
    inbound(e, OWNER, "pause")
    assert e.store.get_setting("reminders_paused") == "1" and "paused" in replies(e)[-1]
    inbound(e, OWNER, "resume")
    assert e.store.get_setting("reminders_paused") == "0" and any(a["actor"] == "owner (WhatsApp)" for a in e.store.audit_entries())


def test_recording_a_payment_needs_yes_and_expires(tmp_path):
    e = paired(tmp_path, records=[rec(1, date_="2026-12-10")])
    iid = e.invoices()["INV/1"]["id"]
    inbound(e, OWNER, "paid inv/1 40,000")
    assert "Record a payment of Rs 40,000" in replies(e)[-1] and "Reply YES" in replies(e)[-1] and e.store.list_adjustments(iid) == []        # nothing changes before YES
    inbound(e, OWNER, "yes")
    adj = e.store.list_adjustments(iid)
    assert len(adj) == 1 and adj[0]["paise"] == 4_000_000 and "Recorded Rs 40,000" in replies(e)[-1]
    assert any(a["action"] == "adjustment.add" and a["actor"] == "owner (WhatsApp)" for a in e.store.audit_entries())
    inbound(e, OWNER, "yes")
    assert "Nothing is waiting" in replies(e)[-1] and len(e.store.list_adjustments(iid)) == 1        # no double recording
    inbound(e, OWNER, "paid INV/1 99,999,999")
    assert "at most" in replies(e)[-1]
    inbound(e, OWNER, "paid NOPE/9 5")
    assert "0 open invoices" in replies(e)[-1]
    inbound(e, OWNER, "paid INV/1 100")
    inbound(e, OWNER, "no")
    assert "Cancelled" in replies(e)[-1] and len(e.store.list_adjustments(iid)) == 1
    inbound(e, OWNER, "paid INV/1 100")
    e.now += timedelta(minutes=11)
    inbound(e, OWNER, "yes")
    assert "Nothing is waiting" in replies(e)[-1] and len(e.store.list_adjustments(iid)) == 1        # an old question cannot be confirmed later


def test_deciding_an_approval_from_the_phone(tmp_path):
    e = paired(tmp_path, records=[rec(1, date_="2026-12-10")])
    e.store.set_setting("approval_firm_steps", "1")
    e.run()
    aid = e.store.list_approvals("pending")[0]["id"]
    inbound(e, OWNER, "approvals")
    assert "firm reminder" in replies(e)[-1] and "approve 1" in replies(e)[-1]
    inbound(e, OWNER, "approve 5")
    assert "No approval with that number" in replies(e)[-1]
    inbound(e, OWNER, "approve 1")
    assert e.store.list_approvals("pending")[0]["id"] == aid                                          # not yet: it asked first
    inbound(e, OWNER, "yes")
    assert "approved" in replies(e)[-1].lower() and not e.store.list_approvals("pending") and e.store.list_approvals("approved")[0]["decided_by"] == "owner (WhatsApp)"
    assert e.run()["sent"] == 1                                                                        # the held reminder goes out once approved


def test_each_business_reaches_only_its_own_data_rate_limit_and_containment(tmp_path):
    e = paired(tmp_path, records=[rec(1, buyer="Mine Only Co", date_="2026-10-01")])
    cp = e.app.state.control
    tid2, key2 = cp.create_tenant("Second")
    h2 = {"X-API-Key": key2}
    e.c.put("/v1/supplier", json={"business_name": "Second", "category": "MICRO", "activity": "MANUFACTURING"}, headers=h2)
    e.c.post("/v1/connector/sync", json={"connector_version": "t", "records": [rec(1, buyer="Their Secret Co", date_="2026-10-01")]}, headers=h2)
    cp.bot_new_pair(tid2, __import__("dueclock.core.owner_bot", fromlist=["x"]).code_hash("QQQQ2222", "917777700000"), 900)
    inbound(e, "+917777700000", "PAIR QQQQ2222")
    e.sender.texts.clear()
    inbound(e, OWNER, "top 5 buyers")
    inbound(e, "+917777700000", "top 5 buyers")
    mine, theirs = replies(e)
    assert "Mine Only Co" in mine and "Their Secret" not in mine and "Their Secret Co" in theirs and "Mine Only" not in theirs
    assert inbound(e, OWNER, "x", secret="wrong").status_code == 403                                  # unsigned messages are refused outright
    e.sender.texts.clear()
    for _ in range(65):
        inbound(e, OWNER, "help")
    assert len(replies(e)) <= 60                                                                      # an hour's allowance, then silence
    cp.contain_tenant(e.tid)
    assert cp.bot_phone(e.tid) is None


def test_owner_only_pairing_and_sender_without_session_support(tmp_path):
    e = Env(tmp_path)
    cp = e.app.state.control
    cp.create_user(e.tid, "mgr@acme.example", "Mia", "manager", GOOD)
    e.c.post("/app/login", content=f"email=mgr%40acme.example&password={GOOD}", headers=FORM)
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get("/app/settings").text).group(1)
    assert e.c.post("/app/settings/bot/pair", content=f"csrf={tok}&mobile=%2B919999911111", headers=FORM).status_code == 403
    e.app.state.engine.sender = object()                                                               # a sender that cannot send free text: no crash
    cp.bot_new_pair(e.tid, __import__("dueclock.core.owner_bot", fromlist=["x"]).code_hash("ABCD2345", OWNER.lstrip("+")), 900)
    assert inbound(e, OWNER, "PAIR ABCD2345").status_code == 200 and cp.bot_phone(e.tid) == OWNER.lstrip("+").lstrip("+")
