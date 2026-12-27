"""Bank statement CSV variants read the same (T-227)."""
import pytest

from dueclock.core.bank_import import parse_csv

HEAD, ROW = "date,narration,deposit", "05/01/2027,NEFT ACME,500"
PLAIN = f"{HEAD}\n{ROW}"
VARIANTS = {"bom": "\ufeff" + PLAIN, "semicolon": PLAIN.replace(",", ";"), "tab": PLAIN.replace(",", "\t"), "pipe": PLAIN.replace(",", "|"),
            "crlf": PLAIN.replace("\n", "\r\n") + "\r\n", "cr": PLAIN.replace("\n", "\r"), "preamble": "My Bank\nAccount; 123; savings\n\n" + PLAIN,
            "indian_amount": f'{HEAD}\n05/01/2027,NEFT ACME,"500.00"', "rupee": f"{HEAD}\n05/01/2027,NEFT ACME,₹500", "blank_headers": "date,,narration,deposit,\n05/01/2027,,NEFT ACME,500,",
            "semicolon_in_narration": f"{HEAD}\n05/01/2027,NEFT ACME; inv 1; thanks,500", "semicolon_file_comma_amount": 'date;narration;deposit\n05/01/2027;NEFT ACME;1,500'}


def read(text):
    r = parse_csv(text)
    return r, [c for c in getattr(r, "rows", getattr(r, "credits", []))]


@pytest.mark.parametrize("name", sorted(VARIANTS))
def test_variant_reads_one_credit(name):
    result, rows = read(VARIANTS[name])
    assert len(rows) == 1 and result.errors == [], (name, result.errors)
