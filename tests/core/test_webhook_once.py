"""D09: passes running at the same moment send each delivery once."""
import threading
import time

import httpx

from dueclock.core import webhooks as W
from tests.core.test_reminders import Env, at, rec

PUBLIC = lambda host: ["93.184.216.34"]


def test_two_passes_at_once_send_each_row_once(tmp_path):
    e = Env(tmp_path, records=[])
    assert e.c.post("/v1/webhook-endpoints", json={"url": "https://93.184.216.34/h", "events": ["invoice.created"]}, headers=e.h).status_code == 200
    e.sync([rec(n) for n in range(11, 17)])
    got, gate = [], threading.Barrier(2)

    def handle(request):
        time.sleep(0.02)
        got.append(request.headers["X-DueClock-Delivery"])
        return httpx.Response(200)
    now = at(2027, 1, 12)

    def pass_():
        gate.wait()
        W.deliver_due(e.store, now, httpx.Client(transport=httpx.MockTransport(handle)), PUBLIC)
    ts = [threading.Thread(target=pass_) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(got) == len(set(got)) >= 6, got


def test_a_claim_lapses_if_the_sender_dies(tmp_path):
    e = Env(tmp_path, records=[])
    e.c.post("/v1/webhook-endpoints", json={"url": "https://93.184.216.34/h", "events": ["invoice.created"]}, headers=e.h)
    e.sync([rec(11)])
    later = lambda m: f"2099-01-01T00:{m:02d}:00+00:00"
    row = e.store.due_webhooks(later(0))[0]
    assert e.store.claim_webhook(row, later(5)) and not e.store.claim_webhook(row, later(5))
    assert e.store.due_webhooks(later(1)) == [] and len(e.store.due_webhooks(later(6))) == 1
