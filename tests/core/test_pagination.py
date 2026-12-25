"""Cursor paging of /v1/invoices and /v1/credits (T-122): pages cover every row exactly once in a fixed order, bad cursors are refused, and the old no-parameter call still returns everything (invoices)
or the first 200 with a cursor to continue (credits, which used to stop at 200 without saying so)."""
import pytest

from tests.core.test_reminders import Env, rec


def _all(e, path, key, **params):
    got, cursor = [], None
    for _ in range(400):
        q = {**params, **({"cursor": cursor} if cursor else {})}
        r = e.c.get(path, params=q, headers=e.h)
        assert r.status_code == 200, r.text[:200]
        got += r.json()[key]
        cursor = r.json().get("next_cursor")
        if not cursor:
            return got
    raise AssertionError("never ended")


def test_invoice_pages_cover_every_row_once_in_a_fixed_order(tmp_path):
    e = Env(tmp_path, records=[rec(0, date_="2026-11-01")])
    e.sync([rec(i, buyer=f"Buyer {i % 7}", date_=f"2026-1{1 + i % 2}-{1 + i % 28:02d}") for i in range(1, 251)])
    full = e.c.get("/v1/invoices", headers=e.h).json()
    assert full["count"] == 251 and "next_cursor" not in full
    for limit in (1, 7, 100, 250, 251, 1000):
        pages = _all(e, "/v1/invoices", "invoices", limit=limit)
        assert [i["id"] for i in pages] == [i["id"] for i in full["invoices"]], limit
    first = e.c.get("/v1/invoices", params={"limit": 10}, headers=e.h).json()
    assert first["count"] == 10 and first["next_cursor"]
    assert e.c.get("/v1/invoices", params={"limit": 251}, headers=e.h).json()["next_cursor"] is None


def test_bad_limits_and_cursors_are_refused(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01"), rec(2, date_="2026-11-02")])
    for params in ({"limit": 0}, {"limit": 1001}, {"limit": "x"}, {"cursor": "!!!"}, {"limit": 1, "cursor": "bm9wZQ"}, {"cursor": "x" * 500}):
        assert e.c.get("/v1/invoices", params=params, headers=e.h).status_code == 422, params


def test_rows_added_while_paging_do_not_repeat_or_skip_earlier_rows(tmp_path):
    e = Env(tmp_path, records=[rec(i, date_=f"2026-11-{i:02d}") for i in range(1, 11)])
    first = e.c.get("/v1/invoices", params={"limit": 4}, headers=e.h).json()
    e.sync([rec(50, date_="2026-12-01")])                                                    # arrives after the point the reader has reached
    rest = e.c.get("/v1/invoices", params={"limit": 100, "cursor": first["next_cursor"]}, headers=e.h).json()
    ids = [i["invoice_number"] for i in first["invoices"] + rest["invoices"]]
    assert ids[:10] == [f"INV/{i}" for i in range(1, 11)] and ids[-1] == "INV/50" and len(ids) == len(set(ids))


def test_credits_page_newest_first_and_the_old_200_cap_is_visible(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    lines = ["Date,Narration,Chq/Ref No,Deposit Amt"] + [f"{1 + i % 28:02d}/01/27,UPI/4123456{i:05d}/PAYER{i}/INV/1,4123456{i:05d},\"{100 + i}.00\"" for i in range(230)]
    assert e.c.post("/v1/credits/import", json={"format": "csv", "text": "\n".join(lines)}, headers=e.h).status_code == 200
    plain = e.c.get("/v1/credits", headers=e.h).json()
    assert len(plain["credits"]) == 200 and plain["next_cursor"]                              # 230 exist: the client is told there is more
    allp = _all(e, "/v1/credits", "credits", limit=50)
    assert len(allp) == 230 and len({c["id"] for c in allp}) == 230
    dates = [c["date"] for c in allp]
    assert dates == sorted(dates, reverse=True)
    assert len(_all(e, "/v1/credits", "credits", limit=1000)) == 230
