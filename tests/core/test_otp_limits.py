"""Phone codes: five tries in all, however they arrive, and one use."""
from datetime import datetime, timezone

from tests.core.test_reminders import Env

NOW = datetime(2027, 1, 11, 5, 0, tzinfo=timezone.utc)


def stale_reads(store, monkeypatch):
    """Every look at the code returns it as it was first issued: what several requests arriving together all see."""
    first = store.db.one("SELECT * FROM terms_otps WHERE tenant_id = ?", (store.tid,))
    real = store.db.one
    monkeypatch.setattr(store.db, "one", lambda sql, args=(): dict(first) if "FROM terms_otps" in sql else real(sql, args))


def test_tries_that_arrive_together_still_stop_at_five(tmp_path, monkeypatch):
    s = Env(tmp_path).store
    code, _ = s.otp_issue("offer1", "1234", NOW)
    wrong = "000000" if code != "000000" else "111111"
    stale_reads(s, monkeypatch)
    for _ in range(s.OTP_MAX_TRIES):
        assert s.otp_check("offer1", wrong, NOW) is None
    assert s.otp_check("offer1", code, NOW) is None


def test_a_right_code_is_spent_once_even_if_two_requests_read_it_unused(tmp_path, monkeypatch):
    s = Env(tmp_path).store
    code, _ = s.otp_issue("offer1", "1234", NOW)
    stale_reads(s, monkeypatch)
    assert s.otp_check("offer1", code, NOW) == "1234"
    assert s.otp_check("offer1", code, NOW) is None
