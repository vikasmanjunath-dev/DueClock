import base64
import json
from datetime import date

import pytest

from dueclock.core import ewaybill as EW
from tests.core.test_reminders import Env, rec

EWB = {"ewbNo": 331000123456, "ewayBillDate": "12/12/2026 10:15:00 AM", "validUpto": "14/12/2026 11:59:00 PM", "docNo": "INV/1", "docDate": "11/12/2026",
       "fromGstin": "27AAPFU0939F1ZV", "toGstin": "29ABCDE1234F1ZW", "VehiclListDetails": [{"vehicleNo": "KA01AB1234", "transDocDate": "12/12/2026", "enteredDate": "12/12/2026 10:20:00 AM"}]}
EINV = {"Version": "1.1", "DocDtls": {"Typ": "INV", "No": "INV/1", "Dt": "11/12/2026"}, "SellerDtls": {"Gstin": "27AAPFU0939F1ZV"}, "BuyerDtls": {"Gstin": "29ABCDE1234F1ZW"}, "EwbDtls": {"TransDocNo": "LR1", "TransDocDt": "13/12/2026"}}


def post(e, iid, payload, name="ewb.json", kind="EWAY_BILL"):
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return e.c.post(f"/v1/invoices/{iid}/evidence", json={"kind": kind, "filename": name, "content_base64": base64.b64encode(raw).decode()}, headers=e.h)


def test_parser_reads_both_layouts_bulk_files_and_odd_dates():
    d = EW.parse(json.dumps(EWB))[0]
    assert (d.source, d.doc_no, d.ewb_no) == ("eway_bill", "INV/1", "331000123456") and d.doc_date == date(2026, 12, 11) and d.ewb_date == date(2026, 12, 12) and d.valid_upto == date(2026, 12, 14)
    assert d.transport_dates == [date(2026, 12, 12), date(2026, 12, 12)] and d.unread == []
    i = EW.parse(json.dumps(EINV))[0]
    assert i.source == "e_invoice" and i.doc_date == date(2026, 12, 11) and i.transport_dates == [date(2026, 12, 13)] and i.to_gstin == "29ABCDE1234F1ZW"
    assert len(EW.parse(json.dumps({"billLists": [EWB, {**EWB, "docNo": "INV/2"}]}))) == 2 and len(EW.parse(json.dumps([EWB, EINV]))) == 2
    assert EW.parse(json.dumps({"EWBNO": 1, "DOCNO": "X-1", "DOCDATE": "2026-12-11"}))[0].doc_no == "X-1"                       # key spelling is case-insensitive
    odd = EW.parse(json.dumps({"ewbNo": 1, "docNo": "A", "docDate": "garbage"}))[0]
    assert odd.doc_date is None and "docDate" in odd.unread and "ewayBillDate" in odd.unread                       # what could not be read is reported, not guessed
    for bad, msg in (("not json", "not a JSON file"), ("{}", "no e-way bill"), ("[1, 2]", "no e-way bill")):
        with pytest.raises(ValueError, match=msg):
            EW.parse(bad)
    assert EW.norm("INV/1") == EW.norm("inv-1 ") and EW.match(EW.parse(json.dumps([EWB, {**EWB, "docNo": "INV/2"}])), "inv/2").doc_no == "INV/2" and EW.match([], "x") is None


def test_comparison_rules():
    d = EW.parse(json.dumps(EWB))[0]
    base = {"invoice_date": "2026-12-11", "delivery_date": "2026-12-14", "buyer_gstin": "29ABCDE1234F1ZW"}
    assert EW.compare(base, d) == []                                                                                # delivered after dispatch, all agree
    codes = lambda inv: [f["code"] for f in EW.compare(inv, d)]
    assert codes({**base, "delivery_date": "2026-12-10"}) == ["EWB_DELIVERY_BEFORE_DISPATCH"]
    assert codes({**base, "delivery_date": "2026-12-12"}) == []                                                      # same day as dispatch is possible
    assert codes({**base, "invoice_date": "2026-12-10"}) == ["EWB_DOC_DATE_DIFFERS"]
    assert codes({**base, "buyer_gstin": "29XYZAB5678K1ZL"}) == ["EWB_BUYER_GSTIN_DIFFERS"] and codes({**base, "buyer_gstin": None}) == []
    s = EW.compare({**base, "delivery_date": None}, d)
    assert [f["code"] for f in s] == ["EWB_SUGGESTS_DISPATCH"] and s[0]["level"] == "info" and "2026-12-12" in s[0]["text"] and "on or after" in s[0]["text"]     # a suggestion, never proof of delivery
    einv = EW.parse(json.dumps(EINV))[0]
    assert [f["code"] for f in EW.compare({**base, "delivery_date": "2026-12-12"}, einv)] == ["EWB_DELIVERY_BEFORE_DISPATCH"]                                  # e-invoice's transport date used when no e-way bill date


def test_upload_checks_against_tally_and_records_data_checks_once(tmp_path):
    e = Env(tmp_path, records=[{**rec(1, date_="2026-12-11"), "delivery_date": "2026-12-10", "buyer_gstin": "29XYZAB5678K1ZL"}])
    iid = e.invoices()["INV/1"]["id"]
    r = post(e, iid, EWB)
    assert r.status_code == 200
    dp = r.json()["delivery_proof"]
    assert dp["read"] and dp["matched"] and dp["dispatch_date"] == "2026-12-12" and {f["code"] for f in dp["findings"]} == {"EWB_DELIVERY_BEFORE_DISPATCH", "EWB_BUYER_GSTIN_DIFFERS"}
    kinds = sorted(a["kind"] for a in e.store.list_anomalies())
    assert "EWB_DELIVERY_BEFORE_DISPATCH" in kinds and "EWB_BUYER_GSTIN_DIFFERS" in kinds
    post(e, iid, {**EWB, "toGstin": "29ABCDE1234F1ZW"}, name="again.json")                                            # another upload of the same finding does not repeat it
    assert sorted(a["kind"] for a in e.store.list_anomalies()).count("EWB_DELIVERY_BEFORE_DISPATCH") == 1
    assert any(a["action"] == "ewaybill.checked" for a in e.store.audit_entries())
    meaning = e.c.get("/v1/anomalies", headers=e.h).json()["anomalies"]
    assert any("cannot have been delivered" in a["meaning"] for a in meaning)


def test_upload_edge_cases(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-11")])
    iid = e.invoices()["INV/1"]["id"]
    assert post(e, iid, {**EWB, "docNo": "OTHER/9"}).json()["delivery_proof"]["matched"] is False
    assert post(e, iid, b"{ not json", name="broken.json").json()["delivery_proof"] == {"read": False, "reason": "not a JSON file", "findings": []}
    assert "delivery_proof" not in post(e, iid, b"PK" + b"0" * 20, name="a.docx").json()                                    # other files are just stored
    assert "delivery_proof" not in post(e, iid, EWB, name="po.json", kind="PO").json()                                  # only e-way bill uploads are read
    ok = post(e, iid, {**EWB, "docNo": "inv-1"}, name="norm.json").json()["delivery_proof"]
    assert ok["matched"] and ok["findings"][0]["code"] == "EWB_DELIVERY_BEFORE_DISPATCH"                                   # Tally says delivered the day before dispatch
    assert e.c.get(f"/v1/invoices/{iid}/evidence", headers=e.h).json()["evidence"]


PRINTED = """E-WAY BILL
E-Way Bill No : 3310 0012 3456
Generated Date : 12/12/2026 10:15 AM
Valid Upto : 14/12/2026 11:59 PM
GSTIN of Supplier : 27AAPFU0939F1ZV
GSTIN of Recipient : 29ABCDE1234F1ZW
Document No : INV/1
Document Date : 11/12/2026
"""


def test_printed_text_is_read_by_its_labels_and_never_guessed():
    d = EW.parse_printed(PRINTED)[0]
    assert (d.ewb_no, d.doc_no, d.doc_date, d.ewb_date, d.valid_upto, d.to_gstin, d.from_gstin) == (
        "331000123456", "INV/1", date(2026, 12, 11), date(2026, 12, 12), date(2026, 12, 14), "29ABCDE1234F1ZW", "27AAPFU0939F1ZV") and d.unread == []
    combined = EW.parse_printed("E-Way Bill No: 331000123456\nDoc.No & Date : INV/9 - 05/01/2027\nGenerated Date: 06-01-2027")[0]
    assert combined.doc_no == "INV/9" and combined.doc_date == date(2027, 1, 5) and combined.ewb_date == date(2027, 1, 6)
    partial = EW.parse_printed("E-Way Bill No: 331000123456")[0]
    assert partial.doc_no == "" and set(partial.unread) == {"document number", "document date", "generated date"}
    with pytest.raises(ValueError):
        EW.parse_printed("Some other letter with no bill number")


def test_pdf_and_text_uploads_run_the_same_checks_as_json(tmp_path):
    from dueclock.core import pdfwrite
    e = Env(tmp_path, records=[{**rec(1, date_="2026-12-11"), "delivery_date": "2026-12-10", "buyer_gstin": "29XYZAB5678K1ZL"}])
    iid = e.invoices()["INV/1"]["id"]
    pdf = pdfwrite.render(["Transport copy"], "E-Way Bill", PRINTED, "")
    r = post(e, iid, pdf, name="ewb.pdf")
    dp = r.json()["delivery_proof"]
    assert r.status_code == 200 and dp["read"] and dp["matched"] and dp["source"] == "eway_bill_pdf" and {f["code"] for f in dp["findings"]} == {"EWB_DELIVERY_BEFORE_DISPATCH", "EWB_BUYER_GSTIN_DIFFERS"}
    assert post(e, iid, PRINTED.encode(), name="ewb.txt").json()["delivery_proof"]["matched"] is True
    other = post(e, iid, PRINTED.replace("INV/1", "INV/77").encode(), name="other.txt").json()["delivery_proof"]
    assert other["read"] and other["matched"] is False
    junk = post(e, iid, b"hello this is a letter about something else entirely", name="letter.txt").json()["delivery_proof"]
    assert junk["read"] is False and "no e-way bill number" in junk["reason"]
    scan = post(e, iid, b"%PDF-1.4\n%%EOF", name="scan.pdf").json()["delivery_proof"]
    assert scan["read"] is False
