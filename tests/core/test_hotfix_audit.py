"""Faults the 27 December audit found that main has too."""
import pytest

from tests.core.test_hotfix_security import make


def test_streamed_webhooks_have_a_size_cap(tmp_path):
    *_, c = make(tmp_path)
    assert c.post("/v1/webhooks/whatsapp", content=(b"a" * 600_000 for _ in range(2))).status_code == 413


@pytest.mark.parametrize("text,stop", [("Please stop", True), ("stop messaging me", True), ("Stop sending reminders", True), ("STOP \U0001f64f", True),
                                       ("we will not stop payment", False), ("stop payment of cheque", False)])
def test_plain_requests_to_stop_are_understood(text, stop):
    from dueclock.core.buyer_assistant import is_bare_stop
    assert is_bare_stop(text) is stop


def test_the_login_limit_is_read_after_the_body(tmp_path):
    import inspect

    from dueclock.core import owner_ui
    src = inspect.getsource(owner_ui.mount_owner_ui)
    login = src[src.index("async def login("):]
    assert login.index("await form(request)") < login.index("attempts.get(ip") < login.index("authenticate(")


def test_a_form_too_long_is_refused_not_cut(tmp_path):
    app, cp, tid, key, c = make(tmp_path)
    c.post("/app/login", data={"key": key})
    csrf = c.get("/app/payments").text.split('name="csrf" value="')[1].split('"')[0]
    assert c.post("/app/credits/import", data={"csrf": csrf, "text": "x" * 2_100_000}).status_code == 413
