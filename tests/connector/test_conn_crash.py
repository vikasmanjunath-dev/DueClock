"""The connector process can die between the server accepting a batch and the queue recording it (T-173), and the server can be down for a while (T-174)."""
from datetime import timedelta

import httpx

from dueclock.connector.local_store import LocalStore
from tests.connector.test_conn_store_uploader import T0, Scripted, payload, uploader


def test_a_batch_accepted_but_not_recorded_is_sent_again_unchanged(tmp_path):
    path = str(tmp_path / "s.db")
    store = LocalStore(path)
    bid = store.enqueue(payload(), T0)

    class DiesAfterAccept(LocalStore):
        def mark_sent(self, batch_id):
            raise KeyboardInterrupt                                      # the process stops here
    u, _ = uploader(Scripted(httpx.Response(200, json={})), DiesAfterAccept(path))
    try:
        u.flush(T0)
    except KeyboardInterrupt:
        pass
    again = LocalStore(path)
    due = again.due_batches(T0)
    assert [b["id"] for b in due] == [bid] and due[0]["payload"] == store.due_batches(T0)[0]["payload"]   # the server upserts by guid, so a repeat is safe


def test_while_the_server_is_down_the_batch_waits_and_goes_when_it_is_back():
    store = LocalStore(":memory:")
    store.enqueue(payload(), T0)
    u, _ = uploader(Scripted(httpx.ConnectError("down"), httpx.Response(503), httpx.Response(200, json={})), store)
    assert u.flush(T0).retried == 1 and u.flush(T0).sent == 0 and store.queue_stats()["pending"] == 1    # not yet due: no hammering
    assert u.flush(T0 + timedelta(hours=1)).retried == 1
    assert u.flush(T0 + timedelta(days=1)).sent == 1 and store.queue_stats()["pending"] == 0
