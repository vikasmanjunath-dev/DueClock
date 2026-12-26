"""D07: a buyer's advance or overpayment in Bills Receivable is not money the buyer owes."""
import pytest

from dueclock.core.tally_parse import is_credit_balance, parse_tally_response


def flat(*amounts):
    return "<ENVELOPE>" + "".join(f"<BILLFIXED><BILLDATE>1-Apr-26</BILLDATE><BILLREF>R{i}</BILLREF><BILLPARTY>P{i}</BILLPARTY></BILLFIXED><BILLCL>{a}</BILLCL><BILLDUE>1-May-26</BILLDUE>"
                                  for i, a in enumerate(amounts)) + "</ENVELOPE>"


@pytest.mark.parametrize("amounts,owed,credits", [
    (["-11800.00", "5000.00"], [11800.0], 1),                      # Tally's signs: negative is owed to you
    (["-11,800.00", "5,000.00 Cr", "-1.00"], [11800.0, 1.0], 1),
    (["11800.00", "5000.00"], [11800.0, 5000.0], 0),               # an export without signs
    (["11,800.00 Dr", "5,000.00 Cr"], [11800.0], 1),
    (["5000.00 Cr"], [], 1),
])
def test_flat_report(amounts, owed, credits):
    r = parse_tally_response(flat(*amounts))
    assert ([x["pending_amount"] for x in r.records], r.credits, r.errors) == (owed, credits, [])


def test_an_overpaid_bill_in_the_nested_form_owes_nothing():
    xml = ("<ENVELOPE><BILLOUTSTANDING><BILLREF>A</BILLREF><PARTYNAME>P</PARTYNAME><BILLDATE>20260401</BILLDATE>"
           "<BILLOPENING>1,000.00 Dr</BILLOPENING><BILLCL>200.00 Cr</BILLCL></BILLOUTSTANDING></ENVELOPE>")
    r = parse_tally_response(xml)
    assert [x["pending_amount"] for x in r.records] == [0.0], (r.records, r.errors)


def test_zero_is_not_a_credit():
    assert not is_credit_balance("0.00", True) and not is_credit_balance("", True) and not is_credit_balance("(500.00)", True)
