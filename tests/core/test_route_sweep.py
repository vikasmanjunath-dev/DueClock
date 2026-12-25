"""Every GET route, walked: nothing private without credentials (T-149)."""
import re

import pytest

from dueclock.core import metrics
from tests.core.test_reminders import Env
from tests.core.test_users_roles import FORM

PUBLIC = ("/", "/v1/health", "/v1/ready", "/robots.txt", "/favicon.ico", "/privacy", "/terms", "/exposure-scan", "/app/login", "/app/offline",
          "/app/manifest.webmanifest", "/app/pwa.js", "/app/sw.js", "/app/icon-192.png", "/app/icon-512.png", "/app/sso")


def gets(app):
    return sorted({r.path for r in app.routes if "GET" in (getattr(r, "methods", None) or ())})


@pytest.fixture()
def env(tmp_path):
    e = Env(tmp_path)
    e.iid = e.invoices()["INV/1"]["id"]
    return e


def fill(e, path):
    return path.replace("{invoice_id}", e.iid)


def test_nothing_private_answers_without_credentials(env):
    env.c.cookies.clear()
    leaked = []
    for p in gets(env.app):
        r = env.c.get(fill(env, re.sub(r"\{(?!invoice_id)[^}]+\}", "x", p)))
        if r.status_code == 200 and not p.startswith(PUBLIC[1:]) and p != "/" and not p.startswith(("/p/", "/docs", "/openapi", "/redoc", "/exposure-scan")):
            leaked.append(p)
        assert "INV/1" not in r.text and "Zenith" not in r.text, p
        assert r.status_code < 500 or p == "/v1/ready", (p, r.status_code)
    assert leaked == []


def test_every_alert_has_a_runbook_entry():
    book = open("docs/Operations_Runbook.md", encoding="utf-8").read()
    missing = [n for n in re.findall(r"- alert: (\w+)", metrics.alert_rules_yaml()) if n not in book]
    assert missing == []


def test_no_personal_data_in_metric_labels(env):
    metrics.REGISTRY.reset()
    env.run()
    env.c.get(f"/v1/invoices/{env.iid}", headers=env.h)
    env.c.get("/p/secret-looking-token")
    text = metrics.REGISTRY.render()
    for secret in (env.iid, env.tid, "Zenith", "98450", "INV", "secret-looking", env.h["X-API-Key"]):
        assert secret not in text, secret


def test_early_refusals_still_carry_the_request_id_and_headers(tmp_path):
    e = Env(tmp_path, api_rate_per_min=3, optin=False)      # setup itself uses two calls
    metrics.REGISTRY.reset()
    answers = [e.c.get("/v1/invoices", headers=e.h) for _ in range(3)] + [e.c.post("/p/x/dispute", content=b"x" * 20_000_000)]
    assert {a.status_code for a in answers} >= {429, 413}
    for a in answers:
        assert a.headers["x-request-id"] and a.headers["x-content-type-options"] == "nosniff", a.status_code
    assert metrics.REGISTRY.counter_sum("dueclock_http_requests_total") == len(answers)
