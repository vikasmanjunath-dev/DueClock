"""Leap day, month ends and both sides of the financial year, through every read path; and bank lines give the same balances in any order."""
import pytest

from tests.core.test_reminders import Env, at, rec

DAYS = ["2028-02-28", "2028-02-29", "2028-03-01", "2027-03-31", "2027-04-01", "2027-12-31", "2028-01-01"]
RECORDS = [rec(1, date_="2027-03-16"), rec(2, date_="2027-03-31"), rec(3, date_="2028-02-14"), rec(4, date_="2028-02-29"), rec(5, date_="2027-12-31")]


@pytest.mark.parametrize("day", DAYS)
def test_every_read_path_answers_on_calendar_edges(tmp_path, day):
    y, m, d = map(int, day.split("-"))
    e = Env(tmp_path, records=[r for r in RECORDS if r["invoice_date"] <= day] or RECORDS[:1], optin=False)
    e.now = at(max(y, 2027), m, d) if day >= "2027-04-01" else at(y, m, d)
    for path in ("/v1/invoices", "/v1/analytics", "/v1/worklist", "/v1/report", "/v1/forecast", "/v1/predictions"):
        r = e.c.get(path, headers=e.h)
        assert r.status_code == 200, (path, day, r.text[:200])
    for i in e.invoices().values():
        assert e.c.get(f"/v1/invoices/{i['id']}/explanation", headers=e.h).status_code in (200, 404)
        assert e.c.post(f"/v1/invoices/{i['id']}/link", headers=e.h).status_code == 200


def test_the_same_bank_lines_give_the_same_matches_in_any_order(tmp_path):
    lines = ["18/01/27,UPI/412345678901/ZENITH/INV/1,412345678901,400.00", "19/01/27,UPI/412345678902/ZENITH/INV/2,412345678902,300.00",
             "20/01/27,UPI/412345678903/ZENITH/INV/1,412345678903,600.00"]

    def run(order, name):
        e = Env(tmp_path / name, records=[rec(1, amount=1000), rec(2, amount=300)], optin=False)
        e.now = at(2027, 1, 25)
        text = "Date,Narration,Chq/Ref No,Deposit Amt\n" + "".join(lines[i] + "\n" for i in order)
        assert e.c.post("/v1/credits/import", json={"format": "csv", "text": text}, headers=e.h).status_code == 200
        credits = e.c.get("/v1/credits", headers=e.h).json()["credits"]
        return sorted((c["utr"], c["status"], c["matched_paise"] if "matched_paise" in c else c.get("matched")) for c in credits), \
            sorted((i["invoice_number"], i["outstanding"]) for i in e.invoices().values())

    first = run((0, 1, 2), "a")
    assert first == run((2, 1, 0), "b") == run((1, 2, 0), "c")
    assert all(o >= 0 for _, o in first[1])
