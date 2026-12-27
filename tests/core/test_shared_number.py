"""Two ledgers, one WhatsApp number: one person. One message a day between them, and a stop on either stops both (G2)."""
from urllib.parse import urlencode

from tests.core.test_reminders import Env, at, rec

FORM = {"content-type": "application/x-www-form-urlencoded"}


def two_ledgers(tmp_path):
    return Env(tmp_path, records=[rec(1, buyer="Zenith Tooling", date_="2026-09-10"), rec(2, buyer="Zenith Tooling Unit 2", mobile="98450-12345", date_="2026-09-10"),
                                  rec(3, buyer="Apex Auto", mobile="+91 90000 00001", date_="2026-09-10")])


def test_one_message_a_day_to_one_number(tmp_path):
    e = two_ledgers(tmp_path)
    out = e.run()
    assert len(e.sender.sent) == 2 and len({m["to"] for m in e.sender.sent}) == 2
    assert any(w["reason"] == "DAILY_CAP" for w in out["waiting"])
    e.run()
    assert len(e.sender.sent) == 2


def test_the_other_ledger_has_its_turn_the_next_day(tmp_path):
    e = two_ledgers(tmp_path)
    e.run()
    e.now = at(2027, 1, 12)
    e.run()
    shared = [m for m in e.sender.sent if m["to"].endswith("9845012345")]
    assert len(shared) == 2 and shared[0]["vars"] != shared[1]["vars"]


def test_a_stop_recorded_by_the_owner_covers_the_number(tmp_path):
    e = two_ledgers(tmp_path)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    ids = {r["buyer_name"]: r["buyer_id"] for r in e.store.list_invoices(True)}
    token = e.c.get("/app/buyers").text.split('name="csrf" value="')[1].split('"')[0]
    e.c.post(f"/app/buyers/{ids['Zenith Tooling']}/consent", content=urlencode({"csrf": token, "opt": "no"}), headers=FORM)
    assert e.store.get_buyer(ids["Zenith Tooling Unit 2"])["opted_out_at"] and not e.store.get_buyer(ids["Apex Auto"])["opted_out_at"]
    e.run()
    assert [m["to"][-4:] for m in e.sender.sent] == ["0001"]


def test_the_api_stop_covers_the_number_too(tmp_path):
    e = two_ledgers(tmp_path)
    ids = {r["buyer_name"]: r["buyer_id"] for r in e.store.list_invoices(True)}
    assert e.c.delete(f"/v1/buyers/{ids['Zenith Tooling']}/opt-in", headers=e.h).status_code == 200
    assert e.store.get_buyer(ids["Zenith Tooling Unit 2"])["opted_out_at"]
    assert e.c.delete("/v1/buyers/nope/opt-in", headers=e.h).status_code == 404


def test_the_same_number_typed_differently_is_not_a_change():
    from dueclock.core.contacts_import import plan
    buyers = [{"id": "b", "name": "Zenith  Tooling", "name_key": "zenith tooling", "mobile": "+91 98450 12345", "email": "A@x.example"}]
    p = plan("Party's Name,Phone/Mobile No.,Email\nZENITH TOOLING,098450-12345,a@X.example\n", buyers, overwrite=True)
    assert p["error"] is None and [(r["status"], r["changes"]) for r in p["rows"]] == [("same", {})]
    assert plan("Buyer,Mobile\nZenith\u200b Tooling,9845099999\n", buyers)["rows"][0]["status"] == "conflict"


def test_a_renamed_ledger_does_not_forget_the_stop(tmp_path):
    e = two_ledgers(tmp_path)
    ids = {r["buyer_name"]: r["buyer_id"] for r in e.store.list_invoices(True)}
    e.c.delete(f"/v1/buyers/{ids['Apex Auto']}/opt-in", headers=e.h)
    e.sync([rec(3, buyer="Apex Automotive Pvt Ltd", mobile="90000 00001", date_="2026-09-10")])
    new = next(r for r in e.store.list_invoices(True) if r["buyer_name"] == "Apex Automotive Pvt Ltd")
    buyer = e.store.get_buyer(new["buyer_id"])
    assert buyer["id"] != ids["Apex Auto"] and buyer["opted_out_at"]
    assert "the same number had said stop" in str(e.store.consent_history(buyer["id"]))
    assert e.c.put(f"/v1/buyers/{buyer['id']}/opt-in", json={"source": "they asked to start again"}, headers=e.h).status_code == 200
    assert not e.store.get_buyer(buyer["id"])["opted_out_at"]                       # a fresh yes still lifts it


def test_moving_a_stopped_number_onto_another_record_stops_it_too(tmp_path):
    e = two_ledgers(tmp_path)
    ids = {r["buyer_name"]: r["buyer_id"] for r in e.store.list_invoices(True)}
    e.c.delete(f"/v1/buyers/{ids['Apex Auto']}/opt-in", headers=e.h)
    e.store.replace_mobile(ids["Zenith Tooling"], "9000000001", "owner")
    assert e.store.get_buyer(ids["Zenith Tooling"])["opted_out_at"] and not e.store.get_buyer(ids["Zenith Tooling Unit 2"])["opted_out_at"]


def test_editing_the_records_does_not_buy_a_second_message_the_same_day(tmp_path):
    e = two_ledgers(tmp_path)
    e.run()
    ids = {r["buyer_name"]: r["buyer_id"] for r in e.store.list_invoices(True)}
    sent_to = next(m for m in e.sender.sent if m["to"].endswith("9845012345"))
    first = "Zenith Tooling" if "INV/1" in sent_to["vars"] else "Zenith Tooling Unit 2"
    e.store.replace_mobile(ids[first], None, "owner")
    before = len(e.sender.sent)
    e.run()
    assert len(e.sender.sent) == before


def test_the_recipient_is_erased_with_the_buyer(tmp_path):
    from dueclock.core import privacy
    e = two_ledgers(tmp_path)
    e.run()
    ids = {r["buyer_name"]: r["buyer_id"] for r in e.store.list_invoices(True)}
    privacy.erase_buyer(e.store, ids["Apex Auto"], "owner")
    rows = e.store.db.query("SELECT i.buyer_id, r.recipient FROM reminder_events r JOIN invoices i ON i.id = r.invoice_id WHERE r.tenant_id = ?", (e.store.tid,))
    assert rows and all(r["recipient"] is None for r in rows if r["buyer_id"] == ids["Apex Auto"])
    assert any(r["recipient"] for r in rows if r["buyer_id"] != ids["Apex Auto"])
