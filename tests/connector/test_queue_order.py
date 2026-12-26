"""D08: figures reach the server in the order they were read; old amounts never overwrite new ones."""
from datetime import timedelta

import httpx

from dueclock.connector.config import ConnectorConfig
from dueclock.connector.local_store import LocalStore
from dueclock.connector.uploader import Uploader
from tests.connector.test_conn_store_uploader import KEY, T0


def bill(pending, number="I1"):
    return {"connector_version": "0.1.0", "records": [{"guid": "g-" + number, "invoice_number": number, "pending_amount": pending}]}


def uploader(store, answers):
    sent = []

    def handle(request):
        code = answers.pop(0) if answers else 200
        if code == 200:
            sent.append(httpx.Response(200, content=request.content).json()["records"][0]["pending_amount"])
        return httpx.Response(code, json={"errors": []})
    cfg = ConnectorConfig(cloud_url="https://api.example", api_key=KEY)
    return Uploader(cfg, store, httpx.Client(transport=httpx.MockTransport(handle))), sent


def test_a_newer_batch_waits_behind_a_failed_older_one():
    s = LocalStore(":memory:")
    s.enqueue(bill(100), T0)
    up, sent = uploader(s, [503])
    up.flush(T0)
    s.enqueue(bill(0), T0 + timedelta(seconds=1))                  # paid since
    up.flush(T0 + timedelta(seconds=2))
    assert sent == []                                              # the older one is still backing off, so nothing goes
    up.flush(T0 + timedelta(days=1))
    assert sent == [100, 0]


def test_split_halves_keep_their_place():
    s = LocalStore(":memory:")
    big = {"connector_version": "0.1.0", "records": bill(100, "A")["records"] + bill(100, "B")["records"]}
    s.enqueue(big, T0)
    s.enqueue(bill(0, "A"), T0 + timedelta(seconds=1))
    up, sent = uploader(s, [413])
    up.flush(T0 + timedelta(seconds=2))
    up.flush(T0 + timedelta(seconds=3))
    assert sent == [100, 100, 0]


def test_requeued_dead_batches_carry_the_latest_figures():
    s = LocalStore(":memory:")
    s.enqueue(bill(100), T0)
    up, sent = uploader(s, [400])
    up.flush(T0)
    assert s.queue_stats()["dead"] == 1
    s.save_snapshot("Acme", {"g-I1": {"record": bill(0)["records"][0], "hash": "h", "pending": 0.0}})
    assert s.requeue_dead(T0, key_of=lambda r: r.get("guid")) == 1
    up.flush(T0 + timedelta(seconds=1))
    assert sent == [0]
