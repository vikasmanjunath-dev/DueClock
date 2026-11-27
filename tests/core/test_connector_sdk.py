import json
import os
import sys
from datetime import date

import pytest
from pydantic import ValidationError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "sdk", "python"))
import dueclock_connector as K                                                    # noqa: E402

from dueclock.core.ingest import SyncRecord                                       # noqa: E402
from tests.core.test_reminders import Env                                         # noqa: E402

CSV = """Bill No,Bill Date,Party,Total,Received,Terms,GST No
A-1,05/12/2026,Zenith Tooling,"1,00,000.00",40000,30 days,27AAPFU0939F1ZV
A-2,2026-12-20,Orbit Parts,"Rs. 25,000",0,,
,06/12/2026,No Number Co,500,0,,
A-4,31/02/2026,Bad Date Co,500,0,,
"""
MAP = {"invoice_number": "Bill No", "invoice_date": "Bill Date", "buyer_name": "Party", "amount": "Total", "agreed_credit_days": "Terms", "buyer_gstin": "GST No"}


def sample():
    return K.CsvMapper(CSV, MAP, pending_from_paid="Received")


def test_csv_mapper_maps_indian_formats_and_keeps_rejects_with_reasons():
    c = sample()
    recs = c.records()
    assert [r["invoice_number"] for r in recs] == ["A-1", "A-2"]
    assert recs[0]["amount"] == 100000.0 and recs[0]["pending_amount"] == 60000.0 and recs[0]["invoice_date"] == "2026-12-05" and recs[0]["agreed_credit_days"] == 30
    assert recs[1]["amount"] == 25000.0 and recs[1]["pending_amount"] == 25000.0 and "agreed_credit_days" not in recs[1]
    assert [r["row"] for r in c.rejected] == [4, 5] and "invoice_number is required" in c.rejected[0]["problems"][0] and "YYYY-MM-DD" in c.rejected[1]["problems"][0]
    assert K.parse_amount("(1,500.50)") == -1500.5 and K.parse_amount("₹ 2,000") == 2000.0 and K.parse_amount("abc") is None


def test_sample_connector_passes_conformance_and_report_reads_plainly():
    rep = K.conformance(sample(), today=date(2027, 1, 1))
    assert rep.ok and all(c.ok or c.warning for c in rep.checks)
    assert "PASS  every record follows the contract" in rep.text() and "WARN  a stable guid is given" in rep.text()


def test_each_kind_of_bad_connector_fails_the_right_check():
    def conn(fetch, **attrs):
        return type("C", (K.Connector,), {"fetch": lambda self: fetch(), **attrs})()
    good = {"invoice_number": "1", "invoice_date": "2026-12-01", "buyer_name": "A", "amount": 100, "pending_amount": 50, "guid": "g1"}
    cases = {
        "returns at least one record": conn(lambda: []),
        "every record follows the contract": conn(lambda: [{**good, "amount": 0}, {"invoice_number": "2"}]),
        "every record has its own key": conn(lambda: [good, good]),
        "keys are the same on a second fetch": conn(iter_changing()),
        "declares itself read-only": conn(lambda: [good], read_only=False),
        "fetch runs without an error": conn(lambda: (_ for _ in ()).throw(RuntimeError("source offline"))),
        f"at most {K.MAX_RECORDS} records per run": conn(lambda: [{**good, "guid": f"g{i}"} for i in range(K.MAX_RECORDS + 1)]),
    }
    for failing, c in cases.items():
        rep = K.conformance(c)
        hit = [x for x in rep.checks if x.name == failing]
        assert hit and not hit[0].ok and not rep.ok, failing
    w = K.conformance(conn(lambda: [{**good, "invoice_date": "2099-01-01", "buyer_gstin": "27AAPFU0939F1ZX", "amount": 10.123, "pending_amount": 5, "buyer_name": "A\x00"}]), today=date(2027, 1, 1))
    warned = {c.name for c in w.checks if c.warning}
    assert w.ok and {"no invoice is dated in the future", "amounts have at most 2 decimals", "text has no control characters", "buyer GSTINs pass the checksum"} <= warned


def iter_changing():
    n = {"i": 0}
    def f():
        n["i"] += 1
        return [{"invoice_number": "1", "invoice_date": "2026-12-01", "buyer_name": "A", "amount": 10, "pending_amount": 5, "guid": f"run-{n['i']}"}]
    return f


CASES = [
    {"invoice_number": "1", "invoice_date": "2026-12-01", "buyer_name": "A", "amount": 10, "pending_amount": 5},
    {"invoice_number": "1", "invoice_date": "2026-12-01", "buyer_name": "A", "amount": 10, "pending_amount": 0, "agreed_credit_days": 3650},
    {"invoice_number": "1", "invoice_date": "2026-12-01", "buyer_name": "A", "amount": 0, "pending_amount": 0},
    {"invoice_number": "1", "invoice_date": "2026-12-01", "buyer_name": "A", "amount": 10, "pending_amount": -1},
    {"invoice_number": "1", "invoice_date": "01/12/2026", "buyer_name": "A", "amount": 10, "pending_amount": 1},
    {"invoice_number": "1", "invoice_date": "2026-12-01", "buyer_name": "A", "amount": 10, "pending_amount": 1, "agreed_credit_days": 3651},
    {"invoice_number": "1", "invoice_date": "2026-12-01", "buyer_name": "A", "amount": "x", "pending_amount": 1},
    {"invoice_number": "1", "invoice_date": "2026-12-01", "pending_amount": 1, "amount": 3},
    {"invoice_number": "1", "invoice_date": "2026-12-01", "buyer_name": "A", "amount": 10, "pending_amount": 1, "delivery_date": "nope"},
]


@pytest.mark.parametrize("rec", CASES)
def test_sdk_contract_agrees_with_the_servers_own_validation(rec):
    try:
        SyncRecord.model_validate(rec)
        server_ok = True
    except ValidationError:
        server_ok = False
    assert (K.validate_record(rec) == []) == server_ok, (rec, K.validate_record(rec))


def test_key_matches_the_servers_identity_and_sync_loads_the_app(tmp_path):
    from dueclock.core.ingest import invoice_key
    rec = {"invoice_number": " INV/9 ", "invoice_date": "2026-12-01", "buyer_name": "Zenith  Tooling", "amount": 10, "pending_amount": 5}
    assert K.record_key(rec).split("|")[0] == "inv/9" and invoice_key(SyncRecord.model_validate(rec)).startswith("h_")
    e = Env(tmp_path)
    out = K.sync(e.c, "", e.h["X-API-Key"], sample())
    assert out["inserted"] == 2 and out["errors"] == []
    out2 = K.sync(e.c, "", e.h["X-API-Key"], sample())
    assert out2["inserted"] == 0 and out2["unchanged"] == 2                                  # stable keys: running again changes nothing
    assert {"A-1", "A-2"} <= set(e.invoices())
    with pytest.raises(RuntimeError, match="HTTP 401"):
        K.sync(e.c, "", "dc_wrong", sample())


def test_command_line_check(tmp_path, capsys):
    (tmp_path / "x.csv").write_text(CSV)
    (tmp_path / "m.json").write_text(json.dumps({**MAP}))
    assert K.main(["k", "check", str(tmp_path / "x.csv"), str(tmp_path / "m.json")]) == 0
    out = capsys.readouterr().out
    assert "PASS  returns at least one record" in out and "row 4:" in out
    (tmp_path / "bad.json").write_text(json.dumps({"invoice_number": "Nope"}))
    assert K.main(["k", "check", str(tmp_path / "x.csv"), str(tmp_path / "bad.json")]) == 1
    assert K.main(["k"]) == 2
