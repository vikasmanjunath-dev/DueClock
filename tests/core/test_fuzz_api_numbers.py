"""Extreme numbers and dates into the /v1 API (audit): amounts far beyond what a database integer holds, negative or non-finite values and impossible dates are refused or
handled, never a server error. Run under PostgreSQL too (scripts/test_postgres.sh): SQLite stores huge integers that PostgreSQL rejects."""
import pytest

from tests.core.test_reminders import Env, rec

HUGE = [1e20, 9.3e18, 9.2e18, -1e20, 1e-9, 0, -0.01, 123456789012345678901234567890, 1e308]
DATES = ["2026-02-30", "0001-01-01", "9999-12-31", "2026-13-01", "not-a-date", "", None]


@pytest.fixture()
def env(tmp_path):
    return Env(tmp_path, records=[rec(1, date_="2026-11-01")])


def test_huge_amounts_in_a_sync_do_not_crash(env):
    for amount in HUGE:
        for field in ("amount", "pending_amount"):
            r = rec(2, amount=1000)
            r[field] = amount
            resp = env.sync([r])
            assert resp.status_code < 500, (field, amount, resp.status_code, resp.text[:200])
    assert env.c.get("/v1/invoices?include_paid=true", headers=env.h).status_code == 200      # the book still reads back


def test_huge_amounts_and_bad_dates_on_adjustments_and_settlements_do_not_crash(env):
    iid = env.invoices()["INV/1"]["id"]
    for amount in HUGE:
        r = env.c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "payment", "date": "2026-11-20", "amount": amount}, headers=env.h)
        assert r.status_code < 500, ("adjustment", amount, r.status_code, r.text[:200])
        r = env.c.post(f"/v1/invoices/{iid}/settlement", json={"pay_amount": amount, "waive_interest_pct": 5, "early_discount_pct": 1}, headers=env.h)
        assert r.status_code < 500, ("settlement", amount, r.status_code, r.text[:200])
    for d in DATES:
        r = env.c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "payment", "date": d, "amount": 10}, headers=env.h)
        assert r.status_code < 500, ("adjustment date", d, r.status_code)
        r = env.c.post(f"/v1/invoices/{iid}/settlement", json={"pay_on": d, "as_of": d}, headers=env.h)
        assert r.status_code < 500, ("settlement date", d, r.status_code)


def test_huge_amounts_and_dates_in_bank_statements_do_not_crash(env):
    for amount in ("99999999999999999999", "1e30", "-5", "0", "1,00,00,00,00,00,00,00,00,000.50"):
        for d in ("18/01/27", "31/02/27", "99/99/99", "01/01/0001"):
            csv_text = f"Date,Narration,Chq/Ref No,Withdrawal Amt,Deposit Amt\n{d},UPI/412345678901/ZENITH/INV/1,412345678901,,\"{amount}\"\n"
            r = env.c.post("/v1/credits/import", json={"format": "csv", "text": csv_text}, headers=env.h)
            assert r.status_code < 500, (amount, d, r.status_code, r.text[:200])


def test_the_limit_refuses_only_absurd_amounts(env):
    from dueclock.core.limits import MAX_RUPEES
    big = rec(2, amount=1000)
    big["amount"] = MAX_RUPEES * 10
    resp = env.sync([big]).json()
    assert resp["status"] == "failed" and "less than or equal" in resp["errors"][0]["error"]
    assert env.sync([rec(3, amount=9_99_99_99_999.0)]).json()["status"] == "ok"                      # ~₹1,000 crore is still accepted
    iid = env.invoices()["INV/1"]["id"]
    assert env.c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "payment", "date": "2026-11-20", "amount": 1e20}, headers=env.h).status_code == 422
    assert env.c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "payment", "date": "2026-11-20", "amount": 500}, headers=env.h).status_code == 200


def test_the_bank_import_test_really_imports(env):
    """Guards the fuzz above against passing on 422s alone: a normal statement is accepted and read."""
    csv_text = "Date,Narration,Chq/Ref No,Withdrawal Amt,Deposit Amt\n18/01/27,UPI/412345678901/ZENITH/INV/1,412345678901,,\"1,000.00\"\n"
    r = env.c.post("/v1/credits/import", json={"format": "csv", "text": csv_text}, headers=env.h)
    assert r.status_code == 200 and len(env.store.list_credits()) == 1, r.text[:200]


def test_an_absurd_bank_amount_is_reported_as_a_row_error_not_stored(env):
    csv_text = "Date,Narration,Chq/Ref No,Withdrawal Amt,Deposit Amt\n18/01/27,UPI/412345678901/ZENITH/INV/1,412345678901,,\"99999999999999999999\"\n"
    r = env.c.post("/v1/credits/import", json={"format": "csv", "text": csv_text}, headers=env.h)
    assert r.status_code == 200 and "too large" in str(r.json()) and len(env.store.list_credits()) == 0
