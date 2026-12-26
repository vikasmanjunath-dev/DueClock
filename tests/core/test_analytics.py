from datetime import date

import pytest
from fastapi.testclient import TestClient

from dueclock.core import analytics as A
from dueclock.core.api import create_core_app
from dueclock.core.clock import InvoiceFacts, SupplierFacts
from dueclock.core.rates import RateEntry, RateTable

T = RateTable([RateEntry(date(2020, 1, 1), 6.0, True)], date(2027, 6, 1))
SUP = SupplierFacts("MICRO", "MANUFACTURING", date(2020, 1, 1))


def view(buyer, out, overdue, amount=None, inv="2027-01-01", interest=0.0, covered=True):
    return {"buyer_name": buyer, "outstanding": out, "amount": amount or out, "invoice_date": inv, "clock": {"overdue_days": overdue, "interest": interest, "covered": covered}}


def test_ageing_buckets_and_shares():
    vs = [view("A", 100, -5), view("A", 200, 10), view("B", 300, 45), view("C", 400, 75), view("D", 1000, 200), view("E", 0, 50)]
    b = {x["key"]: x for x in A.ageing(vs)}
    assert [b[k]["outstanding"] for k in ("not_due", "d1_30", "d31_60", "d61_90", "d90p")] == [100, 200, 300, 400, 1000] and b["d90p"]["share_pct"] == 50.0
    assert sum(x["invoices"] for x in b.values()) == 5                              # fully paid invoice not counted


def test_dso_concentration_and_league():
    vs = [view("A", 600, 40, 1000, "2027-02-10"), view("B", 400, 0, 1000, "2027-03-01"), view("A", 0, 0, 500, "2026-01-01")]
    assert A.dso(vs, date(2027, 3, 31)) == pytest.approx(1000 / 2000 * 90, abs=0.1) and A.dso([], date(2027, 3, 31)) is None
    c = A.concentration(vs)
    assert c["total"] == 1000 and c["top"][0] == {"buyer": "A", "outstanding": 600.0, "share_pct": 60.0} and c["hhi"] == 5200
    lg = A.league(vs)
    assert lg[0]["buyer"] == "A" and lg[0]["overdue"] == 600 and lg[0]["avg_overdue_days"] == 40 and lg[1]["overdue"] == 0


def item(label, buyer, invoice_date, out=1000.0, sup=SUP):
    return {"label": label, "buyer": buyer, "supplier": sup, "facts": InvoiceFacts(invoice_date, out, invoice_date)}


def test_year_end_plan_classifies_each_invoice():
    as_of = date(2027, 3, 1)                                                          # year-end 31 Mar: 30 days away
    its = [item("past", "Zenith", date(2027, 1, 1)), item("crosses", "Zenith", date(2027, 3, 5)), item("within", "Kaveri", date(2027, 3, 20)),
           item("notcov", "X", date(2027, 1, 1), sup=SupplierFacts("MICRO", "TRADING", date(2020, 1, 1))), item("paid", "Y", date(2027, 1, 1), out=0.0)]
    p = A.year_end_plan(its, as_of, T)
    st = {r["invoice"]: r["status"] for r in p["invoices"]}
    assert st == {"past": "PAST_LIMIT", "crosses": "CROSSES_BY_YEAR_END", "within": "WITHIN_LIMIT", "notcov": "NOT_COVERED"} and p["year_end"] == "2027-03-31" and p["days_to_year_end"] == 30
    assert p["totals"]["PAST_LIMIT"] == 1000 and p["buyers_at_risk"][0]["buyer"] == "Zenith" and p["buyers_at_risk"][0]["at_risk"] == 2000 and "Q3" in p["note"]


def test_api_and_owner_page(tmp_path):
    app = create_core_app(str(tmp_path), today_fn=lambda: date(2027, 3, 1))
    c = TestClient(app, follow_redirects=False)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [
        dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="=Zenith", amount=100000, pending_amount=100000),
        dict(guid="b", invoice_number="I2", invoice_date="2027-02-25", delivery_date="2027-02-25", buyer_name="Kaveri", amount=50000, pending_amount=50000)]}, headers=h)
    r = c.get("/v1/analytics", headers=h).json()
    assert r["concentration"]["buyers"] == 2 and r["year_end"]["totals"]["PAST_LIMIT"] == 100000 and r["year_end"]["totals"]["CROSSES_BY_YEAR_END"] == 50000 and r["dso_90_days"] is not None
    assert c.get("/v1/analytics").status_code == 401
    c.post("/app/login", content=f"key={key}", headers={"content-type": "application/x-www-form-urlencoded"})
    page = c.get("/app/insights").text
    assert "Insights" in page and "Year-end position" in page and "Buyer league" in page and "href=\"/app/insights\"" in page
    csv_r = c.get("/app/insights.csv")
    assert csv_r.status_code == 200 and "'=Zenith" in csv_r.text and c.get("/app/insights.csv", headers={}).status_code == 200
