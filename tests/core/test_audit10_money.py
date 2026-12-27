"""Money faults found by the audit of 27 December: every place that says what is owed must agree."""
from datetime import timedelta

from dueclock.core import reconcile
from dueclock.core.api import ist_today
from tests.core.test_reminders import Env, rec



def pay(e, iid, amount, kind="payment", day="2027-01-09"):
    return e.c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": kind, "date": day, "amount": amount}, headers=e.h)


def one(e):
    return e.invoices()["INV/1"]


def test_a_payment_recorded_by_hand_stops_the_reminders_and_shows_as_paid(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    assert pay(e, one(e)["id"], 100000).status_code == 200
    assert one(e)["outstanding"] == 0 and one(e)["recorded_not_in_tally"] == 100000
    e.run()
    assert not e.sender.sent


def test_a_part_payment_recorded_by_hand_is_taken_off_what_is_asked_for(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    assert pay(e, one(e)["id"], 30000).status_code == 200 and pay(e, one(e)["id"], 10000, "tds", "2027-01-08").status_code == 200
    assert one(e)["outstanding"] == 60000


def test_tally_catching_up_does_not_count_the_payment_twice(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    today = ist_today()
    pay(e, one(e)["id"], 40000, day=(today - timedelta(days=2)).isoformat())
    e.sync([rec(1, pending=60000, date_="2026-11-01")])
    assert one(e)["outstanding"] == 60000


def test_a_receipt_typed_in_after_tally_showed_it_is_the_same_money(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    e.sync([rec(1, pending=60000, date_="2026-11-01")])
    pay(e, one(e)["id"], 40000, day=(ist_today() + timedelta(days=1)).isoformat())
    assert one(e)["outstanding"] == 60000


def test_hand_entries_cannot_add_up_to_more_than_the_bill(tmp_path):
    e = Env(tmp_path, records=[rec(1)])
    assert pay(e, one(e)["id"], 60000).status_code == 200
    r = pay(e, one(e)["id"], 60000, day="2027-01-10")
    assert r.status_code == 422 and "more than the bill" in r.text


def test_a_receipt_tally_already_has_is_not_deducted_again_by_the_bank_match(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    e.sync([rec(1, pending=60000, date_="2026-11-01")])                        # the receipt reaches Tally first
    day = ist_today() - timedelta(days=2)
    text = f"Date,Narration,Debit,Credit\n{day:%d/%m/%Y},NEFT ZENITH TOOLING INV/1 UTR123,,40000.00\n"
    assert e.c.post("/v1/credits/import", json={"format": "csv", "text": text}, headers=e.h).status_code == 200
    credit = e.store.list_credits()[0]
    m = reconcile.assign_manually(e.store, credit["id"], [{"invoice_id": one(e)["id"], "invoice_number": "INV/1", "paise": 4_000_000}], "owner")
    assert one(e)["outstanding"] == 60000
    reconcile.unconfirm(e.store, m["id"], "owner")
    assert one(e)["outstanding"] == 60000


def test_interest_on_a_bill_paid_late_is_still_shown(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-10-01")])
    iid = one(e)["id"]
    pay(e, iid, 100000)
    clock = one(e)["clock"]
    assert clock["settled_interest"] > 0
    cert = e.c.get(f"/v1/invoices/{iid}/certificate", headers=e.h)
    assert cert.status_code == 200
    quote = e.c.post(f"/v1/invoices/{iid}/settlement", json={}, headers=e.h).json()
    assert quote["owed_on_pay_date"]["interest"] == round(clock["settled_interest"], 2)


def test_the_what_if_counts_a_payment_dated_ahead(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-10-01")])
    q = e.c.post(f"/v1/invoices/{one(e)['id']}/settlement", json={"pay_on": "2027-02-15", "pay_amount": 100000}, headers=e.h).json()
    assert q["part_payment"]["if_applied"]["principal_first"]["principal_remaining"] == 0


def test_the_digest_counts_overdue_bills_of_an_incomplete_profile(tmp_path):
    from datetime import date

    from dueclock.core import digest
    view = {"outstanding": 1000.0, "clock": {"is_overdue": True, "covered": False, "interest": 0.0, "days_remaining": -5}}
    text = str(digest.build("Co", date(2027, 1, 11), {"items": []}, [view], 0, 0))
    assert "on 1 invoice(s)" in text
