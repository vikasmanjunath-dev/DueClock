import xml.etree.ElementTree as ET

import pytest
from datetime import date, timedelta

from fastapi.testclient import TestClient

from dueclock.core import charts
from dueclock.core.api import create_core_app
from dueclock.core.clock import InvoiceFacts, SupplierFacts, evaluate
from dueclock.core.rates import RateEntry, RateTable
from dueclock.core.rulings import Rulings

T = RateTable([RateEntry(date(2020, 1, 1), 4.0, True)], date(2027, 6, 1))
SUP = SupplierFacts("MICRO", "MANUFACTURING", date(2020, 1, 1))


def test_clock_series_is_monotone_hits_each_rest_and_matches_the_engine():
    f, due, today = InvoiceFacts(date(2027, 1, 1), 100000.0, date(2027, 1, 1)), date(2027, 1, 16), date(2027, 3, 1)
    pts, today_off, rests = charts.clock_series(lambda d: evaluate(f, SUP, d, T, rulings=Rulings()).interest, due, today)
    ys = [y for _, y in pts]
    assert ys == sorted(ys) and pts[0] == (0, 0.0) and today_off == 44 and rests[:2] == [30, 60]
    assert dict(pts)[30] == 1000.0 and dict(pts)[60] == 2010.0 and len(pts) <= 80


def test_svg_is_well_formed_escaped_and_marks_today():
    svg = charts.interest_clock_svg([(0, 0.0), (30, 1000.0), (60, 2010.0)], 30, [30, 60], 'Title <b>"x"</b>')
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg") and "<b>" not in svg and "today: ₹1,000" in svg and "polyline" in svg and "script" not in svg and "style=" not in svg
    assert charts.interest_clock_svg([(0, 0.0)], 0, []) == "" and "polyline" in charts.interest_clock_svg([(0, 0.0), (10, 0.0)], 5, [])


def make(tmp_path, records):
    app = create_core_app(str(tmp_path), today_fn=lambda: date(2027, 3, 1))
    c = TestClient(app, follow_redirects=False)
    _, key = app.state.control.create_tenant("Acme Castings")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme Castings", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": records}, headers=h)
    c.post("/app/login", content=f"key={key}", headers={"content-type": "application/x-www-form-urlencoded"})
    return app, c, h


R = [dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith", amount=100000, pending_amount=100000),
     dict(guid="b", invoice_number="I2", invoice_date="2027-02-25", delivery_date="2027-02-25", buyer_name="Kaveri", amount=50000, pending_amount=50000)]


def test_invoice_page_shows_the_interest_clock_only_when_it_applies(tmp_path):
    app, c, h = make(tmp_path, R)
    ids = {i["invoice_number"]: i["id"] for i in c.get("/v1/invoices", headers=h).json()["invoices"]}
    late = c.get(f"/app/invoices/{ids['I1']}").text
    assert "Interest clock" in late and "<svg" in late and "today: ₹" in late
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "TRADING"}, headers=h)
    assert "Interest clock" not in c.get(f"/app/invoices/{ids['I1']}").text


def test_report_api_and_page(tmp_path):
    app, c, h = make(tmp_path, R)
    r = c.get("/v1/report", headers=h).json()
    assert r["company"] == "Acme Castings" and r["headline"]["outstanding"] == 150000 and r["headline"]["overdue"] == 100000 and r["headline"]["invoices"] == 2
    assert r["top_overdue"][0]["invoice"] == "Zenith / I1" and r["basis"]["rule_set"] == "msmed-2006" and "payment_allocation" in r["basis"]["rulings_open"] and r["basis"]["rates_confirmed"] is False
    assert c.get("/v1/report").status_code == 401
    page = c.get("/app/report").text
    for needle in ("Receivables report: Acme Castings", "Ageing", "Largest balances", "Year-end position", "How the numbers were reached", "Save as PDF", "Legal questions still open"):
        assert needle in page
    assert "@media print" in page and 'href="/app/report"' in page
    assert c.get("/app/report").headers["content-security-policy"].startswith("default-src 'none'")


@pytest.mark.parametrize("today,anchor", [(20, "start"), (330, "end")])
def test_the_today_label_stays_inside_the_picture(today, anchor):
    from dueclock.core import charts
    svg = charts.interest_clock_svg([(d, d * 500.0) for d in range(0, 361, 10)], today, [30, 60], "t")
    assert f'text-anchor="{anchor}" font-size="11" class="today"' in svg
