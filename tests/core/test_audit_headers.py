"""Private answers are never stored by a browser or proxy; static install files keep their caching."""
import base64
import csv
import hashlib
import io

from tests.core.test_reminders import Env, rec

FORM = {"content-type": "application/x-www-form-urlencoded"}


def test_private_responses_are_never_stored(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    iid = e.c.get("/v1/invoices", headers=e.h).json()["invoices"][0]["id"]
    for url in ("/v1/invoices", "/v1/audit/export?format=csv", "/v1/supplier", "/v1/digest", "/app", "/app/audit.csv", f"/app/invoices/{iid}/filing-pack", "/v1/nope"):
        r = e.c.get(url, headers=e.h if url.startswith("/v1") else {})
        assert r.headers.get("cache-control") == "no-store", (url, r.status_code, r.headers.get("cache-control"))
    assert e.c.get("/app/icon-192.png").headers["cache-control"] == "public, max-age=3600"
    assert e.c.get("/app/sw.js").headers["cache-control"] == "no-cache"


def test_offline_page_policy_allows_exactly_its_own_style(tmp_path):
    e = Env(tmp_path)
    r = e.c.get("/app/offline")
    style = r.text.split("<style>", 1)[1].split("</style>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
    assert r.headers["content-security-policy"].startswith(f"default-src 'none'; style-src 'sha256-{digest}'")
    assert "<script" not in r.text


def test_audit_export_neutralises_a_formula_actor(tmp_path):
    e = Env(tmp_path)
    e.store.audit('=cmd|calc', "test", "@SUM(1)")
    for url, headers in (("/v1/audit/export?format=csv", e.h), ("/app/audit.csv", {})):
        e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
        rows = list(csv.reader(io.StringIO(e.c.get(url, headers=headers).text)))
        hit = [r for r in rows if "test" in r[3]]
        assert hit and hit[0][2] == "'=cmd|calc" and hit[0][4] == "'@SUM(1)", (url, hit)


def test_monitors_browsers_and_wrong_methods_get_sensible_answers(tmp_path):
    e = Env(tmp_path)
    for url in ("/v1/health", "/v1/ready"):
        assert e.c.head(url).status_code == 200, url
    icon = e.c.get("/favicon.ico")
    assert icon.status_code == 200 and icon.content.startswith(b"\x89PNG")
    for url in ("/app/logout", "/app/oidc/nope"):
        r = e.c.get(url, headers={"accept": "text/html"})
        assert r.status_code in (404, 405) and r.headers["content-type"].startswith("text/html"), (url, r.status_code, r.text[:80])
    assert e.c.get("/app/logout").json()["detail"] == "Method Not Allowed"      # programs still get JSON
