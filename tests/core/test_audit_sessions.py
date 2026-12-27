"""A browser session ends when the key or password it was made with changes, and switching accounts is not undone by the idle-timer refresh."""
from datetime import timedelta

from tests.core.test_reminders import Env

FORM = {"content-type": "application/x-www-form-urlencoded"}
PASSWORD = "correct horse battery staple"


def _signed_in(e, body):
    r = e.c.post("/app/login", content=body, headers=FORM)
    assert r.status_code == 303, r.status_code
    return e.c.get("/app").status_code


def _csrf(e, url="/app/users"):
    return e.c.get(url).text.split('name="csrf" value="')[1].split('"')[0]


def test_rotating_the_company_key_ends_sessions_made_with_it(tmp_path):
    e = Env(tmp_path)
    assert _signed_in(e, "key=" + e.h["X-API-Key"]) == 200
    e.app.state.control.rotate_key(e.tid)
    r = e.c.get("/app")
    assert r.status_code == 303 and r.headers["location"].endswith("/app/login")


def test_containment_ends_every_session(tmp_path):
    e = Env(tmp_path)
    assert _signed_in(e, "key=" + e.h["X-API-Key"]) == 200
    e.app.state.control.contain_tenant(e.tid)
    assert e.c.get("/app").status_code == 303


def test_a_password_reset_ends_that_persons_session_but_your_own_change_keeps_you_in(tmp_path):
    e = Env(tmp_path)
    cp = e.app.state.control
    uid = cp.create_user(e.tid, "boss@example.test", "Boss", "owner", PASSWORD)
    assert _signed_in(e, f"email=boss@example.test&password={PASSWORD}") == 200
    cp.update_user(e.tid, uid, password="another long passphrase here")
    assert e.c.get("/app").status_code == 303
    assert _signed_in(e, "email=boss@example.test&password=another+long+passphrase+here") == 200
    e.now += timedelta(minutes=3)
    r = e.c.post(f"/app/users/{uid}/update", content=f"csrf={_csrf(e)}&password=a+third+long+passphrase", headers=FORM)
    assert r.status_code == 303 and "err=" not in r.headers["location"], r.headers["location"]
    assert e.c.get("/app").status_code == 200


def test_an_adviser_can_open_a_client_after_sitting_idle(tmp_path):
    e = Env(tmp_path)
    cp = e.app.state.control
    cp.create_adviser("ca@example.test", "C. A.", PASSWORD)
    cp.grant_adviser(e.tid, "ca@example.test", "accountant", "owner")
    e.c.post("/app/login", content=f"email=ca@example.test&password={PASSWORD}", headers=FORM)
    csrf = _csrf(e, "/app/clients")
    e.now += timedelta(minutes=3)
    assert e.c.post(f"/app/clients/{e.tid}/open", content=f"csrf={csrf}", headers=FORM).status_code == 303
    assert e.c.get("/app").status_code == 200
    csrf = _csrf(e, "/app")                                # the "leave this client" form
    e.now += timedelta(minutes=3)
    e.c.post("/app/clients/leave", content=f"csrf={csrf}", headers=FORM)
    r = e.c.get("/app")
    assert r.status_code == 303 and r.headers["location"] == "/app/clients"
