"""Sweeps over every registered route, so a route added tomorrow is checked without anyone remembering to (T-078..T-082)."""
import re

from fastapi.routing import APIRoute

from tests.core.test_owner_ui import Env

OPEN_V1 = {"/v1/health", "/v1/ready", "/v1/metrics", "/v1/slo", "/v1/cron/reminders"}          # open by design or guarded by their own token


def _routes(e, prefix, method=None):
    for r in e.app.routes:
        if isinstance(r, APIRoute) and r.path.startswith(prefix):
            for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
                if method is None or m == method:
                    yield m, r.path


def _ids(e):
    inv = e.inv("INV/1")["id"]
    return {"invoice_id": inv, "buyer_id": e.store.get_invoice(inv)["buyer_id"]}


def _fill(path, ids):
    return re.sub(r"\{(\w+)\}", lambda m: str(ids.get(m[1], "nope")), path)


def test_every_v1_route_refuses_a_request_with_no_key(tmp_path):
    e = Env(tmp_path)
    ids, bad = _ids(e), []
    for method, path in _routes(e, "/v1/"):
        if path in OPEN_V1 or path.startswith("/v1/webhooks/whatsapp") or path.startswith("/v1/webhooks/sms"):
            continue
        status = e.c.request(method, _fill(path, ids), json={}).status_code
        if status not in (401, 403, 404, 422):
            bad.append((method, path, status))
        elif status == 422 and method == "GET":
            bad.append((method, path, status))                                                 # a GET must ask who you are before what you sent
    assert bad == []


def test_another_tenants_key_never_reads_or_changes_our_records(tmp_path):
    e = Env(tmp_path)
    ids = _ids(e)
    _, other = e.app.state.control.create_tenant("Other Works")
    h = {"X-API-Key": other}
    before = e.c.get(f"/v1/invoices/{ids['invoice_id']}", headers=e.h).json()
    audit = len(e.store.list_audit()) if hasattr(e.store, "list_audit") else None
    leaks = []
    for method, path in _routes(e, "/v1/"):
        if "{invoice_id}" not in path and "{buyer_id}" not in path:
            continue
        r = e.c.request(method, _fill(path, ids), headers=h, json={})
        if r.status_code < 300 and ("Precision" in r.text or "INV/1" in r.text or "Acme" in r.text):
            leaks.append((method, path, r.status_code))
        assert r.status_code < 500, (method, path)
    assert leaks == []
    assert e.c.get(f"/v1/invoices/{ids['invoice_id']}", headers=e.h).json() == before
    if audit is not None:
        assert len(e.store.list_audit()) == audit


def test_owner_posts_without_the_csrf_token_change_nothing(tmp_path):
    e = Env(tmp_path)
    e.login()
    ids = _ids(e)
    before = e.c.get("/v1/invoices?include_paid=true", headers=e.h).json()
    bad = []
    for method, path in _routes(e, "/app/", "POST"):
        if path.startswith(("/app/login", "/app/logout", "/app/oidc")):
            continue
        status = e.c.post(_fill(path, ids), content=b"x=1", headers={"Content-Type": "application/x-www-form-urlencoded"}).status_code
        if status < 300 or status >= 500:
            bad.append((path, status))
    assert bad == []
    assert e.c.get("/v1/invoices?include_paid=true", headers=e.h).json() == before


def test_every_get_response_carries_the_security_headers_and_private_ones_are_not_cached(tmp_path):
    e = Env(tmp_path)
    e.login()
    ids = _ids(e)
    ids["token"] = e.c.post(f"/v1/invoices/{ids['invoice_id']}/link", headers=e.h).json()["url"].split("/p/")[1]
    static = {"/app/manifest.webmanifest", "/app/pwa.js", "/app/sw.js", "/app/offline", "/app/icon-192.png", "/app/icon-512.png"}
    missing, cached = [], []
    for _, path in _routes(e, "/", "GET"):
        r = e.c.get(_fill(path, ids), headers=e.h)
        if r.headers.get("x-content-type-options") != "nosniff" or not r.headers.get("referrer-policy"):
            missing.append(path)
        if "text/html" in r.headers.get("content-type", "") and not r.headers.get("content-security-policy"):
            missing.append(path + " (csp)")
        if path.startswith(("/app", "/v1/", "/p/")) and path not in static and r.status_code == 200 and path not in ("/v1/health", "/v1/ready"):
            if "no-store" not in r.headers.get("cache-control", "") and "private" not in r.headers.get("cache-control", ""):
                cached.append(path)
    assert (missing, cached) == ([], [])
