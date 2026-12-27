"""A balance moves in Tally for more reasons than payment: a bill is re-priced, or a receipt is deleted. Only money actually received counts as paid (B-126, B-127)."""
from dueclock.core.evaluation import evaluate_row
from dueclock.core.rates import RateTable
from tests.core.test_reminders import Env, rec

OLD = "2026-09-10"


def bill(amount, pending):
    return rec(1, amount=amount, pending=pending, date_=OLD)


def facts(e):
    clock = evaluate_row(e.store.list_invoices(True)[0], e.store.get_supplier(), e.now.date(), RateTable.default())
    return clock.interest, [(a["kind"], a["paise"]) for a in e.store.export_rows(False)["adjustments"]]


def fresh(tmp_path, amount=100_000):
    return Env(tmp_path, records=[bill(amount, amount)])


def test_a_bill_priced_down_is_not_a_payment(tmp_path):
    e = fresh(tmp_path)
    e.sync([bill(50_000, 50_000)])
    interest, entries = facts(e)
    assert entries == []
    assert interest == facts(fresh(tmp_path / "other", 50_000))[0]


def test_priced_down_and_part_paid_counts_only_the_money(tmp_path):
    e = fresh(tmp_path)
    e.sync([bill(50_000, 20_000)])
    assert facts(e)[1] == [("payment", 30_000_00)]


def test_a_receipt_deleted_in_tally_is_no_longer_counted(tmp_path):
    e = fresh(tmp_path)
    before = facts(e)
    e.sync([bill(100_000, 0)])
    e.sync([bill(100_000, 100_000)])
    assert facts(e) == before and before[0] > 0


def test_a_receipt_partly_reversed_keeps_the_rest(tmp_path):
    e = fresh(tmp_path)
    e.sync([bill(100_000, 60_000)])
    e.sync([bill(100_000, 10_000)])
    e.sync([bill(100_000, 30_000)])
    assert sum(p for _, p in facts(e)[1]) == 70_000_00


def test_a_bank_match_survives_a_bill_being_priced_down(tmp_path):
    from dueclock.core import reconcile as R
    e = fresh(tmp_path)
    e.c.post("/v1/credits/import", json={"format": "csv", "text": "Date,Narration,Debit,Credit\n10/01/2027,NEFT ZENITH INV/1,,30000.00\n"}, headers=e.h)
    credit, iid = e.store.list_credits()[0], e.store.list_invoices(True)[0]["id"]
    R.assign_manually(e.store, credit["id"], [{"invoice_id": iid, "paise": 30_000_00}], "owner")
    e.sync([bill(80_000, 80_000)])
    assert int(e.store.get_invoice(iid)["unposted_paise"]) == 30_000_00          # Tally has not posted the money yet
