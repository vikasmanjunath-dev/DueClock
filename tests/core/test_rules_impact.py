from datetime import date

import pytest
from fastapi.testclient import TestClient

from dueclock.core import rules
from dueclock.core.api import create_core_app
from dueclock.core.clock import InvoiceFacts, SupplierFacts, compound_interest, evaluate
from dueclock.core.impact import Config, compare
from dueclock.core.rates import RateEntry, RateTable
from dueclock.core.rulings import Rulings

T = RateTable([RateEntry(date(2020, 1, 1), 6.0, True), RateEntry(date(2027, 2, 1), 5.0, True)], date(2027, 3, 1))
SUP = SupplierFacts("MICRO", "MANUFACTURING", date(2020, 1, 1))
INV = InvoiceFacts(date(2027, 1, 1), 100000.0, date(2027, 1, 1))


def test_ruleset_selection_by_supply_date():
    old, new = rules.RuleSet("old", date(2006, 10, 2)), rules.RuleSet("new", date(2030, 1, 1), no_agreement_days=10, max_agreement_days=60, interest_multiplier=4)
    sets = (old, new)
    assert rules.ruleset_for(date(2029, 12, 31), sets).id == "old" and rules.ruleset_for(date(2030, 1, 1), sets).id == "new"
    assert rules.ruleset_for(date(1999, 1, 1), sets).id == "old"                  # before the first row: the first applies


def test_engine_reads_the_rule_set_and_reports_it():
    r = evaluate(INV, SUP, date(2027, 3, 1), T, rulings=Rulings())
    assert r.ruleset_id == "msmed-2006" and r.effective_days == 15 and "rule set msmed-2006" in r.trace
    new = rules.RuleSet("hypothetical", date(2027, 1, 1), no_agreement_days=10, max_agreement_days=60, interest_multiplier=4, rest_days=30)
    r2 = evaluate(INV, SUP, date(2027, 3, 1), T, rulings=Rulings(), ruleset=new)
    assert r2.effective_days == 10 and r2.annual_interest_rate_pct == pytest.approx(r.annual_interest_rate_pct / 3 * 4) and r2.interest > r.interest and r2.ruleset_id == "hypothetical"
    agreed = InvoiceFacts(date(2027, 1, 1), 1000.0, date(2027, 1, 1), None, True, 60)
    assert evaluate(agreed, SUP, date(2027, 3, 1), T, rulings=Rulings(), ruleset=new).effective_days == 60


def test_rest_days_parameter():
    assert compound_interest(1000.0, 60, 12.0, 30) != compound_interest(1000.0, 60, 12.0, 20)


def test_impact_report_lists_only_what_changes():
    items = [("A / 1", INV, SUP), ("B / 2", InvoiceFacts(date(2026, 12, 1), 50000.0, date(2026, 12, 1)), SupplierFacts("MICRO", "TRADING", date(2020, 1, 1)))]
    a = Config(T, Rulings())
    same = compare(items, a, a, date(2027, 3, 31))
    assert same["changed"] == 0 and same["interest_change"] == 0
    through = compare(items, a, Config(T, Rulings(rate_policy="through_period", reviewer="A", reviewed_on="2026-12-01")), date(2027, 3, 31))
    assert through["changed"] == 1 and through["details"][0]["invoice"] == "A / 1" and through["interest_change"] < 0       # rate cut mid-period lowers interest
    higher = compare(items, a, Config(RateTable([RateEntry(date(2020, 1, 1), 8.0, True)], date(2027, 3, 1))), date(2027, 3, 31))
    assert higher["details"][0]["interest_change"] > 0


def test_impact_api(tmp_path):
    app = create_core_app(str(tmp_path), today_fn=lambda: date(2027, 3, 31))
    c = TestClient(app)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith", amount=100000, pending_amount=100000)]}, headers=h)
    r = c.post("/v1/impact", json={"rates": [{"effective_from": "2020-01-01", "bank_rate_pct": 9.0}]}, headers=h).json()
    assert r["invoices"] == 1 and r["changed"] == 1 and r["interest_change"] > 0
    assert c.post("/v1/impact", json={"rulings": {"rate_policy": "weekly"}}, headers=h).status_code == 422
    assert c.post("/v1/impact", json={}, headers=h).json()["changed"] == 0 and c.post("/v1/impact", json={}).status_code == 401
