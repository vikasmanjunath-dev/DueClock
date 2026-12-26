"""Erasing a buyer also scrubs queued webhook events (T-182): the general sweep runs without an endpoint, so its outbox is empty."""
from dueclock.core.privacy import erase_buyer
from tests.core.test_reminders import Env, rec


def test_queued_events_lose_the_name_and_the_buyers_words(tmp_path):
    e = Env(tmp_path)
    e.store.add_webhook_endpoint("https://hooks.example.com/x", [])
    e.sync([rec(2)])
    inv = e.invoices()["INV/1"]
    e.store.emit("buyer.dispute", {"invoice_id": inv["id"], "buyer": "Zenith  Tooling", "note": "call Ravi on 98450 12345"})
    dump = lambda: " ".join(r["payload"] for r in e.store.db.query("SELECT payload FROM webhook_outbox WHERE tenant_id = ?", (e.tid,)))
    assert "Zenith" in dump() and "Ravi" in dump()                               # positive control
    erase_buyer(e.store, inv["buyer_id"], "test")
    e.sync([rec(2, pending=10)])                                                 # the next sync still carries the old name
    assert "Zenith" not in dump() and "Ravi" not in dump() and "98450" not in dump()
