"""A paused or missing WhatsApp template is our fault, not the buyer's: the reminder is retried the next day instead of being written off."""
from datetime import timedelta

import httpx
import pytest

from dueclock.core.messaging import MockSender, SendResult
from tests.core.test_reminders import Env, cloud


def _fault():
    return SendResult(False, error="HTTP 400 code 132015: template paused", template_fault=True)


def test_template_fault_is_retried_a_day_later_and_then_sent(tmp_path):
    e = Env(tmp_path, sender=MockSender(script=[_fault()]))
    first = e.run()
    ev = e.events()[0]
    assert first["retried"] == 1 and first["failed"] == 0 and ev["status"] == "retry" and ev["attempts"] == 1, (first, ev)
    assert e.run()["sent"] == 0                                             # not before tomorrow
    e.now += timedelta(days=1, minutes=1)
    assert e.run()["sent"] == 1 and e.events()[0]["status"] == "sent"


def test_template_fault_gives_up_after_the_attempt_limit(tmp_path):
    e = Env(tmp_path, sender=MockSender(script=[_fault() for _ in range(9)]))
    for _ in range(6):
        e.run()
        e.now += timedelta(days=1, minutes=1)
    first = e.events()[0]
    assert first["status"] == "failed" and first["attempts"] == 5


@pytest.mark.parametrize("code,expected", [(132015, True), (132001, True), (131026, False)])
def test_cloud_sender_marks_only_template_codes(code, expected):
    res = cloud(lambda req: httpx.Response(400, json={"error": {"code": code, "message": "x"}})).send_template(
        to="919845012345", template="t", language="en", body_vars=["x"], button_suffix=None)
    assert res.template_fault is expected and not res.retryable and not res.fatal
