"""Every GET route with hostile query values: never a server error, and a query string never changes what a static asset serves (B-044; far dates)."""
import re

from fastapi.routing import APIRoute

from tests.core.test_owner_ui import Env

VALUES = ("nan", "9999-12-31", "0001-01-01", "a" * 3000, "%F0%9F%92%A5")
COMMON = {"q", "pay_on", "pay_amount", "days", "_c"}


def test_no_get_route_returns_a_server_error_on_hostile_query_values(tmp_path):
    e = Env(tmp_path)
    e.login()
    inv = e.inv("INV/1")["id"]
    buyer = e.store.get_invoice(inv)["buyer_id"]
    token = e.c.post(f"/v1/invoices/{inv}/link", headers=e.h).json()["url"].split("/p/")[1]
    ids = {"invoice_id": inv, "buyer_id": buyer, "token": token}
    failures = []
    for route in (r for r in e.app.routes if isinstance(r, APIRoute) and "GET" in r.methods):
        path = re.sub(r"\{(\w+)\}", lambda m: ids.get(m[1], "nope"), route.path)
        for name in sorted(COMMON | {p.alias for p in route.dependant.query_params}):
            for value in VALUES:
                if e.c.get(f"{path}?{name}={value}", headers=e.h).status_code >= 500:
                    failures.append((route.path, name, value[:20]))
    assert failures == []


def test_static_assets_ignore_the_query_string(tmp_path):
    e = Env(tmp_path)
    for path in ("/app/pwa.js", "/app/sw.js", "/app/offline", "/app/manifest.webmanifest"):
        plain = e.c.get(path)
        forged = e.c.get(path + "?_b=alert(1)&_c=text/html")
        assert (forged.content, forged.headers["content-type"]) == (plain.content, plain.headers["content-type"]), path


def test_sync_refuses_dates_that_would_overflow_interest(tmp_path):
    from tests.core.test_reminders import rec
    e = Env(tmp_path)
    bad = rec(9, date_="0001-01-01")
    r = e.c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "TallyPrime", "records": [bad]}, headers=e.h)
    assert r.status_code == 200 and len(r.json()["errors"]) == 1
    assert e.c.get("/v1/report", headers=e.h).status_code == 200
