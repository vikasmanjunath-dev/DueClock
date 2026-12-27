"""Stopping the scheduler never fails, and a lease that could not be released is logged rather than hidden."""
import logging
import threading

from dueclock.core.scheduler import ReminderScheduler


def test_failed_lease_release_is_logged(tmp_path, caplog):
    class Control:
        def release_lease(self, name, holder):
            raise OSError("database is gone: secret-dsn")

    s = ReminderScheduler.__new__(ReminderScheduler)
    s._stop, s._thread, s.control, s.holder = threading.Event(), None, Control(), "h1"
    s._passing = False
    with caplog.at_level(logging.WARNING, logger="dueclock.scheduler"):
        s.stop()
    assert s._stop.is_set() and "could not release the scheduler lease: OSError" in caplog.text and "secret-dsn" not in caplog.text
