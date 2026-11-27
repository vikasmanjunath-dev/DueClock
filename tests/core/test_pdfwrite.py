import re
from io import BytesIO

import pytest
from pypdf import PdfReader

from dueclock.core import pdfwrite as PW
from tests.core.test_notices_policy import FORM
from tests.core.test_reminders import Env, rec


def text_of(pdf):
    r = PdfReader(BytesIO(pdf))
    return r, "\n".join(p.extract_text() for p in r.pages)


def test_pdf_is_valid_deterministic_wrapped_paged_and_safe():
    body = "\n\n".join(f"Paragraph {i}: " + "Please arrange payment of the invoice INV/2026-27/00123 as soon as you can. " * 6 for i in range(12))
    a = PW.render(["Precision Metal Works", "GSTIN 27AAPFU0939F1ZV", "owner@precision.example"], "Payment reminder", body, "DRAFT: not reviewed by a lawyer.")
    assert a == PW.render(["Precision Metal Works", "GSTIN 27AAPFU0939F1ZV", "owner@precision.example"], "Payment reminder", body, "DRAFT: not reviewed by a lawyer.")   # same input, same bytes
    r, txt = text_of(a)
    assert len(r.pages) >= 2 and "Precision Metal Works" in txt and "GSTIN 27AAPFU0939F1ZV" in txt and "Payment reminder" in txt and "DRAFT: not reviewed by a lawyer." in txt
    assert "Page 1 of %d" % len(r.pages) in txt and f"Page {len(r.pages)} of {len(r.pages)}" in txt and a.startswith(b"%PDF-1.4") and a.rstrip().endswith(b"%%EOF")
    assert "Paragraph 11" in txt.replace("\n", " ")                                                      # nothing lost at page breaks


def test_widths_never_overflow_and_odd_input_is_contained():
    for line in PW.wrap("W" * 200 + " " + "iiii " * 80 + "MMMM " * 40, 11, 483):
        assert PW.width(line, 11) <= 483.5
    nasty = "Rs 1,00,000 ₹ हिन्दी (paren) \\ back\\slash \x00 “quotes”"
    _, txt = text_of(PW.render(["A (B) \\"], nasty, nasty, nasty))
    assert "paren" in txt and "back" in txt and "quotes" in txt                                          # parentheses and backslashes cannot break the file
    assert PdfReader(BytesIO(PW.render([], "", "", ""))).pages


def test_owner_screen_downloads_the_checked_text_as_pdf_with_letterhead_and_draft_warning(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    iid = e.invoices()["INV/1"]["id"]
    e.c.put("/v1/supplier", json={"business_name": "Precision Metal Works", "category": "MICRO", "activity": "MANUFACTURING", "email": "owner@precision.example"}, headers=e.h)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    page = e.c.get(f"/app/invoices/{iid}/notice")
    assert "Download as PDF" in page.text
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', page.text).group(1)
    url = f"/app/invoices/{iid}/notice?kind=reminder&tone=firm"
    bad = e.c.post(url, content=f"csrf={tok}&text=We+will+call+the+police.&download=pdf", headers=FORM)
    assert bad.headers["content-type"].startswith("text/html")                                          # a text that fails the checks never becomes a PDF
    good = "Precision Metal Works: please pay invoice INV/1. If you have already paid, please let us know."
    r = e.c.post(url, content=f"csrf={tok}&text={good.replace(' ', '+')}&download=pdf", headers=FORM)
    assert r.headers["content-type"] == "application/pdf" and "notice-reminder.pdf" in r.headers["content-disposition"]
    _, txt = text_of(r.content)
    txt = " ".join(txt.split())
    assert "Precision Metal Works" in txt and "owner@precision.example" in txt and "please pay invoice INV/1" in txt and "not been reviewed by a lawyer" in txt and "does not send" in txt
    assert any(a["action"] == "notice.export" and "pdf" in a["detail"] for a in e.store.audit_entries())
