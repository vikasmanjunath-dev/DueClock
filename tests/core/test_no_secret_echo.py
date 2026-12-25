"""T-167: a refused request never repeats a password or key back in the answer."""
import re

from fastapi.testclient import TestClient

from dueclock.core.api import create_core_app

SECRET = "Zq9-do-not-echo-7731"
NAMES = ("password", "current", "new", "confirm", "api_key", "key", "secret", "token", "code")


def test_refusals_do_not_echo_secrets(tmp_path):
    app = create_core_app(str(tmp_path))
    _, key = app.state.control.create_tenant("Acme")
    echoed, refused = [], 0
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        for route in app.routes:
            if "POST" not in (getattr(route, "methods", None) or ()) and "PUT" not in (getattr(route, "methods", None) or ()):
                continue
            path, verb = re.sub(r"\{[^}]+\}", "x", route.path), "POST" if "POST" in route.methods else "PUT"
            fields = {n: SECRET for n in NAMES}
            for kw in ({"data": fields}, {"json": fields}, {"json": [fields]}):
                r = c.request(verb, path, headers={"X-API-Key": key}, **kw)
                refused += r.status_code >= 400
                if SECRET in r.text or SECRET in str(r.headers):
                    echoed.append((path, r.status_code, next(iter(kw))))
    assert refused > 100 and not echoed, echoed


def test_owner_forms_do_not_echo_secrets(tmp_path):
    app = create_core_app(str(tmp_path))
    _, key = app.state.control.create_tenant("Acme")
    echoed, answered = [], 0
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        form = {"content-type": "application/x-www-form-urlencoded"}
        c.post("/app/login", content="key=" + key, headers=form)
        csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', c.get("/app/settings").text).group(1)
        for route in app.routes:
            if not route.path.startswith("/app") or "POST" not in (getattr(route, "methods", None) or ()) or route.path.endswith(("logout", "login")):
                continue
            r = c.post(re.sub(r"\{[^}]+\}", "x", route.path), data={"csrf": csrf, **{n: SECRET for n in NAMES}})
            answered += r.status_code != 401 and r.headers.get("location") != "/app/login"
            if SECRET in r.text or SECRET in str(r.headers):
                echoed.append((route.path, r.status_code))
    assert answered > 10 and not echoed, echoed
