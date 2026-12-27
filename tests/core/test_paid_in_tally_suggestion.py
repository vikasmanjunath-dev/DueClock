"""Tally shows a bill fully paid: the bank credit is offered against that bill, not only against another open one."""
from dueclock.core import reconcile
from dueclock.core.ingest import ingest_sync
from tests.core.test_receipt_counted_once import Bill


def two_bills(tmp_path, first_pending=0):
    b = Bill(tmp_path)

    def sync(*pending):
        ingest_sync(b.store, {"records": [dict(guid=f"g{n}", invoice_number=f"INV/{n}", invoice_date="2026-09-10", delivery_date="2026-09-10",
                                               buyer_name="Zenith Tooling", amount=100000, pending_amount=p) for n, p in enumerate(pending, 1)]})
    sync(100000, 100000)
    return b, sync


def credit(b, rupees):
    cid = b.credit(rupees)
    b.store.update_credit(cid, payer_name="Zenith Tooling")
    return cid


def numbers(b, m):
    return [b.store.get_invoice(a["invoice_id"])["invoice_number"] for a in m["allocations"]]


def owed(b):
    return sorted((i["outstanding_paise"] - i["unposted_paise"]) / 100 for i in b.store.list_invoices(True))


def test_the_paid_bill_is_suggested_first_and_confirming_it_deducts_nothing(tmp_path):
    b, sync = two_bills(tmp_path)
    sync(0, 100000)
    c = credit(b, 100000)
    out = reconcile.suggest_for_credit(b.store, c, auto_confirm_at=0.1)
    assert numbers(b, out[0]) == ["INV/1"] and "ALREADY_IN_TALLY" in out[0]["reasons"]
    assert all(m["status"] == "suggested" for m in out)
    reconcile.confirm(b.store, out[0]["id"], "owner")
    assert owed(b) == [0, 100000]


def test_with_tds_the_suggestion_still_means_already_in_tally(tmp_path):
    b, sync = two_bills(tmp_path)
    sync(0, 100000)
    out = reconcile.suggest_for_credit(b.store, credit(b, 98000))
    assert numbers(b, out[0]) == ["INV/1"]
    reconcile.confirm(b.store, out[0]["id"], "owner")
    assert owed(b) == [0, 100000]


def test_a_suggestion_made_before_the_sync_is_warned_about(tmp_path):
    b, sync = two_bills(tmp_path)
    c = b.credit(100000)
    other = b.store.add_match(c, "suggested", 0.9, "rules", [], [{"invoice_id": sorted(b.store.list_invoices(True), key=lambda i: i["invoice_number"])[1]["id"], "paise": 10_000_000}])
    sync(0, 100000)
    seen = b.client.get(f"/v1/credits/{c}", headers={"X-Api-Key": b.key}).json()["matches"]
    assert [m["also_in_tally_on"] for m in seen if m["id"] == other] == [["INV/1"]]
    b.client.post("/app/login", data={"key": b.key})
    assert "also shows this amount already received on INV/1" in b.client.get("/app/payments").text
