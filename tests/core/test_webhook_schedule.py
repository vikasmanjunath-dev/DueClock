"""Webhook retry schedule end to end with a fake clock (T-102): an endpoint that always fails is tried exactly MAX_ATTEMPTS times, each at the documented delay after the previous one,
then the delivery is dead and nothing more is sent; a success on any attempt stops the retries."""
from datetime import datetime, timedelta, timezone

import httpx

from dueclock.core import webhooks as W
from tests.core.test_webhooks_api import PUBLIC, Recv, mk, run


def _store(tmp_path):
    app, c, h, key = mk(tmp_path)
    store = app.state.control.store_for(app.state.control.authenticate(key))
    store.add_webhook_endpoint("https://hooks.example.com/dc", ["*"])
    store.emit("webhook.test", {})
    return store


def test_the_full_schedule_then_dead(tmp_path):
    store = _store(tmp_path)
    recv = Recv([500] * 20)
    now, times = datetime(2027, 1, 20, tzinfo=timezone.utc), []
    for attempt in range(1, W.MAX_ATTEMPTS + 1):
        before = len(recv.calls)
        run(store, recv, now)
        assert len(recv.calls) == before + 1, f"attempt {attempt} was not made"
        times.append(now)
        row = store.list_webhook_deliveries()[0]
        if attempt < W.MAX_ATTEMPTS:
            assert row["status"] == "pending" and row["attempts"] == attempt
            wait = timedelta(minutes=W.BACKOFF_MIN[attempt - 1])
            assert row["next_attempt_at"] == (now + wait).isoformat(timespec="seconds")
            run(store, recv, now + wait - timedelta(seconds=1))                          # one second early: nothing is sent
            assert len(recv.calls) == before + 1
            now = now + wait
    row = store.list_webhook_deliveries()[0]
    assert row["status"] == "dead" and row["attempts"] == W.MAX_ATTEMPTS
    seen = len(recv.calls)
    run(store, recv, now + timedelta(days=30))
    assert len(recv.calls) == seen                                                          # dead stays dead
    assert times[-1] - times[0] == sum((timedelta(minutes=m) for m in W.BACKOFF_MIN), timedelta())


def test_a_success_on_the_third_try_stops_the_retries(tmp_path):
    store = _store(tmp_path)
    recv = Recv([500, 502, 200])
    now = datetime(2027, 1, 20, tzinfo=timezone.utc)
    for k in range(3):
        run(store, recv, now)
        now += timedelta(minutes=W.BACKOFF_MIN[k] + 1)
    row = store.list_webhook_deliveries()[0]
    assert row["status"] in ("sent", "delivered", "done") and len(recv.calls) == 3
    run(store, recv, now + timedelta(days=2))
    assert len(recv.calls) == 3
