"""Double-send property (T-105, KR3.3): however many engines run at the same moment on the same book, no buyer receives the same reminder twice."""
import collections
import threading

import pytest

from tests.core.test_reminders import Env, rec


def _book(seed):
    n_buyers = 2 + seed % 4
    recs, k = [], 0
    for b in range(n_buyers):
        for j in range(1 + (seed + b) % 3):                             # 1-3 invoices per buyer, so the per-buyer daily cap is exercised too
            k += 1
            recs.append(rec(k, buyer=f"Buyer {b} Pvt Ltd", mobile=f"+91 98450 1{b:04d}", date_=f"2026-1{(seed + k) % 2}-0{1 + (seed * 3 + k) % 8}"))
    return recs


@pytest.mark.parametrize("seed", range(12))
def test_concurrent_engine_runs_never_send_the_same_reminder_twice(tmp_path, seed):
    e = Env(tmp_path, records=_book(seed))
    store, eng = e.store, e.app.state.engine
    threads_n = 2 + seed % 4
    barrier = threading.Barrier(threads_n)
    errors = []

    def go():
        try:
            barrier.wait(timeout=10)
            eng.run(store)
        except Exception as ex:                                          # noqa: BLE001
            errors.append(repr(ex))

    ts = [threading.Thread(target=go) for _ in range(threads_n)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert errors == [], errors
    sent = collections.Counter((m["to"], m["template"], tuple(m["vars"]), m["button"]) for m in e.sender.sent)
    per_phone = collections.Counter(m["to"] for m in e.sender.sent)                  # G2: overlapping runs must not each pick a different bill of one buyer
    assert max(per_phone.values()) == 1, per_phone
    assert sent and max(sent.values()) == 1, sent.most_common(3)
    events = store.db.query("SELECT invoice_id, step FROM reminder_events WHERE tenant_id = ? AND status <> 'FAILED'", (store.tid,)) if hasattr(store, "db") else []
    pairs = collections.Counter((r["invoice_id"], r["step"]) for r in events)
    assert not pairs or max(pairs.values()) == 1, pairs


def test_a_pass_that_overlaps_another_steps_aside(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10"), rec(2, buyer="Apex", mobile="+91 90000 00001", date_="2026-09-11")])
    store, eng = e.store, e.app.state.engine
    real, inside, release = eng._run, threading.Event(), threading.Event()

    def slow(*a, **k):
        inside.set()
        release.wait(10)
        return real(*a, **k)

    eng._run = slow
    first = threading.Thread(target=eng.run, args=(store,))
    first.start()
    assert inside.wait(10)
    eng._run = real
    assert eng.run(store).status == "busy" and not e.sender.sent
    release.set()
    first.join(60)
    assert len(e.sender.sent) == 2 and eng.run(store).status == "ok"          # and the lock is given back
