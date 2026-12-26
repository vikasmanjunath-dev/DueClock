"""G09: the owner prints or saves a statement of what one buyer owes, and can ring them from the page."""
import re

from tests.core.test_reminders import Env, rec

FORM = {"content-type": "application/x-www-form-urlencoded"}


def business(tmp_path, **kw):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10"), rec(2, date_="2027-01-05", amount=50000, pending=20000), rec(3, buyer="Other Buyer"), rec(4, pending=0)], **kw)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    e.buyer = next(r["buyer_id"] for r in e.store.list_invoices(True) if r["invoice_number"] == "INV/1")
    return e


def test_the_statement_lists_only_what_this_buyer_still_owes(tmp_path):
    e = business(tmp_path)
    page = e.c.get(f"/app/buyers/{e.buyer}/statement").text.split("<main", 1)[1]
    assert "Statement of account" in page and "INV/1" in page and "INV/2" in page and "INV/3" not in page and "INV/4" not in page
    assert "Total still owed: ₹1,20,000.00" in page and "of which ₹1,00,000.00 is past its due date" in page and "interest" not in page.lower()


def test_the_csv_matches(tmp_path):
    e = business(tmp_path)
    r = e.c.get(f"/app/buyers/{e.buyer}/statement.csv")
    assert r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert len(lines) == 3 and lines[1].startswith("INV/1,2026-09-10,") and ",100000.00,OVERDUE," in lines[1] and ",20000.00,OPEN,0" in lines[2]


def test_the_page_offers_a_call_and_the_statement(tmp_path):
    e = business(tmp_path)
    page = e.c.get(f"/app/buyers/{e.buyer}").text
    assert '<a href="tel:+919845012345">Call +91 98450 12345</a>' in page and f'href="/app/buyers/{e.buyer}/statement"' in page


def test_strangers_and_unknown_buyers_get_nothing(tmp_path):
    e = business(tmp_path)
    assert e.c.get("/app/buyers/nope/statement").status_code == 404 and e.c.get("/app/buyers/nope/statement.csv").status_code == 404
    _, key = e.app.state.control.create_tenant("Other Works")
    e.c.post("/app/login", content="key=" + key, headers=FORM)
    assert e.c.get(f"/app/buyers/{e.buyer}/statement").status_code == 404 and e.c.get(f"/app/buyers/{e.buyer}/statement.csv").status_code == 404
    e.c.cookies.clear()
    assert e.c.get(f"/app/buyers/{e.buyer}/statement", follow_redirects=False).status_code == 303
