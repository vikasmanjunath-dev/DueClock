"""Erasing a buyer stays done: the next accounting sync must not bring the name, mobile or email back, and copies waiting elsewhere are cleared."""
import json

from dueclock.core import ingest, privacy
from tests.core.test_reminders import Env


def _payload(**kw):
    rec = {"invoice_number": "INV/77", "invoice_date": "2026-09-01", "buyer_name": "Ramesh Traders", "buyer_gstin": None,
           "buyer_mobile": "9876543210", "buyer_email": "ramesh@example.test", "amount": 500.0, "pending_amount": 500.0, "guid": "g-77"}
    rec.update(kw)
    return {"connector_version": "t", "records": [rec]}


def _setup(tmp_path):
    e = Env(tmp_path)
    ingest.ingest_sync(e.store, _payload())
    inv = e.store.db.one("SELECT id, buyer_id FROM invoices WHERE tenant_id = ? AND tally_guid = 'g-77'", (e.tid,))
    return e, inv["id"], inv["buyer_id"]


def _names_and_contacts(e):
    return json.dumps(e.store.list_buyer_contacts()) + json.dumps([e.store.get_buyer(r["id"])["name"] for r in e.store.db.query("SELECT id FROM buyers WHERE tenant_id = ?", (e.tid,))])


def test_the_next_sync_does_not_bring_an_erased_buyer_back(tmp_path):
    e, iid, bid = _setup(tmp_path)
    privacy.erase_buyer(e.store, bid, "owner")
    ingest.ingest_sync(e.store, _payload(pending_amount=200.0))
    ingest.ingest_sync(e.store, _payload(invoice_number="INV/78", guid="g-78"))
    held = _names_and_contacts(e)
    assert "Ramesh" not in held and "9876543210" not in held and "ramesh@example.test" not in held, held
    row = e.store.db.one("SELECT buyer_id, outstanding_paise FROM invoices WHERE tenant_id = ? AND id = ?", (e.tid, iid))
    assert row["buyer_id"] == bid and row["outstanding_paise"] == 20000          # the books still move


def test_erasing_twice_keeps_the_marker(tmp_path):
    e, _, bid = _setup(tmp_path)
    privacy.erase_buyer(e.store, bid, "owner")
    privacy.erase_buyer(e.store, bid, "owner")
    ingest.ingest_sync(e.store, _payload(pending_amount=100.0))
    assert "Ramesh" not in _names_and_contacts(e)


def test_queued_webhooks_and_the_buyers_request_note_are_cleared(tmp_path):
    e, iid, bid = _setup(tmp_path)
    e.store.set_flag("webhooks", "on")
    e.store.add_webhook_endpoint("https://hook.example/x", ["*"])
    ingest.ingest_sync(e.store, _payload(pending_amount=400.0))
    e.store.add_privacy_request(bid, "erasure", "I am Ramesh, call 9876543210")
    privacy.erase_buyer(e.store, bid, "owner")
    rows = e.store.db.query("SELECT payload FROM webhook_outbox WHERE tenant_id = ?", (e.tid,))
    assert rows and all("Ramesh" not in r["payload"] for r in rows), rows
    notes = e.store.db.query("SELECT note FROM privacy_requests WHERE tenant_id = ?", (e.tid,))
    assert notes and all(not r["note"] for r in notes), notes
