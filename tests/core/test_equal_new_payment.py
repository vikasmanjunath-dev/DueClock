"""A new payment equal to a receipt Tally shows: the system does not decide by itself, says what it did, and can be corrected."""
from dueclock.core import reconcile
from dueclock.core.bank_import import parse_rows
from tests.core.test_receipt_counted_once import TODAY, Bill


def test_it_is_not_confirmed_automatically(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    rows = parse_rows([{"date": TODAY.isoformat(), "amount": "60000", "narration": "NEFT INV/1 Zenith Tooling"}], "rows")
    out = reconcile.import_credits(b.store, rows, auto_confirm_at=0.5)
    assert b.store.get_credit(out["credit_ids"][0])["status"] == "suggested"      # 60,000 is free to take, but Tally also shows 40,000
    assert b.owed() == 60000


def test_the_match_says_it_was_not_taken_off_again_and_can_be_put_right(tmp_path):
    b = Bill(tmp_path)
    b.sync(60000)
    c = b.credit(40000)
    b.client.post(f"/v1/credits/{c}/manual", headers={"X-Api-Key": b.key}, json={"allocations": [{"invoice_id": b.inv["id"], "amount": 40000}]})
    match = b.client.get(f"/v1/credits/{c}", headers={"X-Api-Key": b.key}).json()["matches"][0]
    assert match["allocations"][0]["already_in_tally"] == 40000
    b.client.post("/app/login", data={"key": b.key})
    assert "was already in Tally, so not taken off again" in b.client.get("/app/payments").text
    b.undo(match["id"])
    reconcile.assign_manually(b.store, c, [{"invoice_id": b.inv["id"], "paise": 4_000_000}], "owner", in_tally=False)
    assert b.owed() == 20000
