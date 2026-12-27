"""Bills synced before receipts were tracked (no receipts_json): what Tally already shows is still recognised."""
from tests.core.test_receipt_counted_once import Bill


def forget(b):
    """The row as the previous release left it."""
    b.store.db.execute("UPDATE invoices SET receipts_json = NULL")


def test_a_receipt_synced_before_the_change_is_recognised(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    forget(b)
    b.assign(b.credit(40000, days_ago=0), 40000)
    assert b.owed() == 60000


def test_it_survives_the_next_sync_too(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    forget(b)
    b.sync(50000)
    b.assign(b.credit(40000, days_ago=0), 40000)
    assert b.owed() == 50000


def test_a_credit_dated_after_the_bill_last_changed_is_new_money(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    forget(b)
    b.assign(b.credit(40000, days_ago=-1), 40000)
    assert b.owed() == 20000


def test_money_an_old_match_put_in_tally_is_not_free_and_is_remembered(tmp_path):
    b = Bill(tmp_path)
    c = b.credit(40000, days_ago=0)
    m = b.assign(c, 40000)
    b.sync(60000)
    forget(b)
    assert b.store.unclaimed_receipts(b.inv["id"]) == 0
    b.undo(m)
    b.assign(c, 40000)
    assert b.owed() == 60000
