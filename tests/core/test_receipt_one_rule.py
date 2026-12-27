"""B-155: one rule decides whether bank money comes off the balance; the payment records only date it for interest, and must say the same amount."""
from datetime import timedelta

import pytest

from dueclock.core import reconcile
from dueclock.core.api import ist_today
from dueclock.core.evaluation import owed_and_records
from tests.core.test_reminders import Env, rec


def bill(tmp_path, pending=100000):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    if pending != 100000:
        e.sync([rec(1, pending=pending, date_="2026-11-01")])
    return e


def row(e):
    return e.store.get_invoice(e.store.list_invoices(True)[0]["id"])


def owed(e):
    return owed_and_records(row(e))[0] / 100


def match(e, rupees, key="1"):
    cid = e.store.insert_credit({"txn_date": (ist_today() - timedelta(days=2)).isoformat(), "amount_paise": rupees * 100, "dedupe_key": key})
    return cid, reconcile.assign_manually(e.store, cid, [{"invoice_id": row(e)["id"], "paise": rupees * 100}], "owner")["id"]


def by_hand(e, rupees, kind="payment"):
    body = {"kind": kind, "date": (ist_today() - timedelta(days=2)).isoformat(), "amount": rupees}
    assert e.c.post(f"/v1/invoices/{row(e)['id']}/adjustments", json=body, headers=e.h).status_code == 200


@pytest.mark.parametrize("tally_first", [True, False])
def test_typed_seen_in_tally_and_matched_from_the_bank_is_one_payment(tmp_path, tally_first):
    e = bill(tmp_path)
    by_hand(e, 40000)
    if tally_first:
        e.sync([rec(1, pending=60000, date_="2026-11-01")])
    match(e, 40000)
    e.sync([rec(1, pending=60000, date_="2026-11-01")])
    assert owed(e) == 60000


def test_tds_typed_by_hand_is_not_mistaken_for_the_bank_receipt(tmp_path):
    e = bill(tmp_path)
    by_hand(e, 10000, "tds")
    match(e, 40000)
    assert owed(e) == 50000


def test_undoing_a_match_tally_has_posted_keeps_a_dated_record(tmp_path):
    e = bill(tmp_path)
    cid, mid = match(e, 40000)
    e.sync([rec(1, pending=75000, date_="2026-11-01")])
    reconcile.unconfirm(e.store, mid, "owner")
    assert owed(e) == 75000 and [(a["source"], a["paise"]) for a in row(e)["adjustments"]] == [("tally", 25_000_00)]
    reconcile.assign_manually(e.store, cid, [{"invoice_id": row(e)["id"], "paise": 40_000_00}], "owner")
    assert owed(e) == 60000
    reconcile.unconfirm(e.store, next(m for m in e.store.matches_for_credit(cid) if m["status"] == "confirmed")["id"], "owner")
    assert owed(e) == 75000 and sum(a["paise"] for a in row(e)["adjustments"]) == 25_000_00           # not recorded a second time


def test_a_match_booked_by_the_hotfix_can_be_undone_here(tmp_path):
    """A database upgraded from main has receipts_json but no payment records."""
    e = bill(tmp_path, pending=60000)
    cid, mid = match(e, 40000)
    e.store.db.execute("DELETE FROM adjustments")
    reconcile.unconfirm(e.store, mid, "owner")
    assert owed(e) == 60000
    reconcile.assign_manually(e.store, cid, [{"invoice_id": row(e)["id"], "paise": 40_000_00}], "owner")
    assert owed(e) == 60000
