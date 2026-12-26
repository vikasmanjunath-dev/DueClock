"""Column layouts as Indian banks export them: money in is read, money out is never mistaken for it (B-118, B-119)."""
import pytest

from dueclock.core.bank_import import parse_csv, parse_rows

LAYOUTS = {
    "hdfc": "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n01/12/26,NEFT ZENITH,123,01/12/26,,100000.00,500000.00\n02/12/26,RENT,124,02/12/26,5000.00,,495000.00\n",
    "icici": "S No.,Value Date,Transaction Date,Cheque Number,Transaction Remarks,Withdrawal Amount (INR ),Deposit Amount (INR ),Balance (INR )\n1,01/12/2026,01/12/2026,,NEFT ZENITH,0,100000.00,500000.00\n2,02/12/2026,02/12/2026,,RENT,5000.00,0,495000.00\n",
    "sbi": "Txn Date,Value Date,Description,Ref No./Cheque No.,Debit,Credit,Balance\n1 Dec 2026,1 Dec 2026,NEFT ZENITH,UTR1,,\"1,00,000.00\",500000\n2 Dec 2026,2 Dec 2026,RENT,UTR2,\"5,000.00\",,495000\n",
    "kotak": "Sl. No.,Transaction Date,Value Date,Description,Chq / Ref No.,Amount,Dr / Cr,Balance\n1,01-12-2026,01-12-2026,NEFT ZENITH,UTR1,\"1,00,000.00\",CR,500000\n2,02-12-2026,02-12-2026,RENT,UTR2,\"5,000.00\",DR,495000\n",
    "axis": "Tran Date,CHQNO,PARTICULARS,DR,CR,BAL,SOL\n01-12-2026,,NEFT ZENITH,,100000.00,500000,1\n02-12-2026,,RENT,5000.00,,495000,1\n",
    "signed": "Date,Description,Amount\n01-12-2026,NEFT ZENITH,100000\n02-12-2026,RENT,-5000\n",
    "brackets": "Date,Description,Amount (INR)\n01-12-2026,NEFT ZENITH,100000\n02-12-2026,RENT,(5000.00)\n",
    "suffix": "Date,Narration,Amount\n01-12-2026,NEFT ZENITH,\"1,00,000.00 Cr\"\n02-12-2026,RENT,\"5,000.00 Dr\"\n",
    "type": "Date,Narration,Type,Amount\n01-12-2026,NEFT ZENITH,CREDIT,100000\n02-12-2026,RENT,DEBIT,5000\n",
    "reversal": "Date,Narration,Withdrawal,Deposit\n01-12-2026,NEFT ZENITH,,100000\n02-12-2026,REVERSAL,,-5000\n",
}


@pytest.mark.parametrize("bank", sorted(LAYOUTS))
def test_only_the_money_that_came_in_is_imported(bank):
    r = parse_csv(LAYOUTS[bank])
    assert [(c["txn_date"], c["amount_paise"]) for c in r.credits] == [("2026-12-01", 10000000)] and r.ignored_debits == 1 and r.errors == []


def test_an_unreadable_direction_is_refused_not_guessed():
    r = parse_csv("Date,Narration,Amount,Dr/Cr\n01-12-2026,NEFT,100,??\n")
    assert r.credits == [] and "could not tell money in from money out" in r.errors[0]


def test_a_type_column_that_names_the_method_is_ignored():
    assert len(parse_csv("Date,Narration,Type,Amount\n01-12-2026,ZENITH,NEFT,100\n").credits) == 1
    assert parse_rows([{"Date": "2026-12-01", "Narration": "x", "amount": "100"}]).credits[0]["amount_paise"] == 10000


def test_amounts_as_people_write_them():
    from dueclock.core.http_extras import form_amount
    from dueclock.core.tally_parse import parse_amount
    assert [form_amount(x) for x in ("₹1,00,000", "Rs. 500", "rs500.50", "INR 2,000/-", " 75 ", "-5")] == [100000, 500, 500.5, 2000, 75, -5]
    for bad in ("", "1 lakh", "abc", "nan", "inf", "5 Rs 5"):
        with pytest.raises(ValueError):
            form_amount(bad)
    assert parse_amount("1,00,000.00/-") == 100000


@pytest.mark.parametrize("written", ["01/12/2026", "01/12/26", "01-12-2026", "1-Dec-2026", "01-Dec-26", "1 Dec 2026", "01.12.26", "2026/12/01", "2026-12-01", "01/Dec/2026", "1 December 2026",
                                     "01/12/2026 10:30:00", "01-12-2026 9:05 PM", "2026-12-01T23:59:00"])
def test_dates_as_banks_write_them(written):
    assert parse_rows([{"Date": written, "Narration": "x", "Credit": "1"}]).credits[0]["txn_date"] == "2026-12-01"
