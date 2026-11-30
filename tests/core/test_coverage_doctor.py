from datetime import date

from dueclock.core.clock import InvoiceFacts, SupplierFacts, evaluate
from dueclock.core.coverage_doctor import diagnose
from dueclock.core.rates import RateEntry, RateTable
from dueclock.core.rulings import Rulings

T = RateTable([RateEntry(date(2020, 1, 1), 6.0, True)], date(2027, 3, 1))
INV = InvoiceFacts(date(2027, 1, 1), 100000.0, date(2027, 1, 1))


def codes(cat, act, reg=date(2024, 1, 1), inv=INV, **kw):
    r = evaluate(inv, SupplierFacts(cat, act, reg), date(2027, 3, 1), T, rulings=kw.pop("rulings", Rulings()))
    return [f["code"] for f in diagnose(r.to_dict(), {"category": cat, "activity": act})]


def test_each_reason_gets_a_finding():
    assert codes("MICRO", "TRADING") == ["TRADER"]
    assert codes("MEDIUM", "MANUFACTURING") == ["SIZE"]
    assert codes("UNKNOWN", "UNKNOWN") == ["PROFILE"]
    assert "REG_MISSING" in codes("MICRO", "MANUFACTURING", reg=None)
    assert "REG_AFTER" in codes("MICRO", "MANUFACTURING", reg=date(2027, 6, 1))


def test_ruled_registration_exclusion_is_explained():
    r = evaluate(INV, SupplierFacts("MICRO", "MANUFACTURING", date(2027, 6, 1)), date(2027, 3, 1), T,
                 rulings=Rulings(registered_after_supply="not_covered", reviewer="A", reviewed_on="2026-12-01"))
    assert [f["code"] for f in diagnose(r.to_dict(), {})] == ["REGISTRATION"]


def test_plain_covered_invoice_explains_the_15_day_default_and_agreement_flags():
    assert "NO_AGREEMENT" in codes("MICRO", "MANUFACTURING")
    capped = evaluate(InvoiceFacts(date(2027, 1, 1), 1000.0, date(2027, 1, 1), None, True, 60), SupplierFacts("MICRO", "MANUFACTURING", date(2024, 1, 1)), date(2027, 3, 1), T, rulings=Rulings())
    c = [f["code"] for f in diagnose(capped.to_dict(), {})]
    assert "CAP" in c and "NO_AGREEMENT" not in c
    ok = evaluate(InvoiceFacts(date(2027, 1, 1), 1000.0, date(2027, 1, 1), None, True, 30), SupplierFacts("MICRO", "MANUFACTURING", date(2024, 1, 1)), date(2027, 3, 1), T, rulings=Rulings())
    assert [f["code"] for f in diagnose(ok.to_dict(), {})] == ["OK"]


def test_findings_always_have_text_and_a_known_level():
    for args in (("MICRO", "TRADING"), ("UNKNOWN", "UNKNOWN"), ("MICRO", "MANUFACTURING")):
        r = evaluate(INV, SupplierFacts(*args, date(2024, 1, 1)), date(2027, 3, 1), T, rulings=Rulings())
        for f in diagnose(r.to_dict(), {"category": args[0]}):
            assert f["title"] and f["why"] and f["level"] in ("ok", "info", "warn", "bad")


def test_api_invoice_carries_the_doctor(tmp_path):
    from fastapi.testclient import TestClient
    from dueclock.core.api import create_core_app
    app = create_core_app(str(tmp_path), today_fn=lambda: date(2027, 1, 20))
    c = TestClient(app)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "TRADING"}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", buyer_name="B", amount=1000, pending_amount=1000)]}, headers=h)
    inv = c.get("/v1/invoices", headers=h).json()["invoices"][0]
    assert inv["coverage_doctor"][0]["code"] == "TRADER" and inv["coverage_doctor"][0]["where"] == "settings"
