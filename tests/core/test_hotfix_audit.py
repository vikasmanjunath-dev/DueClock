"""Faults the 27 December audit found that main has too."""
import pytest

from tests.core.test_hotfix_security import make


def test_streamed_webhooks_have_a_size_cap(tmp_path):
    *_, c = make(tmp_path)
    assert c.post("/v1/webhooks/whatsapp", content=(b"a" * 600_000 for _ in range(2))).status_code == 413


@pytest.mark.parametrize("text,stop", [("Please stop", True), ("stop messaging me", True), ("Stop sending reminders", True), ("STOP \U0001f64f", True),
                                       ("we will not stop payment", False), ("stop payment of cheque", False)])
def test_plain_requests_to_stop_are_understood(text, stop):
    from dueclock.core.api import is_stop
    assert is_stop(text) is stop
