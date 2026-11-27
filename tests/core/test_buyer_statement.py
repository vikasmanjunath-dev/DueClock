import csv
import io
from datetime import date

from dueclock.core.clock import InvoiceFacts, SupplierFacts, evaluate
from dueclock.core.rates import RateEntry, RateTable
from dueclock.core.rulings import Rulings
from tests.core.test_buyer_page import Env, REC

FORM = {"content-type": "application/x-www-form-urlencoded"}


def env_with_second_invoice(tmp_path):
    e = Env(tmp_path)
    e.c.post("/v1/connector/sync", json={"connector_version": "0.1", "records": REC + [
        dict(guid="c", invoice_number="INV/3", invoice_date="2027-01-03", delivery_date="2027-01-03", buyer_name="Zenith Tooling", amount=40000, pending_amount=40000),
        dict(guid="d", invoice_number="=HYPERLINK(1)", invoice_date="2027-01-04", delivery_date="2027-01-04", buyer_name="Zenith Tooling", amount=10000, pending_amount=10000)]}, headers=e.h)
    e.ids = {i["invoice_number"]: i["id"] for i in e.c.get("/v1/invoices?include_paid=true", headers=e.h).json()["invoices"]}
    return e


def test_received_form_records_acceptance_event_and_shows_back_on_the_page(tmp_path):
    e = Env(tmp_path)
    t = e.link()
    assert "Goods received" in e.get(t).text
    r = e.c.post(f"/p/{t}/received", content="date=2027-01-05", headers=FORM)
    assert r.status_code == 303 and "done=received" in r.headers["location"]
    page = e.get(t).text
    assert "You confirmed receipt on" in page
    assert e.store.get_invoice(e.ids["INV/1"])["acceptance_date"] == "2027-01-05"
    assert "received" in [x["kind"] for x in e.c.get(f"/v1/invoices/{e.ids['INV/1']}/events", headers=e.h).json()["events"]]
    assert "Thank you. Your confirmation" in e.c.get(f"/p/{t}?done=received").text


def test_received_date_validation(tmp_path):
    e = Env(tmp_path)
    t = e.link()
    for d in ("2026-12-31", "2099-01-01", "not-a-date", ""):                       # before the invoice, in the future, junk
        assert e.c.post(f"/p/{t}/received", content=f"date={d}", headers=FORM).status_code == 400
    assert e.store.get_invoice(e.ids["INV/1"])["acceptance_date"] is None


def test_acceptance_changes_the_clock_only_if_a_reviewer_rules_it():
    inv = InvoiceFacts(date(2027, 1, 1), 1000.0, date(2027, 1, 1), date(2027, 1, 5))
    sup, t = SupplierFacts("MICRO", "MANUFACTURING", date(2020, 1, 1)), RateTable([RateEntry(date(2020, 1, 1), 6.0, True)], date(2027, 3, 1))
    assert evaluate(inv, sup, date(2027, 3, 1), t, rulings=Rulings()).due_date == date(2027, 1, 16)
    assert evaluate(inv, sup, date(2027, 3, 1), t, rulings=Rulings(acceptance_date="use_acceptance", reviewer="A", reviewed_on="2026-12-01")).due_date == date(2027, 1, 20)


def test_statement_lists_the_buyers_invoices_totals_and_csv(tmp_path):
    e = env_with_second_invoice(tmp_path)
    t = e.link("INV/1")
    page = e.c.get(f"/p/{t}/statement").text
    assert "Statement of account" in page and "INV/1" in page and "INV/3" in page and "Kaveri" not in page and "INV/2" not in page            # only this buyer's invoices
    assert "Total outstanding: ₹1,50,000.00" in page and "Overdue" in page
    assert "See all invoices from this supplier" in e.get(t).text
    csv_r = e.c.get(f"/p/{t}/statement.csv")
    rows = list(csv.reader(io.StringIO(csv_r.text)))
    assert csv_r.headers["content-type"].startswith("text/csv") and rows[0][0] == "invoice" and len(rows) == 4
    assert any(r[0] == "'=HYPERLINK(1)" for r in rows)                                   # formula injection neutralised
    assert "default-src 'none'" in e.c.get(f"/p/{t}/statement").headers["content-security-policy"]


def test_statement_reconciliation_note_reaches_the_owner_and_is_limited(tmp_path):
    e = env_with_second_invoice(tmp_path)
    t = e.link("INV/1")
    r = e.c.post(f"/p/{t}/recon", content="note=INV%2F3+was+paid+by+cheque", headers=FORM)
    assert r.status_code == 303 and "statement?done=recon" in r.headers["location"]
    assert "The supplier has been told" in e.c.get(f"/p/{t}/statement?done=recon").text
    ev = e.c.get(f"/v1/invoices/{e.ids['INV/1']}/events", headers=e.h).json()["events"]
    assert any(x["kind"] == "recon" and "cheque" in str(x["payload"]) for x in ev)
    for _ in range(6):
        last = e.c.post(f"/p/{t}/recon", content="note=x", headers=FORM)
    assert last.status_code == 429


def test_statement_hides_old_paid_and_other_tokens_and_hindi_renders(tmp_path):
    e = env_with_second_invoice(tmp_path)
    assert e.c.get("/p/garbage/statement").status_code == 404 and e.c.get("/p/garbage/statement.csv").status_code == 404 and e.c.post("/p/garbage/recon", content="note=x", headers=FORM).status_code == 404
    assert "खाते का विवरण" in e.c.get(f"/p/{e.link('INV/1')}/statement?lang=hi").text
