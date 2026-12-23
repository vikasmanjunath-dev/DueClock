"""Owner sessions end after 2 hours without a request (T-069), stay alive while used, and still stop at the 12-hour limit."""
from datetime import timedelta

from dueclock.core.tokens import SessionSigner
from tests.core.test_owner_ui import Env


def test_idle_two_hours_means_sign_in_again(tmp_path):
    e = Env(tmp_path)
    assert e.login().status_code == 303
    assert e.c.get("/app").status_code == 200
    e.now += timedelta(hours=2, minutes=1)
    r = e.c.get("/app")
    assert r.status_code == 303 and r.headers["location"] == "/app/login"


def test_activity_keeps_a_session_alive_up_to_the_twelve_hour_limit(tmp_path):
    e = Env(tmp_path)
    e.login()
    for _ in range(10):                                   # a request every 70 minutes for ~11.7 hours: never idle for 2 h
        e.now += timedelta(minutes=70)
        assert e.c.get("/app").status_code == 200
    e.now += timedelta(minutes=70)                        # now past 12 hours since sign-in: the absolute limit wins even though the user was active
    assert e.c.get("/app").status_code == 303


def test_idle_minutes_is_tunable_and_a_bad_value_uses_the_default(tmp_path, monkeypatch):
    monkeypatch.setenv("DUECLOCK_SESSION_IDLE_MINUTES", "10")
    e = Env(tmp_path)
    e.login()
    e.now += timedelta(minutes=11)
    assert e.c.get("/app").status_code == 303
    monkeypatch.setenv("DUECLOCK_SESSION_IDLE_MINUTES", "soon")
    e.login()
    e.now += timedelta(minutes=90)
    assert e.c.get("/app").status_code == 200             # default 120 minutes


def test_token_refresh_keeps_expiry_and_nonce_and_rejects_forgeries():
    s = SessionSigner(b"k" * 32)
    tok = s.issue("t1:u1", 10_000, 1_000)
    assert s.touch(tok, 1_030) is None                    # refreshed at most once a minute
    new = s.touch(tok, 1_100)
    assert new and new != tok
    assert s.verify(new, 1_100 + 7_100, idle_s=7_200) == s.verify(tok, 1_100, idle_s=7_200)       # same tenant and nonce
    assert s.verify(new, 1_100 + 7_300, idle_s=7_200) is None and s.verify(new, 10_001) is None
    assert s.touch(tok[:-2] + "xx", 1_100) is None and s.touch(None, 1_100) is None
    plain = s.issue("t1", 10_000)                         # no idle clock in the cookie (an older cookie): only the expiry applies
    assert s.verify(plain, 9_000, idle_s=60) is not None and s.touch(plain, 9_000) is None
