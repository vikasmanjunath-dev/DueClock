"""A buyer's STOP reaches every record with that phone number, quoted or not."""
import json

from tests.core.test_reminders import Env, rec, sig

PHONE = "919845012345"
RECORDS = [rec(1), rec(2, buyer="Zenith Tooling Unit 2", mobile="098450 12345"), rec(3, buyer="Other Co", mobile="+91 99000 11111")]


def send(e, text, quoted=None, phone=PHONE):
    msg = {"from": phone, "type": "text", "text": {"body": text}, **({"context": {"id": quoted}} if quoted else {})}
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": [msg]}}]}]}).encode()
    assert e.c.post("/v1/webhooks/whatsapp", content=body, headers=sig(body)).status_code == 200


def out(e):
    return {r["name"] for r in e.store.db.query("SELECT name FROM buyers WHERE tenant_id = ? AND opted_out_at IS NOT NULL", (e.tid,))}


BOTH = {"Zenith Tooling", "Zenith Tooling Unit 2"}


def test_a_plain_stop_opts_out_every_record_with_that_number_and_confirms_once(tmp_path):
    e = Env(tmp_path, records=RECORDS)
    e.run()
    send(e, "STOP.")
    assert out(e) == BOTH and len(e.sender.texts) == 1 and e.sender.texts[0]["to"] == PHONE
    assert any(a["action"] == "buyer.opt_out" and a["actor"] == "buyer" for a in e.store.audit_entries())


def test_hindi_stop_works_unquoted(tmp_path):
    e = Env(tmp_path, records=RECORDS)
    e.run()
    send(e, "मत भेजो")
    assert out(e) == BOTH


def test_a_quoted_stop_also_covers_the_other_record_with_the_same_number(tmp_path):
    e = Env(tmp_path, records=RECORDS)
    e.run()
    mine = e.store.db.one("SELECT e.provider_message_id AS m FROM reminder_events e JOIN invoices i ON i.id = e.invoice_id WHERE i.invoice_number = 'INV/1' AND e.tenant_id = ?", (e.tid,))["m"]
    send(e, "please stop these messages", quoted=mine)
    assert out(e) == BOTH


def test_unquoted_chatter_and_strangers_change_nothing_and_get_no_reply(tmp_path):
    e = Env(tmp_path, records=RECORDS)
    e.run()
    send(e, "the truck will stop at the gate")
    send(e, "stop", phone="919000000000")
    assert out(e) == set() and e.sender.texts == []


def test_a_business_that_never_messaged_the_number_is_left_alone(tmp_path):
    e = Env(tmp_path, records=RECORDS)
    send(e, "stop")
    assert out(e) == set() and e.sender.texts == []


def test_the_owner_sees_that_consent_was_withdrawn_before_recording_it_again(tmp_path):
    e = Env(tmp_path, records=RECORDS)
    e.run()
    send(e, "stop")
    assert e.c.post("/app/login", content=f"key={e.h['X-API-Key']}", headers={"Content-Type": "application/x-www-form-urlencoded"}).status_code == 303
    page = e.c.get(f"/app/invoices/{e.invoices()['INV/1']['id']}").text
    assert "Consent was withdrawn on 11 Jan 2027" in page


def test_stop_on_the_web_page_covers_the_same_records(tmp_path):
    e = Env(tmp_path, records=RECORDS)
    tok = e.c.post(f"/v1/invoices/{e.invoices()['INV/1']['id']}/link", headers=e.h).json()["url"].split("/p/")[1]
    assert e.c.post(f"/p/{tok}/privacy", content="kind=withdraw", headers={"content-type": "application/x-www-form-urlencoded"}).status_code == 303
    assert out(e) == BOTH
