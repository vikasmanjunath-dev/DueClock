"""What the sign of a Tally balance means, and what the check command tells the owner about it."""
from dueclock.connector.tally_check import _parse
from dueclock.core.tally_parse import parse_tally_response

NESTED = ("<ENVELOPE><BILL><BILLREF>A1</BILLREF><PARTYNAME>Zenith</PARTYNAME><BILLDATE>20260901</BILLDATE>"
          "<OPENINGBALANCE>{o}</OPENINGBALANCE><CLOSINGBALANCE>{c}</CLOSINGBALANCE></BILL></ENVELOPE>")


def flat(*amounts):
    rows = "".join(f"<BILLFIXED><BILLDATE>1-Sep-26</BILLDATE><BILLREF>A{i}</BILLREF><BILLPARTY>Zenith</BILLPARTY></BILLFIXED><BILLCL>{a}</BILLCL>" for i, a in enumerate(amounts))
    return f"<ENVELOPE>{rows}</ENVELOPE>"


def pending(xml):
    return [r["pending_amount"] for r in parse_tally_response(xml).records]


def test_a_bill_that_opened_as_owed_and_closed_the_other_way_is_not_owed():
    assert pending(NESTED.format(o="-1000.00", c="200.00")) == [0.0]
    assert pending(NESTED.format(o="-1000.00", c="-200.00")) == [200.0]
    assert pending(NESTED.format(o="1000.00", c="200.00")) == [200.0]          # no signs: still read as owed


def test_the_check_counts_how_each_balance_was_read():
    g = _parse(flat("-1000.00", "-500.00", "200.00", "300.00 Cr"))["signs"]
    assert g == {"minus": 2, "dr": 0, "cr": 1, "unmarked": 1, "left_out_as_owed_to_buyer": 2}
