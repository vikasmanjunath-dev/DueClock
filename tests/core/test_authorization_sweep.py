"""Authorization audit: the role rules in rbac.py are enforced on EVERY owner-screen route, not just the ones that have a dedicated test. A route added later that skips the gate fails here."""
import re

import pytest
from fastapi.routing import APIRoute

from dueclock.core import rbac
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM, GOOD

SKIP = ("/app/logout", "/app/login", "/app/oidc", "/app/clients")


def _signed_in(e, role):
    cp = e.app.state.control
    tid = cp.authenticate(e.h["X-API-Key"]).tenant_id
    email = f"{role}@acme.example"
    cp.create_user(tid, email, role.title(), role, GOOD)
    e.c.cookies.clear()
    assert e.c.post("/app/login", content=f"email={email}&password={GOOD}", headers=FORM).status_code == 303
    return re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get("/app/settings").text).group(1)


@pytest.mark.parametrize("role", ["viewer", "accountant", "manager", "owner"])
def test_every_owner_route_obeys_the_role_rules(tmp_path, role):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    csrf = _signed_in(e, role)
    routes = sorted({(m, r.path) for r in e.app.routes if isinstance(r, APIRoute) and r.path.startswith("/app") and not r.path.startswith(SKIP) for m in r.methods & {"GET", "POST"}})
    assert len(routes) >= 60, len(routes)
    wrong = []
    for method, path in routes:
        url = re.sub(r"\{(\w+)\}", lambda m: iid if "invoice" in m.group(1) else "nope", path)
        r = e.c.get(url) if method == "GET" else e.c.post(url, content=f"csrf={csrf}&on=no&which=weekly&name=x&email=a%40b.example&status=done&outcome=x&outcome=paid", headers=FORM)
        denied = r.status_code == 403
        if denied == rbac.allowed(role, method, url):
            wrong.append((method, path, r.status_code))
    assert wrong == [], wrong
