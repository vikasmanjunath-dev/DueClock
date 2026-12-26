"""Robustness audit: random and hostile input to every public buyer form must end in a normal client response (2xx to 4xx), never a server error."""
from datetime import timedelta
from urllib.parse import quote

from hypothesis import HealthCheck, given, settings, strategies as st

from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM

ROUTES = ("promise", "received", "dispute", "terms", "terms/code", "privacy", "statement/reconcile", "dispute/file")
TEXT = st.one_of(st.text(max_size=40), st.sampled_from(["", "2027-02-30", "9999-12-31", "0000-00-00", "-1", "NaN", "<script>alert(1)</script>", "'; DROP TABLE invoices;--", "\x00", "../../etc/passwd", "ａｂｃ", "💥" * 30, "a" * 600]))
FIELDS = st.dictionaries(st.sampled_from(["date", "reason", "note", "name", "agree", "code", "kind", "lang", "message", "claimed", "file", "unexpected"]), TEXT, max_size=6)


def _setup(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    bid = e.store.get_invoice(iid)["buyer_id"]
    e.c.post(f"/v1/buyers/{bid}/terms?days=30", headers=e.h)
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    return e, tok


def test_public_forms_never_return_a_server_error(tmp_path_factory):
    e, tok = _setup(tmp_path_factory.mktemp("fuzz"))
    seen = set()

    @settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow])
    @given(route=st.sampled_from(ROUTES), fields=FIELDS, lang=st.sampled_from(["", "?lang=hi", "?lang=kn", "?lang=zz"]))
    def run(route, fields, lang):
        body = "&".join(f"{quote(k)}={quote(v)}" for k, v in fields.items())
        r = e.c.post(f"/p/{tok}/{route}{lang}", content=body.encode(), headers=FORM)
        seen.add(r.status_code)
        assert r.status_code < 500, (route, fields, r.status_code)
        e.app.state.public_posts.clear()                                                   # limiters: the per-address one is reset, the per-link one ages out because each example is 2 hours later
        e.now += timedelta(hours=2)
    run()
    assert max(seen) < 500 and {303, 400} <= seen                          # real handlers ran (not just the limiter), and more than one kind of answer came back


OWNER_FIELDS = ["name", "email", "password", "role", "active", "on", "which", "date", "amount", "note", "outcome", "status", "reason", "kind", "tone", "text", "days", "q", "prev", "apply", "confirm",
                "mode", "channel", "pack", "phone", "pct", "tenant", "action", "download", "csv", "filename", "decision", "step", "paid_on", "reference", "invoice", "bank_text"]


def test_owner_forms_never_return_a_server_error(tmp_path_factory):
    import re
    from fastapi.routing import APIRoute
    e, _ = _setup(tmp_path_factory.mktemp("fuzz_owner"))
    iid = e.invoices()["INV/1"]["id"]
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get("/app/settings").text).group(1)
    routes = sorted({r.path for r in e.app.routes if isinstance(r, APIRoute) and "POST" in r.methods and r.path.startswith("/app/") and not r.path.startswith(("/app/logout", "/app/login", "/app/oidc", "/app/clients"))})
    assert len(routes) >= 25, routes
    fill = lambda path: re.sub(r"\{(\w+)\}", lambda m: iid if "invoice" in m.group(1) else "nope", path)
    seen = set()

    @settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow])
    @given(route=st.sampled_from(routes), fields=st.dictionaries(st.sampled_from(OWNER_FIELDS), TEXT, max_size=8))
    def run(route, fields):
        body = "&".join(f"{quote(k)}={quote(v)}" for k, v in {"csrf": csrf, **fields}.items())
        r = e.c.post(fill(route), content=body.encode(), headers=FORM)
        seen.add(r.status_code)
        assert r.status_code < 500, (route, fields, r.status_code)
    run()
    assert {303, 404} <= seen and max(seen) < 500


JSON = st.recursive(st.one_of(st.none(), st.booleans(), st.integers(-10**12, 10**12), st.floats(allow_nan=False, allow_infinity=False), TEXT),
                    lambda c: st.one_of(st.lists(c, max_size=4), st.dictionaries(st.sampled_from(["kind", "filename", "content_base64", "note", "date", "amount", "paid_on", "outcome", "resolved", "reason", "days",
                                                                                                "records", "name", "email", "role", "url", "events", "text", "invoice_number", "buyer_name", "pending_amount"]), c, max_size=5)), max_leaves=12)


def test_api_write_routes_never_return_a_server_error_for_hostile_json(tmp_path_factory):
    import re
    from fastapi.routing import APIRoute
    e, _ = _setup(tmp_path_factory.mktemp("fuzz_api"))
    iid = e.invoices()["INV/1"]["id"]
    skip = ("/v1/webhooks/", "/v1/cron", "/v1/backup", "/v1/metrics", "/v1/slo")
    routes = sorted({(m, r.path) for r in e.app.routes if isinstance(r, APIRoute) and r.path.startswith("/v1/") and not r.path.startswith(skip) for m in r.methods & {"POST", "PUT", "PATCH", "DELETE"}})
    assert len(routes) >= 40, len(routes)
    fill = lambda path: re.sub(r"\{(\w+)\}", lambda m: iid if "invoice" in m.group(1) else "nope", path)

    @settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow])
    @given(route=st.sampled_from(routes), body=JSON)
    def run(route, body):
        method, path = route
        r = e.c.request(method, fill(path), json=body, headers=e.h)
        seen.add(r.status_code)
        assert r.status_code < 500, (method, path, body, r.status_code, r.text[:200])
    seen: set = set()
    run()
    assert {200, 404, 422} <= seen and 429 not in seen, seen                              # real handlers answered (not only the rate limiter)


def test_every_owner_page_works_for_a_brand_new_empty_business(tmp_path):
    """First-day state: no profile, no invoices, no buyers, no settings. Every GET page answers normally and the HTML ones pass the accessibility checks."""
    import re
    from fastapi.routing import APIRoute
    from dueclock.core import a11y
    from fastapi.testclient import TestClient
    from dueclock.core.api import create_core_app
    app = create_core_app(str(tmp_path))
    _, key = app.state.control.create_tenant("Fresh Co")
    c = TestClient(app, follow_redirects=False)
    c.post("/app/login", content="key=" + key, headers=FORM)
    paths = sorted({r.path for r in app.routes if isinstance(r, APIRoute) and "GET" in r.methods and r.path.startswith("/app") and not r.path.startswith(("/app/logout", "/app/oidc", "/app/clients"))})
    assert len(paths) >= 20, paths
    bad, checked = [], 0
    for path in paths:
        r = c.get(re.sub(r"\{\w+\}", "nope", path))
        if r.status_code >= 500:
            bad.append((path, r.status_code))
        elif r.status_code == 200 and "text/html" in r.headers.get("content-type", ""):
            checked += 1
            problems = a11y.check_html(r.text)
            if problems:
                bad.append((path, problems))
    assert bad == [] and checked >= 12, (bad, checked)
