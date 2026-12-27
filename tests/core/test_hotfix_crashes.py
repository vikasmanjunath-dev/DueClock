"""Requests that ended in a 500 on main; one test per fault (IDs are BUGS.md entries on build/autonomous-loop)."""
from tests.core.test_hotfix_security import make

REC = {"invoice_number": "A1", "invoice_date": "2026-09-01", "buyer_name": "Zenith", "amount": 1000.0, "pending_amount": 1000.0}


def env(tmp_path):
    app, cp, tid, key, c = make(tmp_path)
    c.headers["X-API-Key"] = key
    return c


def sync(c, **change):
    return c.post("/v1/connector/sync", json={"records": [{**REC, **change}]})


def test_b035_a_nul_character_is_dropped_not_refused_by_the_database():
    from dueclock.core.store import _no_nul
    assert _no_nul(("a\x00b", 1, None)) == ("ab", 1, None)
