"""A damaged upload (one unclosed quote in a large file, or XML naming an unknown encoding) is a message about the file, not a server error."""
import pytest

from dueclock.core import bank_import, contacts_import, scan, tally_parse

HUGE = '"' + "a" * 200_000


def test_contacts_import_reports_an_unreadable_file():
    assert "could not be read" in contacts_import.plan("Buyer,Mobile\n" + HUGE, [])["error"]


def test_bank_statement_reports_an_unreadable_file():
    res = bank_import.parse_csv("Date,Narration,Credit,Balance\n" + HUGE)
    assert not res.credits and "could not be read" in res.errors[0], res


def test_exposure_scan_reports_an_unreadable_file():
    recs, errs = scan.parse_payables_csv("Vendor,Bill Date,Amount\n" + HUGE)
    assert recs == [] and "could not be read" in errs[0]


@pytest.mark.parametrize("xml", ['<?xml version="1.0" encoding="bogus"?><A/>', "<?xml version='1.0' encoding='utf-32'?><A/>", "<A>&nope;</A>", "<A>\x00</A>"])
def test_odd_xml_is_reported_by_both_readers(xml):
    assert tally_parse.parse_tally_response(xml).records == []
    assert scan.parse_payables_xml(xml)[0] == []
