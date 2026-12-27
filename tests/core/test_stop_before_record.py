"""A STOP from a number that is on no buyer record is kept (as a keyed hash), so a record that later gains the number starts stopped."""
import hashlib
import hmac
import json

from dueclock.core.ingest import ingest_sync
from tests.core.test_hotfix_security import make
from tests.core.test_stop_follows_number import rec


def stop(client, number, quoted=None):
    msg = {"from": number, "type": "text", "text": {"body": "STOP"}}
    if quoted:
        msg["context"] = {"id": quoted}
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": [msg]}}]}]}).encode()
    sig = "sha256=" + hmac.new(b"s", body, hashlib.sha256).hexdigest()
    assert client.post("/v1/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sig}).status_code == 200


def buyers(store):
    return {r["name"]: r for r in store.db.query("SELECT * FROM buyers WHERE tenant_id = ?", (store.tid,))}


def test_a_record_that_later_gains_the_number_starts_stopped(tmp_path):
    app, cp, tid, key, c = make(tmp_path)
    store = cp.store_for(cp.authenticate(key))
    ingest_sync(store, {"records": [rec(2, "Zenith Tooling")]})
    stop(c, "919000000001")
    ingest_sync(store, {"records": [rec(1, "Apex Auto", "+91 90000 00001"), rec(2, "Zenith Tooling", "9000000001"), rec(3, "Kaveri", "9886054321")]})
    now = buyers(store)
    assert now["Apex Auto"]["opted_out_at"] and now["Zenith Tooling"]["opted_out_at"] and not now["Kaveri"]["opted_out_at"]
    kept = store.db.query("SELECT * FROM stopped_numbers")
    assert "9000000001" not in json.dumps([dict(r) for r in kept])
    store.set_opt_in(now["Apex Auto"]["id"], "they asked to start again")
    ingest_sync(store, {"records": [rec(4, "Apex Unit 2", "9000000001")]})
    after = buyers(store)
    assert not after["Apex Auto"]["opted_out_at"]
    assert after["Apex Unit 2"]["opted_out_at"]        # still carried from the other record that holds the number and has not said yes again


def test_a_quoted_stop_stays_with_the_business_that_was_replied_to(tmp_path):
    app, cp, tid, key, c = make(tmp_path)
    other, other_key = cp.create_tenant("Other")
    cp.index_message("wamid.1", tid)
    stop(c, "919000000001", quoted="wamid.1")
    for k, expected in ((key, True), (other_key, False)):
        store = cp.store_for(cp.authenticate(k))
        ingest_sync(store, {"records": [rec(1, "Apex Auto", "9000000001")]})
        assert bool(buyers(store)["Apex Auto"]["opted_out_at"]) is expected
