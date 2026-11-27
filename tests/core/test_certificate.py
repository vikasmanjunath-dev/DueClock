import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from dueclock.core import certificate as cert
from dueclock.core.api import create_core_app
from dueclock.core.clock import InvoiceFacts, SupplierFacts
from dueclock.core.rates import RateEntry, RateTable
from dueclock.core.rulings import Rulings

SECRET = b"s" * 32
T = RateTable([RateEntry(date(2020, 1, 1), 6.0, True), RateEntry(date(2027, 2, 1), 5.0, True)], date(2027, 3, 1))
INV = InvoiceFacts(date(2027, 1, 1), 100000.0, date(2027, 1, 1), date(2027, 1, 4), False, 30)
SUP = SupplierFacts("MICRO", "MANUFACTURING", date(2024, 1, 1))


def make(**kw):
    return cert.build("Zenith / INV-1", INV, SUP, date(2027, 3, 15), T, kw.get("rulings", Rulings()), SECRET, issued_at="2027-03-15T10:00:00+00:00")


def test_certificate_verifies_and_is_stable():
    c = make()
    v = cert.verify(c, SECRET)
    assert v["ok"] and v["hash_ok"] and v["recomputed"] and v["signature"] == "valid"
    assert c["result"]["interest"] > 0 and make()["content_hash"] == c["content_hash"]


@pytest.mark.parametrize("mutate", [
    lambda c: c["result"].__setitem__("interest", 1.0),
    lambda c: c["inputs"]["invoice"].__setitem__("outstanding", 5.0),
    lambda c: c["rate_table"]["rows"][-1].__setitem__("bank_rate_pct", 1.0),
])
def test_any_edit_is_caught(mutate):
    c = make(); mutate(c)
    v = cert.verify(c, SECRET)
    assert not v["ok"] and not v["hash_ok"]


def test_a_forged_but_rehashed_certificate_fails_the_signature_or_recompute():
    import hashlib
    c = make(); c["result"]["interest"] = 1.0
    body = {k: v for k, v in c.items() if k not in ("content_hash", "signature")}
    c["content_hash"] = hashlib.sha256(cert._canon(body)).hexdigest()
    v = cert.verify(c, SECRET)
    assert not v["ok"] and v["signature"] == "INVALID" and not v["recomputed"]
    c2 = {k: v for k, v in c.items() if k != "signature"}                       # unsigned forgery: the recomputation still exposes it
    v2 = cert.verify(c2)
    assert not v2["ok"] and "does not follow from the inputs" in v2["problem"]


def test_wrong_secret_is_invalid_and_no_secret_is_unchecked():
    c = make()
    assert cert.verify(c, b"x" * 32)["signature"] == "INVALID" and not cert.verify(c, b"x" * 32)["ok"]
    assert cert.verify(c)["ok"] and cert.verify(c)["signature"].startswith("unchecked")


def test_rulings_and_rates_travel_with_the_certificate():
    r = Rulings(acceptance_date="use_acceptance", reviewer="A", reviewed_on="2026-12-01")
    c = make(rulings=r)
    assert c["result"]["due_date"] == "2027-01-19" and c["rulings"]["ref"] == r.ref and len(c["rate_table"]["rows"]) == 2 and cert.verify(c, SECRET)["ok"]


def test_malformed_certificate_fails_cleanly():
    assert not cert.verify({"inputs": {}})["ok"]


def test_html_and_cli(tmp_path, capsys):
    c = make()
    assert "Calculation certificate" in cert.render_html(c) and c["content_hash"] in cert.render_html(c)
    p = tmp_path / "c.json"; p.write_text(json.dumps(c))
    assert cert.main(["verify", str(p)]) == 0
    c["result"]["interest"] = 2.0; p.write_text(json.dumps(c))
    assert cert.main(["verify", str(p)]) == 1


def test_api_and_owner_screen_issue_verifiable_certificates(tmp_path):
    app = create_core_app(str(tmp_path), today_fn=lambda: date(2027, 1, 20), token_secret=SECRET)
    c = TestClient(app, follow_redirects=False)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2024-01-10"}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [dict(guid="a", invoice_number="I1", invoice_date="2026-12-01", delivery_date="2026-12-01", buyer_name="Zenith", amount=100000, pending_amount=100000)]}, headers=h)
    iid = c.get("/v1/invoices", headers=h).json()["invoices"][0]["id"]
    got = c.get(f"/v1/invoices/{iid}/certificate", headers=h).json()
    assert cert.verify(got, SECRET)["ok"] and got["result"]["interest"] > 0
    assert c.get(f"/v1/invoices/{iid}/certificate").status_code == 401 and c.get("/v1/invoices/nope/certificate", headers=h).status_code == 404
