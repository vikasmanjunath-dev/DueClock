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


# Synthetic exports in the style of other accounting tools. The header names are typical guesses, NOT copies of any tool's real export.
BUSY = "Date,Vch No.,Party Name,Debit,Balance,GSTIN/UIN\n05/12/2026,S/101,Zenith Tooling,\"1,00,000.00\",\"60,000.00\",27AAPFU0939F1ZV\n20-12-2026,S/102,Orbit Parts,25000,25000,\n"
MARG = "Bill No,Bill Date,Customer Name,Bill Amount,Received,Mobile No,Credit Days\nM-7,2026-12-01,Echo Tools,\"Rs 50,000\",20000,9845012345,30\n"
ZOHO = "Invoice Date,Invoice Number,Customer Name,Total,Balance Due,Email\n10 Dec 2026,INV-0009,Fresh Foods,12000,12000,ap@fresh.example\n".replace("10 Dec 2026", "10-Dec-2026")


def test_columns_are_detected_from_headers_of_other_tools_exports():
    d = K.detect_columns(["Date", "Vch No.", "Party Name", "Debit", "Balance", "GSTIN/UIN"])
    assert d["mapping"] == {"pending_amount": "Balance", "invoice_number": "Vch No.", "invoice_date": "Date", "buyer_gstin": "GSTIN/UIN", "buyer_name": "Party Name", "amount": "Debit"} and d["missing_required"] == []
    m = K.auto_mapper(MARG)
    assert m.detected["paid_column"] == "Received" and m.detected["mapping"]["amount"] == "Bill Amount" and m.detected["mapping"]["agreed_credit_days"] == "Credit Days"
    r = list(m.fetch())[0]
    assert (r["invoice_number"], r["invoice_date"], r["amount"], r["pending_amount"], r["buyer_mobile"], r["agreed_credit_days"]) == ("M-7", "2026-12-01", 50000.0, 30000.0, "9845012345", 30)
    for text in (BUSY, ZOHO):
        c = K.auto_mapper(text)
        recs = list(c.fetch())
        assert recs and not c.rejected and K.conformance(c, today=date(2027, 1, 11)).ok, (text[:30], c.rejected)
    assert list(K.auto_mapper(BUSY).fetch())[0]["pending_amount"] == 60000.0
    assert list(K.auto_mapper(ZOHO).fetch())[0]["buyer_email"] == "ap@fresh.example"


def test_detection_never_guesses_and_each_header_is_used_once():
    with pytest.raises(ValueError, match="could not find column.*invoice_number.*headers seen: Name, Amount"):
        K.auto_mapper("Name,Amount\nX,5\n")
    d = K.detect_columns(["Date", "Date of Supply", "Amount", "Total", "Name", "Bill No"])
    assert d["mapping"]["invoice_date"] == "Date" and d["mapping"]["delivery_date"] == "Date of Supply"
    assert d["mapping"]["amount"] == "Amount" and "Total" in d["unmatched"]                 # a second amount-like column is left alone, not merged
    assert K.detect_columns(["Dated", "Whatever", "Narration"])["mapping"] == {} and K.detect_columns([])["missing_required"] == list(K.REQUIRED)


def test_cli_check_detects_columns_when_no_mapping_file_is_given(tmp_path, capsys):
    f = tmp_path / "e.csv"
    f.write_text(MARG)
    assert K.main(["x", "check", str(f)]) == 0
    out = capsys.readouterr().out
    assert "detected:" in out and "invoice_number <- Bill No" in out and "pending = amount - Received" in out
    bad = tmp_path / "b.csv"
    bad.write_text("Name,Amount\nX,5\n")
    assert K.main(["x", "check", str(bad)]) == 2 and "could not find column" in capsys.readouterr().err
