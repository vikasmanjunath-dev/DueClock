"""F03-F07: the buyer's own page, follow-up notes, contact changes, and where the new data goes."""
import io
import re
from datetime import timedelta
import zipfile
from urllib.parse import urlencode

import pytest

from dueclock.core import privacy
from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


@pytest.fixture()
def e(tmp_path):
    env = Env(tmp_path, records=[rec(1, date_="2026-09-10"), rec(2, date_="2026-10-10", amount=40000), rec(3, buyer="Apex Parts", mobile="+91 98860 54321", date_="2026-10-01")])
    env.c.post("/app/login", content="key=" + env.h["X-API-Key"], headers=FORM)
    env.buyer = env.store.get_invoice(env.invoices()["INV/1"]["id"])["buyer_id"]
    env.ids = {k: v["id"] for k, v in env.invoices().items()}
    return env


def page(e, buyer=None):
    return e.c.get(f"/app/buyers/{buyer or e.buyer}").text


def post(e, path, data, buyer=None):
    token = re.search(r'name="csrf" value="([^"]+)"', page(e)).group(1)
    return e.c.post(f"/app/buyers/{buyer or e.buyer}/{path}", content=urlencode({"csrf": token, **data}), headers=FORM)


def test_no_outcome_is_chosen_for_the_owner(e):
    assert '<select id="fo" name="outcome" required><option value="">' in page(e)
    assert post(e, "followups", {"kind": "call", "outcome": ""}).headers["location"].endswith("err=invalid") and e.store.followups(e.buyer) == []


def test_the_page_shows_only_this_buyer(e):
    text = page(e)
    assert "Zenith Tooling" in text and "INV/1" in text and "INV/2" in text and "INV/3" not in text and "Apex" not in text
    assert "₹1,40,000.00" in text and "owed on 2 bills" in text
    assert f'href="/app/buyers/{e.buyer}"' in e.c.get("/app/buyers").text


def test_a_note_alone_changes_nothing_else(e):
    assert post(e, "followups", {"kind": "call", "outcome": "no_answer", "note": "Rang twice <b>"}).headers["location"].endswith("?msg=saved")
    text = page(e)
    assert "Phone call: no answer. Rang twice &lt;b&gt;" in text
    assert e.store.get_invoice(e.ids["INV/1"])["promised_date"] is None


def test_a_date_they_named_holds_reminders_only_for_the_ticked_bills(e):
    post(e, "followups", {"kind": "call", "outcome": "promised", "promised": "2027-01-20", f"bill_{e.ids['INV/1']}": "on"})
    assert e.store.get_invoice(e.ids["INV/1"])["promised_date"] == "2027-01-20" and e.store.get_invoice(e.ids["INV/2"])["promised_date"] is None
    text = page(e)
    assert "date given 20 Jan 2027 for INV/1" in text and "Buyer promised" not in text           # it was the owner who typed it
    e.run()
    assert [m["template"].split("_", 1)[1].rsplit("_", 1)[0] for m in e.sender.sent if "INV/1" in m["vars"]] in ([], ["s6_promise_confirmation"])          # nothing that chases
    assert "gets one confirming it" in text


@pytest.mark.parametrize("data", [{"promised": "2026-01-01"}, {"promised": "2030-01-01"}, {"promised": "nonsense"}, {"next": "2027-01-11"}, {"bill_": "on"}])
def test_bad_dates_are_refused_and_nothing_is_saved(e, data):
    if "bill_" in data:
        data = {f"bill_{e.ids['INV/1']}": "on"}                                                  # a bill ticked with no date
    r = post(e, "followups", {"kind": "call", "outcome": "promised", **data})
    assert r.headers["location"].endswith("err=invalid_date") and e.store.followups(e.buyer) == []


def test_another_buyers_bill_cannot_be_promised_from_here(e):
    post(e, "followups", {"kind": "call", "outcome": "promised", "promised": "2027-01-20", f"bill_{e.ids['INV/3']}": "on"})
    assert e.store.get_invoice(e.ids["INV/3"])["promised_date"] is None


def test_a_new_number_has_to_agree_again(e):
    assert e.store.get_buyer(e.buyer)["opt_in_at"]
    post(e, "contact", {"mobile": "+91 98450-12345", "email": ""})                               # the same number written differently
    assert e.store.get_buyer(e.buyer)["opt_in_at"]
    post(e, "contact", {"mobile": "9000012345", "email": ""})
    assert e.store.get_buyer(e.buyer)["opt_in_at"] is None and "mobile number changed" in page(e)
    e.run()
    assert all(m["to"] != "919000012345" for m in e.sender.sent)


def test_the_contacts_import_follows_the_same_rule(e):
    e.store.set_buyer_contact_fields(e.buyer, "9000012345", None)
    assert e.store.get_buyer(e.buyer)["opt_in_at"] is None


def test_a_stop_survives_a_number_change(e):
    e.store.opt_out(e.buyer, "2027-01-10T00:00:00+00:00")
    post(e, "contact", {"mobile": "9000012345", "email": ""})
    assert e.store.get_buyer(e.buyer)["opted_out_at"]


@pytest.mark.parametrize("data,err", [({"mobile": "12345", "email": ""}, "invalid_mobile"), ({"mobile": "", "email": "not-an-email"}, "invalid_email")])
def test_bad_contact_details_are_refused(e, data, err):
    before = e.store.get_buyer(e.buyer)["mobile"]
    assert post(e, "contact", data).headers["location"].endswith("err=" + err) and e.store.get_buyer(e.buyer)["mobile"] == before


def test_consent_from_this_page_comes_back_here(e):
    assert post(e, "consent", {"opt": "no", "back": "record"}).headers["location"] == f"/app/buyers/{e.buyer}?msg=optout"


def test_a_note_can_be_deleted(e):
    post(e, "followups", {"kind": "visit", "outcome": "note", "note": "wrong buyer"})
    fid = e.store.followups(e.buyer)[0]["id"]
    post(e, f"followups/{fid}/delete", {})
    assert e.store.followups(e.buyer) == []


def test_viewers_and_strangers(e):
    assert e.c.get("/app/buyers/nobody").status_code == 404
    e.app.state.control.create_user(e.tid, "v@example.com", "V", "viewer", "correct-horse-9!")
    e.c.cookies.clear()
    assert e.c.get(f"/app/buyers/{e.buyer}").status_code == 303
    e.c.post("/app/login", content=urlencode({"email": "v@example.com", "password": "correct-horse-9!"}), headers=FORM)
    text = page(e)
    assert "Save follow-up" not in text and "Save contact" not in text
    assert e.c.post(f"/app/buyers/{e.buyer}/followups", content="kind=call&outcome=note", headers=FORM).status_code == 403


def test_the_notes_are_in_exports_and_leave_on_erasure(e):
    post(e, "followups", {"kind": "call", "outcome": "note", "note": "Spoke to Ravi"})
    assert privacy.export_buyer(e.store, e.buyer)["our_follow_ups_with_you"][0]["note"] == "Spoke to Ravi"
    z = zipfile.ZipFile(io.BytesIO(e.c.get("/app/export.zip").content))
    assert "Spoke to Ravi" in z.read("followups.csv").decode("utf-8-sig")
    assert "Spoke to Ravi" not in "".join(a["detail"] or "" for a in e.store.audit_entries())
    privacy.erase_buyer(e.store, e.buyer, "owner")
    assert all(not f["note"] for f in e.store.followups(e.buyer))


def test_today_waits_until_the_call_again_date_and_then_asks(e):
    post(e, "followups", {"kind": "call", "outcome": "will_check", "next": "2027-01-15"})
    before = [x for x in e.c.get("/v1/worklist", headers=e.h).json()["items"] if x["buyer"] == "Zenith Tooling"]
    assert before and all(x["action"] == "Wait: you plan to call again on 15 Jan 2027" for x in before)
    assert any("last phone call on 11 Jan 2027: will check and come back" in w for w in before[0]["why"])
    e.now = e.now.replace(day=15)
    after = [x for x in e.c.get("/v1/worklist", headers=e.h).json()["items"] if x["buyer"] == "Zenith Tooling"]
    assert all(x["action"] == "Call the buyer: you planned to on 15 Jan 2027" for x in after)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)                      # four days on, the earlier session has ended
    today = e.c.get("/app/worklist").text
    assert "(2 invoices)</a>" in today and today.count("you planned to on 15 Jan 2027") == 1


def test_a_later_note_replaces_the_plan(e):
    post(e, "followups", {"kind": "call", "outcome": "will_check", "next": "2027-01-15"})
    post(e, "followups", {"kind": "call", "outcome": "note"})
    assert not any("call again" in x["action"] for x in e.c.get("/v1/worklist", headers=e.h).json()["items"])


def test_a_phone_shows_the_column_names_beside_each_value(e):
    assert '<td data-label="Outstanding"' in page(e) and '<td data-label="Position"' in page(e)


def test_deleting_a_mistaken_note_lifts_the_hold_it_created(e):
    bill = e.invoices()["INV/1"]["id"]
    post(e, "followups", {"kind": "call", "outcome": "promised", "promised": "2027-01-20", "bill_" + bill: "on"})
    assert e.store.get_invoice(bill)["promised_date"] == "2027-01-20"
    fid = e.store.followups(e.buyer)[0]["id"]
    post(e, f"followups/{fid}/delete", {})
    assert e.store.get_invoice(bill)["promised_date"] is None and not [x for x in e.store.events_for_invoice(bill) if x["kind"] == "promise"]


def test_deleting_the_later_of_two_notes_returns_to_the_earlier_date(e):
    bill = e.invoices()["INV/1"]["id"]
    post(e, "followups", {"kind": "call", "outcome": "promised", "promised": "2027-01-20", "bill_" + bill: "on"})
    e.now = e.now + timedelta(minutes=10)
    post(e, "followups", {"kind": "call", "outcome": "promised", "promised": "2027-02-01", "bill_" + bill: "on"})
    fid = e.store.followups(e.buyer)[0]["id"]
    post(e, f"followups/{fid}/delete", {})
    assert e.store.get_invoice(bill)["promised_date"] == "2027-01-20"
