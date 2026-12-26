"""T-083: times are stored in UTC and shown in India, including the hours when the two dates differ."""
import os
import time

import pytest

from dueclock.core.store import ist_date, ist_stamp
from tests.core.test_reminders import Env, at, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


@pytest.mark.parametrize("utc,day,stamp", [("2027-01-11T18:29:59+00:00", "2027-01-11", "2027-01-11 23:59"), ("2027-01-11T18:30:00+00:00", "2027-01-12", "2027-01-12 00:00"),
                                           ("2027-12-31T23:30:00+00:00", "2028-01-01", "2028-01-01 05:00"), ("2027-01-11T18:30:00", "2027-01-12", "2027-01-12 00:00")])
def test_the_indian_date_and_time_of_a_utc_stamp(utc, day, stamp):
    assert (ist_date(utc), ist_stamp(utc)) == (day, stamp)


def test_plain_dates_and_nothing_are_left_alone():
    assert (ist_date("2027-01-11"), ist_stamp("2027-01-11"), ist_date(""), ist_stamp(None)) == ("2027-01-11", "2027-01-11", "", "")


@pytest.mark.parametrize("zone", ["UTC", "Asia/Kolkata", "America/Los_Angeles"])
def test_owner_and_buyer_pages_show_the_indian_day_whatever_the_server_zone(tmp_path, monkeypatch, zone):
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        e = Env(tmp_path, records=[rec(1)])
        e.now = at(2027, 1, 11, 19, 0)                      # 00:30 on 12 January in India
        iid = e.invoices()["INV/1"]["id"]
        tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
        assert e.c.post(f"/p/{tok}/dispute", content="reason=Other", headers=FORM).status_code == 303
        assert "12 Jan 2027" in e.c.get(f"/p/{tok}").text
        e.store.opt_out(e.store.get_invoice(iid)["buyer_id"], e.now.isoformat(timespec="seconds"))
        e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
        page = e.c.get(f"/app/invoices/{iid}").text
        assert "Consent was withdrawn on 12 Jan 2027" in page and "12 Jan 2027 00:30" in page
    finally:
        monkeypatch.undo()
        time.tzset()
