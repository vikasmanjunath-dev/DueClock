"""Login throttle and forwarded headers (T-089, T-091): bad passwords lock the address out after LOGIN_LIMIT tries, the message never says whether an email exists, and a spoofed
X-Forwarded-For header does not give an attacker a fresh allowance."""
from dueclock.core.owner_ui import LOGIN_LIMIT
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM, GOOD


def _env(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    cp = e.app.state.control
    cp.create_user(cp.authenticate(e.h["X-API-Key"]).tenant_id, "owner@acme.example", "Owner", "owner", GOOD)
    e.c.cookies.clear()
    return e


def _try(e, email, pw, **h):
    return e.c.post("/app/login", content=f"email={email}&password={pw}", headers={**FORM, **h}, follow_redirects=False)


def test_unknown_email_and_wrong_password_look_the_same(tmp_path):
    e = _env(tmp_path)
    a, b = _try(e, "owner@acme.example", "wrong-password-1"), _try(e, "nobody@acme.example", "wrong-password-1")
    assert a.status_code == b.status_code == 401 or a.status_code == b.status_code
    assert a.text == b.text and "nobody" not in b.text


def test_the_address_is_locked_out_after_the_limit_and_the_right_password_no_longer_works(tmp_path):
    e = _env(tmp_path)
    for i in range(LOGIN_LIMIT):
        assert _try(e, "owner@acme.example", f"wrong-{i}-password").status_code in (200, 401, 403)
    locked = _try(e, "owner@acme.example", GOOD)
    assert locked.status_code == 429 and "set-cookie" not in locked.headers


def test_spoofed_forwarded_headers_do_not_reset_the_allowance(tmp_path):
    e = _env(tmp_path)
    for i in range(LOGIN_LIMIT):
        _try(e, "owner@acme.example", f"wrong-{i}-password", **{"X-Forwarded-For": f"203.0.113.{i}", "X-Real-IP": f"198.51.100.{i}", "Forwarded": f"for=192.0.2.{i}"})
    assert _try(e, "owner@acme.example", GOOD, **{"X-Forwarded-For": "203.0.113.250"}).status_code == 429


def test_a_good_login_before_the_limit_still_works(tmp_path):
    e = _env(tmp_path)
    for i in range(LOGIN_LIMIT - 2):
        _try(e, "owner@acme.example", f"wrong-{i}-password")
    assert _try(e, "owner@acme.example", GOOD).status_code == 303


def test_api_keys_are_long_random_and_stored_only_as_hashes(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    key = e.h["X-API-Key"]
    assert len(key) >= 32 and len(set(key)) >= 12
    cp = e.app.state.control
    rows = cp.db.query("SELECT * FROM tenants") + cp.db.query("SELECT * FROM api_keys")
    assert rows and all(key not in str(dict(r)) for r in rows)
    assert e.c.get("/v1/invoices", headers={"X-API-Key": key[:-1] + ("a" if key[-1] != "a" else "b")}).status_code == 401
