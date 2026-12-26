"""D15: every owner-screen POST refuses a viewer, including routes added later."""
import re

from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}
OWN_ACCOUNT = {"/app/login", "/app/logout", "/app/password", "/app/account/password", "/app/clients/leave"}         # acting on your own sign-in


def test_every_post_is_refused(tmp_path):
    e = Env(tmp_path, records=[rec(1)])
    e.app.state.control.create_user(e.tid, "v@example.com", "V", "viewer", "correct-horse-9!")
    assert e.c.post("/app/login", content="email=v%40example.com&password=correct-horse-9%21", headers=FORM).status_code == 303
    csrf = re.search(r'name="csrf" value="([^"]+)"', e.c.get("/app").text + e.c.get("/app/more").text).group(1)
    before = len(e.store.audit_entries())
    allowed = []
    routes = sorted({r.path for r in e.app.routes if getattr(r, "path", "").startswith("/app") and "POST" in getattr(r, "methods", ())} - OWN_ACCOUNT)
    assert len(routes) > 30
    for path in routes:
        code = e.c.post(re.sub(r"\{\w+\}", "x1", path), content=f"csrf={csrf}&value=yes", headers=FORM).status_code
        if code != 403:
            allowed.append((path, code))
    assert allowed == []
    assert len(e.store.audit_entries()) == before
