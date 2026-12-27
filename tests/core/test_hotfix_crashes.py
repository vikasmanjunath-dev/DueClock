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


def test_b043_a_date_at_the_end_of_the_calendar_does_not_break_the_list(tmp_path):
    c = env(tmp_path)
    assert sync(c, invoice_date="9999-12-31").status_code < 500
    assert c.get("/v1/invoices").status_code == 200
    assert c.get("/v1/invoices", params={"as_of": "9999-12-31"}).status_code == 422


def test_b044_a_nan_body_is_refused_without_echoing_it(tmp_path):
    c = env(tmp_path)
    r = c.post("/v1/credits/x/manual", content=b'{"allocations": [{"invoice_id": "i", "amount": NaN}], "secret": "keep-me"}', headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "keep-me" not in r.text, r.text


def test_b071_an_unclosed_quote_in_a_csv_is_a_file_problem(tmp_path):
    c = env(tmp_path)
    r = c.post("/v1/credits/import", json={"format": "csv", "text": 'Date,Narration,Deposit\n01-09-2026,"' + "x" * 140_000})
    assert r.status_code < 500, r.status_code
