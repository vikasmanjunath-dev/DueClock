"""T-176, T-189..T-192: replayed or reordered receipts, overlapping passes, crashes, locks, clock steps and a lost lease."""
import sqlite3

import pytest

from dueclock.core.messaging import MockSender, SendResult
from dueclock.core.scheduler import ReminderScheduler
from tests.core.test_reminders import Env, rec, sig, status_payload


class Flaky(MockSender):
    """Fails retryably while ``down``; ``during`` runs once inside the next successful send."""
    down, during = False, None

    def send_template(self, **kw):
        if self.down:
            return SendResult(ok=False, retryable=True, error="503")
        hook, self.during = self.during, None
        if hook:
            hook()
        return super().send_template(**kw)


def post(e, mid, status):
    b = status_payload(mid, status, [{"code": 131026, "title": "undeliverable"}] if status == "failed" else None)
    return e.c.post("/v1/webhooks/whatsapp", content=b, headers=sig(b)).json()


@pytest.mark.parametrize("late", ["sent", "delivered", "read"])
def test_late_receipt_does_not_undo_a_failure(tmp_path, late):
    e = Env(tmp_path)
    e.run()
    mid = e.events()[0]["provider_message_id"]
    post(e, mid, "failed")
    assert post(e, mid, late) == {"updated": 0}
    assert e.events()[0]["status"] == "failed"


def waiting_for_retry(tmp_path):
    s = Flaky()
    e = Env(tmp_path, sender=s)
    s.down = True
    e.run()
    assert e.events()[0]["status"] == "retry"
    s.down = False
    e.now = e.now.replace(hour=8)
    return e, s


def test_overlapping_passes_send_a_retry_once(tmp_path):
    e, s = waiting_for_retry(tmp_path)
    s.during = e.run
    e.run()
    assert len(s.sent) == 1 and e.events()[0]["status"] == "sent"


def test_paused_invoice_holds_its_retry(tmp_path):
    e, s = waiting_for_retry(tmp_path)
    e.store.db.execute("UPDATE invoices SET paused = 1")
    e.run()
    assert not s.sent and e.events()[0]["status"] == "retry"
    e.store.db.execute("UPDATE invoices SET paused = 0")
    e.run()
    assert len(s.sent) == 1


def test_crash_between_claim_and_send_never_double_sends(tmp_path):
    s = Flaky()
    e = Env(tmp_path, sender=s)

    def die():
        raise KeyboardInterrupt
    s.during = die
    engine_run = lambda: e.app.state.engine.run(e.store)
    with pytest.raises(KeyboardInterrupt):
        engine_run()
    engine_run()
    assert not s.sent and [x["status"] for x in e.events()] == ["sending"]


def test_locked_database_is_retried_next_pass(tmp_path, monkeypatch):
    e = Env(tmp_path)
    real = type(e.store).claim_step

    def locked(*a, **k):
        monkeypatch.setattr(type(e.store), "claim_step", real)
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(type(e.store), "claim_step", locked)
    with pytest.raises(sqlite3.OperationalError):
        e.app.state.engine.run(e.store)
    assert e.run()["sent"] == 1


def test_clock_stepping_back_repeats_nothing(tmp_path):
    e = Env(tmp_path)
    e.run()
    e.now = e.now.replace(day=5)
    e.run()
    e.now = e.now.replace(day=11)
    e.run()
    assert len(e.sender.sent) == 1


def test_pass_that_lost_its_lease_stops(tmp_path):
    e = Env(tmp_path)
    control = e.app.state.control
    sched = ReminderScheduler(control, e.app.state.engine)
    sched._passing = True
    control.db.execute("DELETE FROM leases")
    assert control.acquire_lease("scheduler", "other-server", 600)
    tenant = [t for t in control.list_tenants() if t["id"] == e.tid][0]
    assert sched._run_tenant(tenant)["sent"] == 0 and not e.sender.sent
