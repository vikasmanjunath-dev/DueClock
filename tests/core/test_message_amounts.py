"""F01 findings: every message quotes what is really still owed, and none chases or thanks-for-promising a bill already paid at the bank."""
from dueclock.core.messaging import SendResult
from tests.core.test_reminders import Env, at, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def promised(e, on="2027-01-20"):
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    assert e.c.post(f"/p/{tok}/promise", content=f"date={on}", headers=FORM).status_code == 303
    return iid


def bank_pays(e, rupees):
    e.c.post("/v1/credits/import", json={"format": "csv", "text": f"Date,Narration,Debit,Credit\n11/01/2027,NEFT ZENITH TOOLING INV/1,,{rupees}.00\n"}, headers=e.h)
    credit = e.store.list_credits()[0]
    match = [m for m in e.store.matches_for_credit(credit["id"]) if m["status"] == "suggested"][0]
    assert e.c.post(f"/v1/matches/{match['id']}/confirm", headers=e.h).status_code == 200


def test_no_confirmation_once_the_bank_has_the_money(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    promised(e)
    bank_pays(e, 100000)
    e.run()
    assert not [m for m in e.sender.sent if "promise_confirmation" in m["template"]]


def test_the_confirmation_quotes_what_is_left_after_a_part_payment(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    promised(e)
    bank_pays(e, 30000)
    e.run()
    assert [m["vars"][3] for m in e.sender.sent if "promise_confirmation" in m["template"]] == ["70,000.00"]


def test_a_resend_is_dropped_when_the_bill_was_paid_in_the_meantime(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    e.sender.script.append(SendResult(False, error="temporary", retryable=True))
    e.run()
    assert len(e.sender.sent) == 1
    bank_pays(e, 100000)
    e.now = at(2027, 1, 13)
    e.run()
    assert all("payment_received" in m["template"] for m in e.sender.sent[1:])
