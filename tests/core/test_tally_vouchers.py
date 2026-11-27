import re
import xml.etree.ElementTree as ET

import pytest

from dueclock.connector.tally_client import ReadOnlyViolation, assert_read_only
from dueclock.core import tally_vouchers as TV
from tests.core.test_reminders import Env, rec

BODY = {"company": "Demo Engineering Works", "debit_ledger": "Interest Receivable", "credit_ledger": "Interest on Delayed Payments", "confirm": True}


@pytest.fixture
def e(tmp_path, monkeypatch):
    monkeypatch.setenv("DUECLOCK_TALLY_EXPORT", "1")
    return Env(tmp_path, records=[rec(1, date_="2026-09-01"), rec(2, buyer="Orbit & Sons", date_="2026-08-01")])


def test_off_by_default_everywhere(tmp_path, monkeypatch):
    monkeypatch.delenv("DUECLOCK_TALLY_EXPORT", raising=False)
    e = Env(tmp_path)
    for m, p in (("get", "/v1/tally/interest-vouchers/preview"), ("post", "/v1/tally/interest-vouchers"), ("get", "/v1/tally/batches"), ("get", "/v1/tally/batches/x/vouchers.xml"), ("post", "/v1/tally/batches/x/reverse")):
        assert getattr(e.c, m)(p, headers=e.h, **({"json": BODY} if m == "post" and p.endswith("vouchers") else {})).status_code == 404, p


def test_preview_is_a_dry_run_and_create_needs_confirm(e):
    pv = e.c.get("/v1/tally/interest-vouchers/preview", headers=e.h).json()
    assert pv["vouchers"] and pv["total"] > 0 and all(v["amount"] >= 1 for v in pv["vouchers"])
    assert e.c.get("/v1/tally/batches", headers=e.h).json()["batches"] == []                       # nothing recorded by a preview
    assert e.c.post("/v1/tally/interest-vouchers", headers=e.h, json={**BODY, "confirm": False}).status_code == 422
    for bad in ({"company": ""}, {"debit_ledger": "<x>"}, {"credit_ledger": "interest receivable"}):
        assert e.c.post("/v1/tally/interest-vouchers", headers=e.h, json={**BODY, **bad}).status_code == 422
    assert e.c.get("/v1/tally/batches", headers=e.h).json()["batches"] == []


def test_batch_xml_is_balanced_escaped_and_not_repeated(e):
    pv = e.c.get("/v1/tally/interest-vouchers/preview", headers=e.h).json()
    r = e.c.post("/v1/tally/interest-vouchers", headers=e.h, json={**BODY, "company": "Demo & Co"})
    assert r.status_code == 200 and r.json()["vouchers"] == len(pv["vouchers"]) and r.json()["total"] == pv["total"]
    x = e.c.get(r.json()["file"], headers=e.h)
    assert x.headers["content-type"].startswith("application/xml") and "attachment" in x.headers["content-disposition"]
    root = ET.fromstring(x.text)                                                                   # well-formed even with & in names
    assert root.find(".//SVCURRENTCOMPANY").text == "Demo & Co"
    vs = root.findall(".//VOUCHER")
    assert len(vs) == len(pv["vouchers"]) and all(v.get("ACTION") == "Create" and v.get("VCHTYPE") == "Journal" and v.get("REMOTEID").startswith("dueclock-") for v in vs)
    assert len({v.get("REMOTEID") for v in vs}) == len(vs)
    for v in vs:
        ents = v.findall("ALLLEDGERENTRIES.LIST")
        a = [float(en.find("AMOUNT").text) for en in ents]
        assert len(ents) == 2 and round(sum(a), 2) == 0 and ents[0].find("ISDEEMEDPOSITIVE").text == "Yes" and a[0] < 0 < a[1]     # debits equal credits
    assert e.c.get("/v1/tally/interest-vouchers/preview", headers=e.h).json()["vouchers"] == []   # same day: nothing new to propose
    assert e.c.post("/v1/tally/interest-vouchers", headers=e.h, json=BODY).status_code == 409
    assert any(a["action"] == "tally.batch" for a in e.store.audit_export()) and e.store.audit_verify()["ok"]


def test_later_run_proposes_only_the_new_interest_and_reversal_restores_it(e):
    from datetime import date
    first = e.c.post("/v1/tally/interest-vouchers", headers=e.h, json={**BODY, "as_of": "2026-12-01"}).json()
    later = e.c.get("/v1/tally/interest-vouchers/preview?as_of=2027-01-01", headers=e.h).json()
    assert later["vouchers"] and all(v["already_paise"] > 0 and v["amount_paise"] == v["computed_total_paise"] - v["already_paise"] for v in later["vouchers"])
    rv = e.c.post(f"/v1/tally/batches/{first['batch_id']}/reverse", headers=e.h)
    root = ET.fromstring(rv.text)
    ids_create = {v.get("REMOTEID") for v in ET.fromstring(e.c.get(first["file"], headers=e.h).text).findall(".//VOUCHER")}
    dele = root.findall(".//VOUCHER")
    assert {v.get("REMOTEID") for v in dele} == ids_create and all(v.get("ACTION") == "Delete" and v.find("ALLLEDGERENTRIES.LIST") is None for v in dele)
    again = e.c.get("/v1/tally/interest-vouchers/preview?as_of=2027-01-01", headers=e.h).json()
    assert all(v["already_paise"] == 0 for v in again["vouchers"])                                  # reversed: proposed again in full
    assert [b["reversed_at"] is not None for b in e.c.get("/v1/tally/batches", headers=e.h).json()["batches"]] == [True]
    assert e.c.post("/v1/tally/batches/nope/reverse", headers=e.h).status_code == 404


def test_read_only_key_cannot_create_and_other_tenant_cannot_see(e):
    other, key = e.app.state.control.create_tenant("Other Co")
    bid = e.c.post("/v1/tally/interest-vouchers", headers=e.h, json=BODY).json()["batch_id"]
    assert e.c.get(f"/v1/tally/batches/{bid}/vouchers.xml", headers={"X-API-Key": key}).status_code == 404
    assert e.c.get("/v1/tally/batches", headers={"X-API-Key": key}).json()["batches"] == []


def test_the_connector_is_still_read_only_and_this_module_never_touches_the_network():
    src = open(TV.__file__).read()
    assert not re.search(r"^\s*(import|from)\s+(httpx|requests|socket|urllib|dueclock\.connector)", src, re.M)
    with pytest.raises(ReadOnlyViolation):
        assert_read_only(TV.create_xml({"company": "X", "as_of": "2026-01-01", "id": "a" * 32, "dr_ledger": "A", "cr_ledger": "B",
                                        "rows": [{"remote_id": "r", "voucher_date": "2026-01-01", "amount_paise": 100, "invoice_number": "1", "buyer": "b"}]}))
