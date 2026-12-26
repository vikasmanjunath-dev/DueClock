"""CSRF sweep (T-087): every owner-screen POST that changes data refuses a missing or wrong token and changes nothing."""
import re

import pytest
from fastapi.routing import APIRoute

from tests.core.test_authorization_sweep import SKIP, _signed_in
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM

NO_CSRF = ("/app/login", "/app/logout", "/app/prefs", "/app/oidc")          # sign-in and cosmetic routes carry no session token


def _state(e):
    s = e.store
    return (len(s.audit_export()), len(s.list_invoices(include_paid=True)), len(s.list_credits()), len(s.list_buyer_contacts()))


@pytest.mark.parametrize("token", ["", "wrong", "0" * 64])
def test_every_owner_post_refuses_a_missing_or_wrong_csrf_token(tmp_path, token):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    _signed_in(e, "owner")
    routes = sorted({r.path for r in e.app.routes if isinstance(r, APIRoute) and r.path.startswith("/app") and "POST" in r.methods and not r.path.startswith(SKIP + NO_CSRF)})
    assert len(routes) >= 30, len(routes)
    before, accepted = _state(e), []
    for path in routes:
        url = re.sub(r"\{(\w+)\}", lambda m: iid if "invoice" in m.group(1) else "nope", path)
        body = "name=x&email=a%40b.example&amount=10&on=yes&which=weekly&status=done" + (f"&csrf={token}" if token else "")
        r = e.c.post(url, content=body, headers=FORM)
        if r.status_code not in (403, 404) and not (r.status_code == 303 and "/app/login" in r.headers.get("location", "")):
            accepted.append((path, r.status_code))
    assert accepted == [], accepted
    assert _state(e) == before                                                  # nothing was written by any refused request


def test_the_same_route_works_with_the_right_token(tmp_path):
    """So the sweep above is not passing only because everything is refused."""
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    csrf = _signed_in(e, "owner")
    ok = e.c.post("/app/settings/reminders", content=f"csrf={csrf}&value=pause", headers=FORM)
    assert ok.status_code == 303 and e.store.get_setting("reminders_paused") == "1"
    bad = e.c.post("/app/settings/reminders", content="csrf=wrong&value=resume", headers=FORM)
    assert bad.status_code == 403 and e.store.get_setting("reminders_paused") == "1"
