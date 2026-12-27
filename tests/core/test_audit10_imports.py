"""Tenth audit: overdraft and newest-first statements, preambles, long PDFs, and advances written "Cr"."""
import os
import sys

import pytest

from dueclock.core.bank_import import parse_csv, parse_pdf, parse_pdf_text
from dueclock.core.pdfwrite import render
from dueclock.core.tally_parse import parse_export_rows

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "sdk", "python"))
import dueclock_connector as K                                                    # noqa: E402


def got(r):
    return [(c["txn_date"], c["amount_paise"] / 100) for c in r.credits], r.ignored_debits


@pytest.mark.parametrize("text", [
    "Opening Balance 10000.00 Dr\n01/04/2026 NEFT IN 1000.00 9000.00 Dr\n02/04/2026 CHQ PAID 2000.00 11000.00 Dr\n",
    "Opening Balance -10000.00\n01/04/2026 NEFT IN 1000.00 -9000.00\n02/04/2026 CHQ PAID 2000.00 -11000.00\n",
    "Opening Balance Dr 500.00\n01/04/2026 NEFT IN 1000.00 500.00 Cr\n02/04/2026 CHQ PAID 2000.00 1500.00 Dr\n",
])
def test_an_overdrawn_account_reads_the_right_way_round(text):
    assert got(parse_pdf_text(text)) == ([("2026-04-01", 1000.0)], 1)


@pytest.mark.parametrize("opening", ["", "Opening Balance 9500.00\n"])
def test_newest_first_with_equal_amounts_never_imports_a_debit(opening):
    r = parse_pdf_text(opening + "03/04/2026 NEFT OUT 500.00 9000.00\n02/04/2026 NEFT OUT 500.00 9500.00\n01/04/2026 NEFT IN 500.00 10000.00\n")
    assert got(r) == ([("2026-04-01", 500.0)] if opening else [], 2)


def test_rows_of_one_day_that_read_either_way_are_not_guessed():
    r = parse_pdf_text("Opening Balance 9500.00\n01/04/2026 OUT 500.00 9000.00\n01/04/2026 OUT 500.00 9500.00\n01/04/2026 IN 500.00 10000.00\n")
    assert got(r) == ([("2026-04-01", 500.0)], 1) and len(r.errors) == 1          # the middle row reads either way: refused, not guessed


def test_a_preamble_line_is_not_the_header():
    r = parse_csv("Account Details as on date 05/04/2026\nDate,Narration,Deposit Amt.,Withdrawal Amt.\n01/04/2026,NEFT,1000,\n")
    assert got(r) == ([("2026-04-01", 1000.0)], 0) and not r.errors


def test_a_pdf_over_the_page_limit_is_refused_not_cut_short():
    pytest.importorskip("pypdf")
    body = "Opening Balance 0.00\n" + "\n".join(f"01/04/2026 NEFT R{i} 1.00 {i}.00" for i in range(1, 2501))
    r = parse_pdf(render([], "Stmt", body))
    assert not r.credits and "too long to read in full" in r.errors[0]


def test_an_advance_is_not_a_receivable():
    row = {"invoice_number": "ADV1", "date": "01/04/2026", "party": "A", "amount": "500", "pending": "500 Cr"}
    r = parse_export_rows([row, {**row, "amount": "500 Cr", "pending": ""}])
    assert r.records == [] and r.credits == 2 and r.errors == []


def test_sdk_keeps_the_sign():
    assert [K.parse_amount(t) for t in ("-500", "Rs. -500", "500 CR", "500 Dr", "(500)")] == [-500, -500, -500, 500, -500]
