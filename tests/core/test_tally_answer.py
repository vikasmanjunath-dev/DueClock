"""The owner says whether a bank credit is money Tally already shows: one receipt paid by two transfers, TDS and rounding are counted once."""
import re

from dueclock.core import reconcile
from tests.core.test_receipt_counted_once import Bill


def give(b, credit_id, rupees, in_tally):
    return reconcile.assign_manually(b.store, credit_id, [{"invoice_id": b.inv["id"], "paise": round(rupees * 100)}], "owner", in_tally=in_tally)


def test_one_tally_receipt_paid_by_two_transfers(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    give(b, b.credit(25000), 25000, True)
    give(b, b.credit(15000), 15000, None)                  # what is left of the receipt is now an exact amount
    assert b.owed() == 60000


def test_a_receipt_with_tds_on_a_bill_tally_shows_paid(tmp_path):
    b = Bill(tmp_path)
    b.sync(0)
    give(b, b.credit(98000), 98000, True)
    assert b.owed() == 0


def test_saying_new_money_overrides_the_exact_amount(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    give(b, b.credit(40000), 40000, False)
    assert b.owed() == 20000


def test_saying_already_in_tally_is_refused_when_tally_shows_nothing(tmp_path):
    b = Bill(tmp_path)
    try:
        give(b, b.credit(40000), 40000, True)
    except reconcile.ReconError:
        pass
    else:
        raise AssertionError("accepted")
    assert b.owed() == 100000


def test_the_api_and_the_owner_screen_ask(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    c = b.credit(25000)
    mid = b.store.add_match(c, "suggested", 0.9, "rules", [], [{"invoice_id": b.inv["id"], "invoice_number": "INV/1", "paise": 2_500_000}])
    client, key = b.client, b.key
    seen = client.get(f"/v1/credits/{c}", headers={"X-Api-Key": key}).json()["matches"][0]["tally_question"]
    assert seen == {"unclaimed": 40000.0, "default_in_tally": False}
    client.post("/app/login", data={"key": key})
    page = client.get("/app/payments").text
    csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)
    assert 'value="no" checked' in page and "Is this that money?" in page
    client.post(f"/app/matches/{mid}/confirm", data={"csrf": csrf, "in_tally": "yes"})
    assert b.owed() == 60000
