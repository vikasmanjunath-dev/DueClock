"""CORS and money storage (T-097, T-085): the server sends no cross-origin permission anywhere, and every money column holds a whole number of paise after a rich flow."""
import re

from hypothesis import given, settings, strategies as st

from dueclock.core.store import to_paise, to_rupees
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM


def test_no_route_sends_cross_origin_permission_and_preflights_are_not_answered(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    evil = {"Origin": "https://evil.example"}
    for path in ("/v1/invoices", "/v1/health", f"/p/{tok}", "/app/login", "/app/manifest.webmanifest"):
        r = e.c.get(path, headers={**evil, **e.h})
        assert not any(k.lower().startswith("access-control-") for k in r.headers), (path, dict(r.headers))
        pre = e.c.options(path, headers={**evil, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-api-key"})
        assert pre.status_code in (400, 404, 405) and not any(k.lower().startswith("access-control-") for k in pre.headers), (path, pre.status_code)


@settings(max_examples=2000, deadline=None)
@given(st.integers(0, 10**13))
def test_paise_round_trips_exactly_for_any_two_decimal_rupee_amount(p):
    rupees = round(p / 100.0, 2)
    assert to_paise(rupees) == p and to_rupees(p) == rupees


def test_every_paise_column_holds_integers_after_a_rich_flow(tmp_path):
    e = Env(tmp_path, records=[rec(i, amount=1234.56 + i / 3, date_="2026-11-01") for i in range(1, 6)])
    iid = e.invoices()["INV/1"]["id"]
    e.c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "payment", "date": "2026-11-20", "amount": 100.1}, headers=e.h)
    e.c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "credit_note", "date": "2026-11-21", "amount": 0.07}, headers=e.h)
    e.c.post("/v1/credits/import", json={"format": "csv", "text": "Date,Narration,Chq/Ref No,Deposit Amt\n18/01/27,UPI/412345678901/ZENITH/INV/1,412345678901,\"1,000.37\"\n"}, headers=e.h)
    e.app.state.engine.run(e.store)
    db, checked, bad = e.store.db, 0, []
    if db.kind == "pg":
        import pytest
        pytest.skip("typeof() and PRAGMA are SQLite; PostgreSQL columns are typed BIGINT by the schema")
    tables = [r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")]
    for t in tables:
        cols = [r["name"] for r in db.query(f"PRAGMA table_info({t})")]
        for c in cols:
            if re.search(r"(paise|amount|balance|outstanding)", c):
                checked += 1
                kinds = {r["k"] for r in db.query(f"SELECT DISTINCT typeof({c}) AS k FROM {t} WHERE {c} IS NOT NULL")}
                if kinds - {"integer", "null"} and c.endswith("paise"):
                    bad.append((t, c, kinds))
    assert checked >= 5 and bad == [], (checked, bad)
