import base64
import csv
import io
import json
import zipfile
from datetime import date

from dueclock.core import treds as TR
from tests.core.test_reminders import Env, rec

TODAY = date(2027, 1, 11)
SUP = {"gstin": "27AAPFU0939F1ZV", "udyam_number": "UDYAM-KA-03-0012345"}
GOOD = {"invoice_number": "A-1", "buyer": "Zenith", "buyer_gstin": "27AAPFU0939F1ZV", "invoice_date": "2027-01-05", "delivery_date": "2027-01-06", "due_date": "2027-02-04", "outstanding": 50000.0, "amount": 50000.0,
        "status": "OPEN", "acceptance_date": None, "evidence_kinds": ["POD"], "open_problems": False}


def test_each_condition_blocks_with_its_own_reason():
    assert TR.assess(GOOD, SUP, TODAY) == {"eligible": True, "reasons": [], "questions": TR.assess(GOOD, SUP, TODAY)["questions"]} and len(TR.assess(GOOD, SUP, TODAY)["questions"]) == 2
    cases = [({"outstanding": 0.0}, "Nothing is outstanding"), ({"status": "PAID"}, "Nothing is outstanding"), ({"status": "DISPUTED"}, "disputed"), ({"outstanding": 9999.0}, "minimum size"),
             ({"due_date": "2027-01-15"}, "due within 7 days"), ({"due_date": "2027-01-01"}, "Already due"), ({"due_date": "2027-06-30"}, "longer than 120"), ({"buyer_gstin": None}, "buyer's GSTIN"),
             ({"buyer_gstin": "27AAPFU0939F1ZX"}, "buyer's GSTIN"), ({"evidence_kinds": ["PO", "AGREEMENT"]}, "No proof of delivery"), ({"open_problems": True}, "e-way bill")]
    for change, word in cases:
        r = TR.assess({**GOOD, **change}, SUP, TODAY)
        assert not r["eligible"] and any(word in x for x in r["reasons"]) and r["questions"] == [], change
    assert any("own GSTIN" in x for x in TR.assess(GOOD, {**SUP, "gstin": "bad"}, TODAY)["reasons"]) and any("Udyam" in x for x in TR.assess(GOOD, {**SUP, "udyam_number": None}, TODAY)["reasons"])
    assert TR.assess({**GOOD, "outstanding": 5000.0}, SUP, TODAY, min_amount=1000)["eligible"] and TR.assess({**GOOD, "evidence_kinds": ["EWAY_BILL"]}, SUP, TODAY)["eligible"]


def test_package_contents_guard_and_disclaimer():
    z = zipfile.ZipFile(io.BytesIO(TR.package([GOOD, {**GOOD, "invoice_number": "=cmd", "buyer": "=Evil", "outstanding": 1.0}], SUP, TODAY)))
    assert sorted(z.namelist()) == ["README.txt", "eligibility.json", "invoices.csv"]
    rows = list(csv.reader(io.StringIO(z.read("invoices.csv").decode())))
    assert rows[0] == TR.COLUMNS and len(rows) == 2 and rows[1][4] == "A-1" and rows[1][8] == "30" and rows[1][10] == "50000.00"
    rep = json.loads(z.read("eligibility.json"))
    assert rep["as_of"] == "2027-01-11" and [i["eligible"] for i in rep["invoices"]] == [True, False]
    assert "NOT VERIFIED" in z.read("README.txt").decode() and "not financial advice" in z.read("README.txt").decode()
    z2 = zipfile.ZipFile(io.BytesIO(TR.package([{**GOOD, "buyer": "=Evil", "invoice_number": "@x"}], SUP, TODAY)))
    assert "'=Evil" in z2.read("invoices.csv").decode() and "'@x" in z2.read("invoices.csv").decode()


def test_api_and_owner_screen(tmp_path):
    e = Env(tmp_path, records=[{**rec(1, date_="2027-01-05", amount=50000), "buyer_gstin": "27AAPFU0939F1ZV"}, rec(2, date_="2026-12-01", amount=60000)])
    e.c.put("/v1/supplier", json={"business_name": "Precision", "category": "MICRO", "activity": "MANUFACTURING", "gstin": "27AAPFU0939F1ZV", "udyam_number": "UDYAM-KA-03-0012345"}, headers=e.h)
    one = e.invoices()["INV/1"]["id"]
    r = e.c.get("/v1/treds/eligibility", headers=e.h).json()
    by = {i["invoice"]: i for i in r["invoices"]}
    assert r["total"] == 2 and not by["INV/1"]["eligible"] and "No proof of delivery" in " ".join(by["INV/1"]["reasons"]) and not by["INV/2"]["eligible"]
    e.c.post(f"/v1/invoices/{one}/evidence", json={"kind": "POD", "filename": "p.pdf", "content_base64": base64.b64encode(b"%PDF-1.4 x").decode()}, headers=e.h)
    assert {i["invoice"]: i["eligible"] for i in e.c.get("/v1/treds/eligibility", headers=e.h).json()["invoices"]} == {"INV/1": True, "INV/2": False}
    z = zipfile.ZipFile(io.BytesIO(e.c.get("/v1/treds/package.zip", headers=e.h).content))
    assert z.read("invoices.csv").decode().count("\n") == 2 and any(a["action"] == "treds.package" for a in e.store.audit_entries())
    assert e.c.get("/v1/treds/package.zip").status_code == 401
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers={"content-type": "application/x-www-form-urlencoded"})
    page = e.c.get("/app/treds").text
    assert "1 of 2 open invoices look ready" in page and "Not verified against any platform" in page and "<b>Ready</b>" in page
    assert e.c.get("/app/treds.zip").headers["content-type"] == "application/zip"
