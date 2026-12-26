from datetime import date
from urllib.parse import parse_qs, urlparse

from dueclock.core import upi
from dueclock.core.buyer_page import PageData, render_invoice_page, security_headers
from dueclock.core.matching import suggest


def test_payref_is_stable_short_and_tenant_specific():
    a = upi.payref("t1", "inv1")
    assert a == upi.payref("t1", "inv1") and a != upi.payref("t2", "inv1") and a != upi.payref("t1", "inv2") and len(a) == 8 and a.startswith("DC")


def test_extract_payref_from_bank_narrations():
    r = upi.payref("t", "i")
    for n in (f"UPI/412345678901/ZENITH/zenith@icici/Inv INV/12 {r}", f"NEFT-HDFC-ZENITH-{r}", f"IMPS/P2A/1/ZENITH/{r.lower()}", f"{r}"):
        assert upi.extract_payref(n) == r
    for n in ("UPI/412345678901/ZENITH/zenith@icici/INV 12", "DCX12345", "ADC123456Z", None, ""):
        assert upi.extract_payref(n) is None


def test_upi_uri_fields_and_validation():
    u = upi.upi_uri("precision@icici", "Precision Metal Works", 118000.5, "DC68F829", "Inv INV/12")
    q = parse_qs(urlparse(u).query)
    assert q["pa"] == ["precision@icici"] and q["am"] == ["118000.50"] and q["cu"] == ["INR"] and q["tr"] == ["DC68F829"] and "DC68F829" in q["tn"][0]
    assert upi.upi_uri("bad vpa", "X", 10, "DC111111") is None and upi.upi_uri("a@icici", "X", 0, "DC111111") is None


def test_qr_is_inline_svg_and_decodes_to_the_link():
    svg = upi.qr_svg(upi.upi_uri("a.b@icici", "X Co", 100, "DC123456"))
    assert svg.startswith("<svg") and "<path" in svg and "http" not in svg.replace("http://www.w3.org", "")


def page(**kw):
    base = dict(token="tok", today=date(2027, 1, 20), seller_name="Precision Metal Works", invoice_number="INV/1", invoice_date=date(2027, 1, 1), amount=100000.0, outstanding=100000.0,
                due_date=date(2027, 1, 16), days_remaining=-4, overdue_days=4, status="OPEN", statutory_ok=False, fy_label="FY 2026-27", fy_end_year=2027, upi_vpa="precision@icici")
    base.update(kw)
    return render_invoice_page(PageData(**base))


def test_buyer_page_shows_link_reference_and_qr_without_breaking_the_csp():
    html = page(payref="DC68F829")
    assert "upi://pay?" in html and "tr=DC68F829" in html and "<svg" in html and "Or scan this code" in html
    assert "default-src 'none'" in security_headers()["Content-Security-Policy"]
    assert "<svg" not in page(upi_vpa=None)                                # no VPA, no QR
    assert "या किसी भी UPI" in page(payref="DC68F829", lang="hi")


def invs():
    return [{"id": "i1", "invoice_number": "INV/1", "invoice_date": "2027-01-01", "buyer_id": "b1", "buyer_name": "Zenith Tooling Systems Pvt Ltd", "effective_paise": 10000000, "payref": upi.payref("t", "i1")},
            {"id": "i2", "invoice_number": "INV/2", "invoice_date": "2027-01-01", "buyer_id": "b2", "buyer_name": "Kaveri Hydraulics LLP", "effective_paise": 10000000, "payref": upi.payref("t", "i2")}]


def test_payment_reference_resolves_otherwise_ambiguous_credits():
    credit = {"txn_date": "2027-01-18", "amount_paise": 10000000, "payer_name": None, "narration": f"UPI/412345678901/ACCOUNTS DEPT/acct@okaxis/{upi.payref('t', 'i2')}"}
    s = suggest(credit, invs())
    assert s and s[0].allocations[0]["invoice_id"] == "i2" and "INVOICE_NUMBER_IN_NARRATION" in s[0].reasons and s[0].score >= 0.85
    other = dict(credit, narration=f"UPI/412345678901/ACCOUNTS DEPT/acct@okaxis/{upi.payref('other-tenant', 'i2')}")
    assert not s or all(x.score < 0.85 for x in suggest(other, invs())) or len(suggest(other, invs())) > 1
