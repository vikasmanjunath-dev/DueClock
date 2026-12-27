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


def test_b036_an_amount_beyond_the_database_is_reported_not_a_500(tmp_path):
    r = sync(env(tmp_path), amount=1e20, pending_amount=1e20)
    assert r.status_code < 500 and r.json().get("created", 0) == 0, r.text


def test_b038_a_huge_bank_deposit_is_a_row_error(tmp_path):
    c = env(tmp_path)
    r = c.post("/v1/credits/import", json={"format": "csv", "text": "Date,Narration,Deposit\n01-09-2026,NEFT X,99999999999999999999\n"})
    assert r.status_code == 200 and "too large" in r.text, r.text
