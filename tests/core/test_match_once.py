"""E11: a credit is not offered the same allocation twice, and no invoice is pre-chosen for it."""
from dueclock.core.matching import suggest
from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def inv(i, number, paise, on="2026-09-01"):
    return {"id": f"i{i}", "invoice_number": number, "invoice_date": on, "buyer_id": "b", "buyer_name": "Kaveri Hydraulics", "effective_paise": paise}


def test_a_combination_the_money_never_reaches_is_not_a_second_match():
    out = suggest({"txn_date": "2026-12-20", "amount_paise": 45_000_000, "narration": "NEFT KAVERI HYDRAULICS DMW/101", "payer_name": None},
                  [inv(1, "DMW/101", 45_000_000), inv(2, "DMW/111", 880_000, "2026-11-01")])
    seen = [tuple((a["invoice_id"], a["paise"]) for a in s.allocations) for s in out]
    assert len(seen) == len(set(seen)) and seen[0] == (("i1", 45_000_000),)


def test_the_assign_list_starts_empty_and_credits_come_before_the_import_box(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10"), rec(2, buyer="Apex Parts", date_="2026-09-11")])
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    page = e.c.get("/app/payments").text
    token = page.split('name="csrf" value="')[1].split('"')[0]
    csv = "Date,Narration,Debit,Credit\n10/12/2026,UPI SOMEONE,,777.00\n"
    from urllib.parse import urlencode
    e.c.post("/app/credits/import", content=urlencode({"csrf": token, "text": csv}), headers=FORM)
    page = e.c.get("/app/payments").text
    assert '<option value="">Choose an invoice</option>' in page and 'name="invoice_id" required' in page
    assert page.index("Assign payment") < page.index("Import a bank statement")
