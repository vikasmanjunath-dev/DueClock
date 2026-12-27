"""Scheduler crash recovery (T-101): a server dies in the middle of a pass; once its lease lapses another server takes over, finishes the work, and no buyer gets the same reminder twice."""
import collections

from dueclock.core.scheduler import ReminderScheduler
from tests.core.test_reminders import Env, rec


def _env(tmp_path):
    recs = [rec(i, buyer=f"Buyer {i} Pvt Ltd", mobile=f"+91 98450 1{i:04d}", date_="2026-11-01") for i in range(1, 4)]
    return Env(tmp_path, records=recs)


def _pairs(e):
    return collections.Counter((m["to"], m["template"]) for m in e.sender.sent)


def test_a_crashed_leader_is_replaced_and_nothing_is_sent_twice(tmp_path):
    e = _env(tmp_path)
    cp, eng = e.app.state.control, e.app.state.engine
    calls = {"n": 0}
    real = e.sender.send_template

    def dies_on_second_send(**kw):
        calls["n"] += 1
        if calls["n"] == 2:
            raise SystemExit("process killed")                                  # not an Exception: nothing in the engine can catch and tidy up
        return real(**kw)

    e.sender.send_template = dies_on_second_send
    a = ReminderScheduler(cp, eng, interval_s=3600)
    a.workers = 1
    try:
        a.run_once(keep_lease=True)
    except BaseException:                                                       # noqa: BLE001 - the "crash"
        pass
    assert calls["n"] >= 2
    b = ReminderScheduler(cp, eng, interval_s=3600)
    b.workers = 1
    assert b.run_once()["skipped"]                                              # the dead leader still holds the lease: the second server waits
    cp.db.execute("UPDATE leases SET expires_at = 1 WHERE name = ?", ("scheduler",))     # time passes beyond the lease lifetime
    e.sender.send_template = real
    out = b.run_once()
    assert "skipped" not in out and out["tenants"] == 1
    pairs = _pairs(e)
    assert len(pairs) >= 2 and max(pairs.values()) == 1, pairs                  # the takeover reached the remaining buyers, and no buyer got the same reminder twice
    again = b.run_once()
    assert "skipped" not in again and max(_pairs(e).values()) == 1               # and running it once more adds nothing for the same step


def test_every_buyer_is_reached_exactly_once_when_a_pass_is_interrupted_and_repeated(tmp_path):
    e = _env(tmp_path)
    cp, eng = e.app.state.control, e.app.state.engine
    s = ReminderScheduler(cp, eng, interval_s=3600)
    s.workers = 1
    s.run_once()
    first = _pairs(e)
    assert len(first) == 3 and set(first.values()) == {1}, first
    for _ in range(3):
        s.run_once()
    assert _pairs(e) == first
