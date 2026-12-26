"""E01: the next-reminder column says why nothing is going out, instead of naming a step that will not be sent."""
import pytest

from tests.core.test_reminders import Env, at, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def page(e):
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    return e.c.get("/app").text


def test_without_consent_nothing_is_due(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")], optin=False)
    text = page(e)
    assert "Waiting for consent" in text and "due now" not in text


@pytest.mark.parametrize("state,expected", [("paused", "Paused for this invoice"), ("withdrawn", "Stopped: consent withdrawn"), ("disputed", "On hold: disputed"),
                                            ("promised", "On hold until the promised date, 15 Jan 2027")])
def test_each_hold_is_named(tmp_path, state, expected):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    inv = e.invoices()["INV/1"]
    if state == "paused":
        e.store.set_invoice_paused(inv["id"], True)
    elif state == "withdrawn":
        e.store.opt_out(e.store.get_invoice(inv["id"])["buyer_id"], at(2027, 1, 11).isoformat())
    else:
        tok = e.c.post(f"/v1/invoices/{inv['id']}/link", headers=e.h).json()["url"].split("/p/")[1]
        path, body = ("dispute", "reason=Other") if state == "disputed" else ("promise", "date=2027-01-15")
        assert e.c.post(f"/p/{tok}/{path}", content=body, headers=FORM).status_code == 303
    text = page(e)
    assert expected in text and "due now" not in text
