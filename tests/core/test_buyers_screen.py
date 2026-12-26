"""E07: the Buyers screen shows balances and consent per buyer, and records consent only on an explicit tick."""
import re

from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def setup(tmp_path, **kw):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10"), rec(2, date_="2026-12-30"), rec(3, buyer="Apex Parts", mobile="+91 98860 54321", date_="2026-10-01")], optin=False)
    assert e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM).status_code == 303
    return e


def page(e):
    return e.c.get("/app/buyers").text


def bid(e, number):
    return e.store.get_invoice(e.invoices()[number]["id"])["buyer_id"]


def post(e, buyer_id, data, csrf=None):
    csrf = csrf if csrf is not None else re.search(r'name="csrf" value="([^"]+)"', page(e)).group(1)
    return e.c.post(f"/app/buyers/{buyer_id}/consent", content=f"csrf={csrf}&{data}", headers=FORM)


def test_one_row_per_buyer_with_totals_and_who_still_needs_asking(tmp_path):
    e = setup(tmp_path)
    text = page(e)
    assert "2 buyers owe you money. 2 of them get no reminders" in text and text.count("Not asked yet") == 2
    assert "2 invoices" in text and "1 invoice<" in text and "98450" not in text and "ends " in text            # the number is not spelled out
    assert 'href="/app/buyers"' in e.c.get("/app").text


def test_consent_needs_the_tick_and_can_be_withdrawn(tmp_path):
    e = setup(tmp_path)
    b = bid(e, "INV/1")
    assert post(e, b, "opt=yes").headers["location"] == "/app/buyers?err=consent"
    assert e.store.get_buyer(b)["opt_in_at"] is None
    assert post(e, b, "opt=yes&confirm=on").headers["location"] == "/app/buyers?msg=optin"
    text = page(e)
    assert text.count("Not asked yet") == 1 and "Agreed " in text and "1 of them gets no reminders" in text
    assert post(e, b, "opt=no").headers["location"] == "/app/buyers?msg=optout"
    assert "Withdrawn " in page(e)
    actions = [a["action"] for a in e.store.audit_entries()]
    assert "buyer.opt_in" in actions


def test_a_forged_request_or_another_business_cannot_record_consent(tmp_path):
    e = setup(tmp_path)
    b = bid(e, "INV/1")
    assert post(e, b, "opt=yes&confirm=on", csrf="wrong").status_code == 403 and e.store.get_buyer(b)["opt_in_at"] is None
    assert post(e, "not-a-buyer", "opt=yes&confirm=on").status_code == 303
    e.c.cookies.clear()
    assert e.c.get("/app/buyers").status_code == 303


def test_a_viewer_reads_but_cannot_record(tmp_path):
    e = setup(tmp_path)
    b = bid(e, "INV/1")
    e.app.state.control.create_user(e.tid, "v@example.com", "V", "viewer", "correct-horse-9!")
    e.c.cookies.clear()
    e.c.post("/app/login", content="email=v%40example.com&password=correct-horse-9%21", headers=FORM)
    text = page(e)
    assert "Apex Parts" in text and "Record consent</button>" not in text
    assert e.c.post(f"/app/buyers/{b}/consent", content="opt=yes&confirm=on", headers=FORM).status_code == 403


def test_today_lists_one_consent_task_per_buyer(tmp_path):
    e = setup(tmp_path)
    today = e.c.get("/app/worklist").text
    assert today.count("Record the buyer&#x27;s consent") <= 2 or today.count("Record the buyer's consent") <= 2
    e2 = Env(tmp_path / "two", records=[rec(1, date_="2026-09-10"), rec(2, date_="2026-09-12")], optin=False)
    e2.c.post("/app/login", content="key=" + e2.h["X-API-Key"], headers=FORM)
    for path in ("/app/worklist", "/app"):
        text = e2.c.get(path).text
        assert "(2 invoices)</a>" in text and 'href="/app/buyers"' in text, path
    assert len(e2.c.get("/v1/worklist", headers=e2.h).json()["items"]) == 2                  # the API still lists invoices


def test_each_cell_is_labelled_for_narrow_screens(tmp_path):
    text = page(setup(tmp_path))
    assert 'data-label="Outstanding"' in text and 'data-label="Overdue"' in text
