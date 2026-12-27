"""A receipt that reaches Tally and is also matched from the bank statement comes off the balance once, never twice."""
from datetime import datetime, timedelta, timezone

from dueclock.core import reconcile
from dueclock.core.ingest import ingest_sync
from tests.core.test_hotfix_security import make

TODAY = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()


class Bill:
    """One bill of Rs 1,00,000."""

    def __init__(self, tmp_path, pending=100000):
        app, cp, tid, key, c = make(tmp_path)
        self.store = cp.store_for(cp.authenticate(key))
        self.client, self.key = c, key
        self.n = 0
        self.sync(pending)

    def sync(self, pending, amount=100000):
        ingest_sync(self.store, {"records": [dict(guid="g1", invoice_number="INV/1", invoice_date="2026-09-10", delivery_date="2026-09-10",
                                                  buyer_name="Zenith Tooling", amount=amount, pending_amount=pending)]})

    @property
    def inv(self):
        return self.store.list_invoices(True)[0]

    def owed(self):
        return (self.inv["outstanding_paise"] - (self.inv["unposted_paise"] or 0)) / 100

    def credit(self, rupees, days_ago=2):
        self.n += 1
        return self.store.insert_credit({"txn_date": (TODAY - timedelta(days=days_ago)).isoformat(), "amount_paise": rupees * 100, "dedupe_key": str(self.n)})

    def assign(self, credit_id, rupees):
        return reconcile.assign_manually(self.store, credit_id, [{"invoice_id": self.inv["id"], "paise": rupees * 100}], "owner")["id"]

    def undo(self, match_id):
        reconcile.unconfirm(self.store, match_id, "owner")


def test_tally_first_then_the_bank_statement(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    b.sync(60000)
    c = b.credit(40000)
    m = b.assign(c, 40000)
    assert b.owed() == 60000
    b.sync(60000)
    assert b.owed() == 60000
    b.undo(m)
    assert b.owed() == 60000
    b.assign(c, 40000)
    assert b.owed() == 60000


def test_a_confirmed_suggestion_is_recognised_too(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    c = b.credit(40000)
    mid = b.store.add_match(c, "suggested", 0.9, "rules", [], [{"invoice_id": b.inv["id"], "paise": 4_000_000}])
    reconcile.confirm(b.store, mid, "owner")
    assert b.owed() == 60000


def test_the_receipt_may_be_more_than_what_is_left(tmp_path):
    b = Bill(tmp_path)
    b.sync(40000)
    b.assign(b.credit(60000), 60000)
    assert b.owed() == 40000


def test_two_tally_receipts_paid_by_one_transfer(tmp_path):
    b = Bill(tmp_path)
    b.sync(75000)
    b.sync(60000)
    b.assign(b.credit(40000), 40000)
    assert b.owed() == 60000


def test_a_bill_already_part_paid_when_first_synced(tmp_path):
    b = Bill(tmp_path, pending=60000)
    b.assign(b.credit(40000), 40000)
    assert b.owed() == 60000


def test_each_tally_receipt_stands_for_one_credit_only(tmp_path):
    b = Bill(tmp_path)
    b.sync(75000)
    b.assign(b.credit(25000), 25000)
    b.assign(b.credit(25000), 25000)
    assert b.owed() == 50000


def test_a_new_payment_is_not_swallowed(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    b.assign(b.credit(25000), 25000)                       # a different amount
    assert b.owed() == 35000
    b.assign(b.credit(40000, days_ago=-1), 35000)          # arrived after Tally showed the receipt
    assert b.owed() == 0


def test_a_price_reduction_is_not_a_receipt(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000, amount=60000)
    b.assign(b.credit(40000), 40000)
    assert b.owed() == 20000


def test_a_receipt_deleted_in_tally_stands_for_nothing(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    b.sync(100000)
    b.assign(b.credit(40000), 40000)
    assert b.owed() == 60000


def test_bank_first_then_tally_then_undo_and_match_again(tmp_path):
    b = Bill(tmp_path)
    c = b.credit(40000)
    m = b.assign(c, 40000)
    b.sync(60000)
    b.sync(60000)
    assert b.owed() == 60000
    b.undo(m)
    assert b.owed() == 60000
    b.assign(c, 40000)
    assert b.owed() == 60000


def test_part_posted_in_tally_then_undo_and_match_again(tmp_path):
    b = Bill(tmp_path)
    c = b.credit(40000)
    m = b.assign(c, 40000)
    b.sync(75000)
    assert b.owed() == 60000
    b.undo(m)
    assert b.owed() == 75000
    b.assign(c, 40000)
    assert b.owed() == 60000


def test_undo_does_not_take_away_another_payment(tmp_path):
    b = Bill(tmp_path)
    m = b.assign(b.credit(40000), 40000)
    b.sync(60000)
    b.assign(b.credit(20000), 20000)
    b.undo(m)
    assert b.owed() == 40000


def test_a_match_confirmed_before_this_change_can_still_be_undone(tmp_path):
    b = Bill(tmp_path)
    m = b.assign(b.credit(40000), 40000)
    b.store.db.execute("UPDATE invoices SET receipts_json = NULL")
    b.undo(m)
    assert b.owed() == 100000
