"""B-122: a ledger renamed in Tally, or a stopped number moved to another record, must not forget the STOP."""
from dueclock.core.ingest import ingest_sync
from tests.core.test_hotfix_security import make


def rec(n, buyer, mobile=None):
    return dict(guid=f"g{n}", invoice_number=f"INV/{n}", invoice_date="2026-09-10", delivery_date="2026-09-10", buyer_name=buyer,
                buyer_mobile=mobile, amount=1000, pending_amount=1000)


def setup(tmp_path, *records):
    app, cp, tid, key, c = make(tmp_path)
    store = cp.store_for(cp.authenticate(key))
    ingest_sync(store, {"records": list(records)})

    def buyer(name):
        return next(store.get_buyer(i["buyer_id"]) for i in store.list_invoices(True) if i["buyer_name"] == name)

    return store, buyer


def test_a_renamed_ledger_does_not_forget_the_stop(tmp_path):
    store, buyer = setup(tmp_path, rec(1, "Apex Auto", "+91 90000 00001"))
    store.opt_out(buyer("Apex Auto")["id"], "2026-12-01T10:00:00+00:00")
    ingest_sync(store, {"records": [rec(1, "Apex Automotive Pvt Ltd", "090000-00001")]})
    new = buyer("Apex Automotive Pvt Ltd")
    assert new["opted_out_at"] == "2026-12-01T10:00:00+00:00"
    store.set_opt_in(new["id"], "they asked to start again")
    ingest_sync(store, {"records": [rec(1, "Apex Automotive Pvt Ltd", "090000-00001")]})
    assert not buyer("Apex Automotive Pvt Ltd")["opted_out_at"]                      # a fresh yes is not undone by the next sync


def test_a_stopped_number_that_reaches_an_older_record_stops_it(tmp_path):
    store, buyer = setup(tmp_path, rec(1, "Apex Auto", "9000000001"), rec(2, "Zenith Tooling"), rec(3, "Kaveri", "9886054321"))
    store.opt_out(buyer("Apex Auto")["id"])
    ingest_sync(store, {"records": [rec(2, "Zenith Tooling", "9000000001")]})
    assert buyer("Zenith Tooling")["opted_out_at"] and not buyer("Kaveri")["opted_out_at"]
