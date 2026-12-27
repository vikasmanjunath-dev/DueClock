"""Database trouble in the middle of a request (T-100): a connection that drops or a locked database answers 503 with Retry-After (not a 500 that looks like a bug), leaks no detail, and the very next request works."""
import sqlite3

from fastapi.testclient import TestClient

from dueclock.core import store as S
from tests.core.test_reminders import Env, rec


def _flaky(monkeypatch, exc, times=1):
    real, left = S.Database.query, {"n": times}

    def query(self, sql, params=()):
        if left["n"] > 0 and "FROM invoices" in sql:
            left["n"] -= 1
            raise exc
        return real(self, sql, params)

    monkeypatch.setattr(S.Database, "query", query)


def test_a_dropped_or_locked_database_is_a_503_with_retry_after_and_the_next_request_works(tmp_path, monkeypatch):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    e.c = TestClient(e.app, raise_server_exceptions=False)                                        # see what a real client sees
    for exc in (sqlite3.OperationalError("database is locked"), sqlite3.OperationalError("disk I/O error"), sqlite3.DatabaseError("database disk image is malformed ")):
        with monkeypatch.context() as m:
            _flaky(m, exc)
            r = e.c.get("/v1/invoices", headers=e.h)
            assert r.status_code == 503 and r.headers.get("retry-after"), (str(exc), r.status_code, r.text[:200])
            assert "locked" not in r.text and "sqlite" not in r.text.lower() and "disk" not in r.text
        assert e.c.get("/v1/invoices", headers=e.h).status_code == 200                       # recovered at once


def test_a_programming_error_is_still_a_500_with_a_reference(tmp_path, monkeypatch):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    e.c = TestClient(e.app, raise_server_exceptions=False)
    with monkeypatch.context() as m:
        _flaky(m, KeyError("x"))
        r = e.c.get("/v1/invoices", headers=e.h)
    assert r.status_code == 500 and r.json().get("reference")


def test_a_browser_gets_a_friendly_page_not_json_when_the_database_is_busy(tmp_path, monkeypatch):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    e.c = TestClient(e.app, raise_server_exceptions=False)
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    real = S.Database.query

    def locked(self, sql, params=()):
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as m:
        m.setattr(S.Database, "query", locked)
        r = e.c.get(f"/p/{tok}", headers={"Accept": "text/html"})
    assert r.status_code == 503 and "try again" in r.text.lower() and "locked" not in r.text and r.headers.get("retry-after")
    assert e.c.get(f"/p/{tok}").status_code == 200
