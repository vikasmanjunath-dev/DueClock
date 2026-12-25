"""Damaged and hostile uploads are refused with a message, never a server error (T-109, T-110, T-111)."""
import base64

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from dueclock.core.bank_import import parse_csv, parse_pdf
from dueclock.core.contacts_import import plan
from dueclock.core.evidence import validate
from dueclock.core.extract import to_text
from dueclock.core.scan import parse_payables_csv
from tests.core.test_owner_ui import Env

HEAD = "date,narration,credit,debit\n"
JUNK = [b"", b"%PDF-1.7", b"%PDF-1.7\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF", b"\x89PNG\r\n\x1a\n", b"PK\x03\x04", b"\x00" * 4096, b"%PDF" + b"<<" * 20000]


@pytest.mark.parametrize("data", JUNK)
def test_a_damaged_statement_pdf_is_refused_not_crashed(data):
    try:
        parse_pdf(data)
    except ValueError:
        pass


@pytest.mark.parametrize("data", JUNK)
@pytest.mark.parametrize("filename", ["a.pdf", "a.txt", "a.json"])
def test_reading_text_from_a_damaged_paper_never_crashes(data, filename):
    try:
        to_text(data, filename)
    except ValueError:
        pass


@settings(max_examples=600, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(text=st.one_of(st.text(max_size=200), st.text(alphabet=',;"\n\r\t0123456789.-/ aAcC\x00\ufeff', max_size=200).map(lambda s: HEAD + s)))
def test_any_text_given_as_a_bank_csv_is_parsed_or_refused(text):
    try:
        parse_csv(text)
    except ValueError:
        pass


def test_a_very_long_line_in_any_csv_upload_is_an_ordinary_refusal():
    long = "x" * 200_000
    with pytest.raises(ValueError):
        parse_csv(HEAD + "01/01/2027," + long + ",10,\n")
    assert parse_payables_csv("Vendor,Bill Date,Amount\n" + long + ",01/01/2027,10\n")[1]
    assert plan("name,mobile\n" + long + ",9999999999\n", [])["error"]


@pytest.mark.parametrize("filename", ["a.pdf", "a.png", "a.jpg"])
def test_a_file_whose_bytes_do_not_match_its_name_is_refused(filename):
    with pytest.raises(ValueError):
        validate("POD", filename, b"MZ\x90\x00 this is a program")


def test_the_upload_route_answers_damaged_base64_and_bytes_politely(tmp_path):
    e = Env(tmp_path)
    iid = e.inv("INV/1")["id"]
    for content in ["!!!!", "", base64.b64encode(b"MZ").decode(), "A" * 7_000_000]:
        r = e.c.post(f"/v1/invoices/{iid}/evidence", json={"kind": "POD", "filename": "a.pdf", "content_base64": content}, headers=e.h)
        assert 400 <= r.status_code < 500, (content[:10], r.status_code)
