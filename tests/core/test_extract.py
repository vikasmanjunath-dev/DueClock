import base64

import pytest

from dueclock.core import extract as EX
from dueclock.core.gstin import fix_check_char
from tests.core.test_reminders import Env, rec

GST = fix_check_char("29AABCZ1234A1Z")
CHALLAN = f"""DELIVERY CHALLAN
Challan No: DC-2201   Invoice No: INV/1
Delivery Date: 05/01/2027
Buyer GSTIN: {GST}
Goods received in good condition.
Grand Total: Rs 1,00,000.00
"""
AGREEMENT = """SUPPLY AGREEMENT
This agreement is between the supplier and Zenith Tooling.
Payment terms: payment shall be made within 30 days of acceptance of goods.
"""


def pdf(lines):
    esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = "BT /F1 11 Tf 40 760 Td 14 TL " + " ".join(f"({esc(l)}) Tj T*" for l in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + "".join(f"{o:010d} 00000 n \n" for o in offs).encode()
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF".encode()


def F(fields, name):
    return [f for f in fields if f["name"] == name]


def test_fields_dates_and_confidence():
    f = EX.parse(CHALLAN)
    assert F(f, "document_type")[0]["value"] == "delivery_challan" and F(f, "challan_number")[0]["value"] == "DC-2201" and F(f, "invoice_number")[0]["value"] == "INV/1"
    assert F(f, "delivery_date")[0]["value"] == "2027-01-05" and F(f, "total_amount")[0]["value"] == 100000.0 and F(f, "receipt_stamp_text")
    g = F(f, "gstin")[0]
    assert g["value"] == GST and g["confidence"] == 0.9 and g["checksum_ok"]
    assert F(EX.parse("GSTIN 29AABCZ1234A1ZX"), "gstin")[0]["confidence"] == 0.3 and any(x["code"] == "GSTIN_INVALID_IN_DOCUMENT" for x in EX.compare(EX.parse("GSTIN 29AABCZ1234A1ZX"), {"invoice_number": "1", "invoice_date": "2027-01-01", "amount_paise": 1}, {}))
    for s, want in (("5 Jan 2027", "2027-01-05"), ("05-01-27", "2027-01-05"), ("2027-01-05", "2027-01-05"), ("5th January, 2027", "2027-01-05"), ("31/02/2027", None), ("hello", None)):
        assert EX.parse_date(s) == want, s
    assert F(EX.parse("Net 60 payment"), "credit_days")[0]["value"] == 60 and not F(EX.parse("nothing useful here"), "credit_days")
    assert EX.parse("")[0]["value"] == "unknown"


def test_compare_gives_prompts_not_verdicts():
    inv = {"invoice_number": "INV/9", "invoice_date": "2027-01-01", "delivery_date": "2027-01-02", "amount_paise": 5000000}
    codes = {x["code"] for x in EX.compare(EX.parse(CHALLAN), inv, {"gstin": "27AAPFU0939F1ZV"})}
    assert {"INVOICE_NUMBER_DIFFERS", "AMOUNT_DIFFERS", "DELIVERY_DATE_DIFFERS", "BUYER_GSTIN_NOT_FOUND"} <= codes
    assert not EX.compare(EX.parse("Invoice No: INV/9\nDelivery date: 02/01/2027\nGrand total: Rs 50,000"), inv, {})
    assert {x["code"] for x in EX.compare(EX.parse("Delivery date: 30/12/2026"), inv, {})} >= {"DELIVERY_BEFORE_INVOICE"}
    assert {x["code"] for x in EX.compare(EX.parse("payment within 90 days"), inv, {})} == {"CREDIT_DAYS_OVER_45"}
    assert EX.proposal(EX.parse("agreement. payment within 90 days"))["days"] == 45 and EX.proposal(EX.parse(CHALLAN)) is None


def up(e, iid, kind, name, data):
    return e.c.post(f"/v1/invoices/{iid}/evidence", json={"kind": kind, "filename": name, "content_base64": base64.b64encode(data).decode()}, headers=e.h)


def test_upload_reads_text_and_pdf_and_queues_review(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2027-01-01")])
    iid = e.invoices()["INV/1"]["id"]
    r = up(e, iid, "POD", "challan.pdf", pdf(CHALLAN.splitlines())).json()["reading"]
    assert r["read"] and r["fields"] >= 6 and any(x["code"] == "DELIVERY_DATE_DIFFERS" for x in r["findings"])           # Tally delivery date is 2027-01-01
    xs = e.c.get(f"/v1/invoices/{iid}/extractions", headers=e.h).json()["extractions"]
    assert len(xs) == 1 and xs[0]["status"] == "review" and xs[0]["doc_type"] == "delivery_challan" and xs[0]["proposal"] is None
    assert e.c.post(f"/v1/extractions/{xs[0]['id']}/decide?apply=true", headers=e.h).status_code == 409                    # nothing to apply
    assert e.c.post(f"/v1/extractions/{xs[0]['id']}/decide", headers=e.h).json()["status"] == "dismissed"
    assert e.c.post(f"/v1/extractions/{xs[0]['id']}/decide", headers=e.h).status_code == 409                               # decided once


def test_agreement_days_apply_only_on_a_yes_and_are_audited(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2027-01-01")])
    iid = e.invoices()["INV/1"]["id"]
    assert not e.store.get_invoice(iid)["buyer_agreement"]
    x = up(e, iid, "AGREEMENT", "agr.txt", AGREEMENT.encode()).json()["reading"]["extraction_id"]
    assert e.c.get(f"/v1/invoices/{iid}/extractions", headers=e.h).json()["extractions"][0]["proposal"]["days"] == 30
    assert not e.store.get_invoice(iid)["buyer_agreement"]                                                                   # reading alone changes nothing
    assert e.c.post(f"/v1/extractions/{x}/decide?apply=true", headers=e.h).json()["status"] == "applied"
    assert e.store.get_invoice(iid)["buyer_agreement"] and {"document.read", "document.applied", "buyer.agreement"} <= {a["action"] for a in e.store.audit_export()}
    assert e.store.audit_verify()["ok"]


def test_scans_images_and_junk_are_refused_with_a_reason_and_other_tenants_are_isolated(tmp_path):
    e = Env(tmp_path, records=[rec(1)])
    iid = e.invoices()["INV/1"]["id"]
    blank = pdf([" "])
    assert "OCR" in up(e, iid, "POD", "scan.pdf", blank).json()["reading"]["reason"]
    with pytest.raises(ValueError, match="OCR"):
        EX.to_text(b"\x89PNG\r\n\x1a\n....", "x.png")
    with pytest.raises(ValueError):
        EX.to_text(b"\xff\xfe\x00\x00binary\x80\x81", "x.txt")
    with pytest.raises(ValueError, match="could not be read"):
        EX.to_text(b"%PDF-1.4 garbage", "x.pdf")
    assert e.store.list_extractions() == []
    _, key = e.app.state.control.create_tenant("Other Co")
    ev = up(e, iid, "PO", "po.txt", b"Purchase Order No: PO-77\nInvoice No: INV/1").json()["id"]
    assert e.c.post(f"/v1/invoices/{iid}/evidence/{ev}/read", headers={"X-API-Key": key}).status_code in (404, 403)
    assert e.c.post(f"/v1/invoices/{iid}/evidence/{ev}/read", headers=e.h).json()["read"]
    assert len(e.c.get(f"/v1/invoices/{iid}/extractions", headers=e.h).json()["extractions"]) == 1                       # re-reading replaces, not duplicates


def test_owner_screen_shows_papers_read_and_applies_on_a_click(tmp_path):
    import re as _re
    from tests.core.test_users_roles import FORM, GOOD, login, csrf
    e = Env(tmp_path, records=[rec(1, date_="2027-01-01")])
    iid = e.invoices()["INV/1"]["id"]
    e.app.state.control.create_user(e.tid, "acc@x.example", "Acc", "accountant", GOOD)
    e.app.state.control.create_user(e.tid, "mgr@x.example", "Mgr", "manager", GOOD)
    up(e, iid, "AGREEMENT", "agr.txt", AGREEMENT.encode())
    up(e, iid, "POD", "challan.txt", CHALLAN.encode())
    assert login(e, "mgr@x.example", GOOD).status_code in (200, 303)
    page = e.c.get(f"/app/invoices/{iid}").text
    assert "Papers read" in page and "Record 30 credit days" in page and "DELIVERY_DATE" not in page and "Tally has" in page
    xid = _re.search(r"/extractions/([0-9a-f]+)/decide", page).group(1)
    c = csrf(e, f"/app/invoices/{iid}")
    ag = [x for x in e.store.list_extractions(iid) if x["proposal"]][0]["id"]
    r = e.c.post(f"/app/invoices/{iid}/extractions/{ag}/decide", content=f"csrf={c}&decision=apply", headers=FORM, follow_redirects=False)
    assert r.status_code == 303 and "msg=doc_applied" in r.headers["location"] and e.store.get_invoice(iid)["buyer_agreement"]
    r = e.c.post(f"/app/invoices/{iid}/extractions/{ag}/decide", content=f"csrf={c}&decision=apply", headers=FORM, follow_redirects=False)
    assert "err=doc_gone" in r.headers["location"]                                                      # decided once
    other = [x for x in e.store.list_extractions(iid) if not x["proposal"]][0]["id"]
    assert "msg=doc_dismissed" in e.c.post(f"/app/invoices/{iid}/extractions/{other}/decide", content=f"csrf={c}&decision=dismiss", headers=FORM, follow_redirects=False).headers["location"]
    assert xid and "Papers read" in e.c.get(f"/app/invoices/{iid}").text
    e.c.cookies.clear()
    assert login(e, "acc@x.example", GOOD).status_code in (200, 303)
    assert e.c.post(f"/app/invoices/{iid}/extractions/{ag}/decide", content=f"csrf={csrf(e, f'/app/invoices/{iid}')}&decision=apply", headers=FORM, follow_redirects=False).status_code == 403   # accountants cannot decide
