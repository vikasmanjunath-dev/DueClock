"""A failure in a side job is logged and contained (T-152, T-153)."""
import logging

from dueclock.core import webhooks
from dueclock.core.scheduler import ReminderScheduler
from tests.core.test_reminders import Env, rec


def test_a_broken_webhook_delivery_is_logged_and_reminders_still_run(tmp_path, monkeypatch, caplog):
    e = Env(tmp_path)

    def boom(*a, **k):
        raise RuntimeError("receiver exploded")

    monkeypatch.setattr(webhooks, "deliver_due", boom)
    with caplog.at_level(logging.ERROR):
        out = ReminderScheduler(e.app.state.control, e.app.state.engine).run_once()
    assert out["errors"] == 0 and len(e.sender.sent) == 1 and "webhook delivery failed" in caplog.text


def test_an_event_that_cannot_be_queued_is_logged_without_its_payload(tmp_path, monkeypatch, caplog):
    e = Env(tmp_path)
    e.store.add_webhook_endpoint("https://hooks.example.com/x", [])
    real = e.store.db.execute

    def failing(sql, params=()):
        if "webhook_outbox" in sql:
            raise RuntimeError("disk full")
        return real(sql, params)

    monkeypatch.setattr(e.store.db, "execute", failing)
    with caplog.at_level(logging.ERROR):
        assert e.store.emit("invoice.created", {"buyer": "Zenith Tooling"}) == 0
    assert "invoice.created could not be queued" in caplog.text and "Zenith" not in caplog.text
