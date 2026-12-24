from dueclock.core.api import create_core_app
from fastapi.testclient import TestClient
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM

BASE = {"x-content-type-options": "nosniff", "referrer-policy": "no-referrer"}


def test_every_response_class_carries_the_baseline_headers(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    for name, r in (("owner", e.c.get("/app")), ("buyer", e.c.get(f"/p/{tok}")), ("api json", e.c.get("/v1/health")), ("api 401", e.c.get("/v1/invoices")), ("csv", e.c.get("/app/receivables.csv")),
                    ("scan", e.c.get("/exposure-scan")), ("404", e.c.get("/nothing/here")), ("redirect", e.c.get("/", follow_redirects=False))):
        for k, v in BASE.items():
            assert r.headers.get(k) == v, (name, k, r.headers.get(k))
        assert "camera=()" in r.headers.get("permissions-policy", ""), name
        assert "strict-transport-security" not in r.headers, name                                      # plain http: no HSTS
    assert e.c.get("/app").headers["x-frame-options"] == "DENY" and "default-src 'none'" in e.c.get("/app").headers["content-security-policy"]   # page headers are kept, not replaced


def test_hsts_when_the_site_is_https(tmp_path):
    app = create_core_app(str(tmp_path), public_base_url="https://dueclock.example.com")
    r = TestClient(app).get("/v1/health")
    assert r.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains" and r.headers["x-content-type-options"] == "nosniff"


def test_generated_reference_docs_are_up_to_date(tmp_path, monkeypatch):
    """Docs generated from the code must match what is committed: run `python3 scripts/make_docs.py` after changing routes, tables, env vars or alert rules."""
    import importlib.util
    import os
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    spec = importlib.util.spec_from_file_location("make_docs", os.path.join(root, "scripts", "make_docs.py"))
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    monkeypatch.setattr(M, "DOCS", str(tmp_path))
    M.api_reference(); M.data_model(); M.cli_and_config()
    assert (tmp_path / "openapi.version").exists()
    import fastapi
    names = ["API_Reference.md", "Data_Model.md", "CLI_and_Config.md"]
    if open(os.path.join(root, "docs", "openapi.version"), encoding="utf-8").read().strip() == fastapi.__version__:
        names.insert(0, "openapi.json")                                   # the schema text differs between FastAPI releases: compared only with the release that wrote it
    for name in names:
        assert open(tmp_path / name, encoding="utf-8").read() == open(os.path.join(root, "docs", name), encoding="utf-8").read(), f"docs/{name} is stale: run python3 scripts/make_docs.py"
    from dueclock.core import metrics
    assert open(os.path.join(root, "deploy", "alerts.yml"), encoding="utf-8").read() == metrics.alert_rules_yaml(), "deploy/alerts.yml is stale: run python3 scripts/make_docs.py"


def test_public_form_posts_are_limited_per_address(tmp_path):
    from datetime import timedelta
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    codes = [e.c.post(f"/p/{tok}/privacy", content="kind=nonsense", headers=FORM).status_code for _ in range(61)]
    assert codes[:60] == [303] * 60 and codes[60] == 429
    r = e.c.post(f"/p/{tok}/privacy", content="kind=nonsense", headers=FORM)
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    assert e.c.get(f"/p/{tok}").status_code == 200 and e.c.get("/v1/health").status_code == 200                      # reading pages and the API are not limited here
    e.now += timedelta(minutes=11)
    assert e.c.post(f"/p/{tok}/privacy", content="kind=nonsense", headers=FORM).status_code == 303                   # the window passes


def test_default_today_is_the_indian_date_not_the_servers():
    from datetime import date, datetime, timezone
    from dueclock.core.api import ist_today
    assert ist_today(datetime(2027, 1, 11, 18, 29, tzinfo=timezone.utc)) == date(2027, 1, 11)         # 23:59 in India
    assert ist_today(datetime(2027, 1, 11, 18, 31, tzinfo=timezone.utc)) == date(2027, 1, 12)         # 00:01 next day in India while UTC is still the 11th
    assert ist_today(datetime(2027, 12, 31, 20, 0, tzinfo=timezone.utc)) == date(2028, 1, 1)           # across the year end too
    assert isinstance(ist_today(), date)


def test_app_default_uses_the_indian_calendar(tmp_path, monkeypatch):
    import dueclock.core.api as A
    from datetime import date
    monkeypatch.setattr(A, "ist_today", lambda now=None: date(2030, 6, 15))                          # the app's default clock is ist_today, resolved when the app is created
    app = A.create_core_app(str(tmp_path))
    c = TestClient(app)
    _, key = app.state.control.create_tenant("Acme")
    assert c.get("/v1/report", headers={"X-API-Key": key}).json()["as_of"] == "2030-06-15"


def test_unexpected_errors_give_a_generic_answer_with_a_reference_and_no_internals(tmp_path, caplog):
    import logging
    app = create_core_app(str(tmp_path))

    @app.get("/v1/boom")
    def boom():
        raise RuntimeError("secret-path /Users/vkm/x.py password=hunter2")

    @app.get("/app/boom")
    def boom2():
        raise ValueError("internal detail")
    c = TestClient(app, raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR, logger="dueclock.api"):
        r = c.get("/v1/boom")
        page = c.get("/app/boom", headers={"accept": "text/html"})
    assert r.status_code == 500 and r.json()["detail"] == "internal error" and len(r.json()["reference"]) == 10
    assert "secret-path" not in r.text and "hunter2" not in r.text and "Traceback" not in r.text and "RuntimeError" not in r.text
    assert page.status_code == 500 and "We could not complete your request" in page.text and "internal detail" not in page.text
    refs = [rec.getMessage() for rec in caplog.records if "unhandled error ref=" in rec.getMessage()]
    assert len(refs) == 2 and f"ref={r.json()['reference']}" in refs[0] and "/v1/boom" in refs[0]
    from dueclock.core import a11y
    assert a11y.check_html(page.text) == [], a11y.check_html(page.text)
