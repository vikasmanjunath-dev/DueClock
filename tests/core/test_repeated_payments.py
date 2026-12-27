"""D04: one payment typed by hand, matched from the bank and seen in Tally is deducted once."""
import pytest

from dueclock.core import store as store_module
from dueclock.core.adjustments import without_repeats
from tests.core.test_reconcile_api import RECS, env  # noqa: F401  (fixture)


def row(source, rupees, on, kind="payment"):
    return {"source": source, "kind": kind, "paise": rupees * 100, "event_date": on, "approximate": source == "tally"}


def kept(rows, reduction):
    return sorted((r["source"], r["paise"] // 100) for r in without_repeats(rows, reduction * 100))


@pytest.mark.parametrize("rows,reduction,expected", [
    ([row("manual", 40, "2027-05-20"), row("tally", 40, "2027-05-25")], 40, [("manual", 40)]),                 # typed, then Tally shows it
    ([row("tally", 40, "2027-05-25"), row("manual", 40, "2027-05-20")], 40, [("manual", 40)]),                 # Tally first, the real date typed later
    ([row("manual", 40, "2027-05-20"), row("bank", 40, "2027-05-21")], 40, [("bank", 40)]),                    # typed, then found on the statement
    ([row("tally", 70, "2027-05-25"), row("manual", 40, "2027-05-20")], 70, [("manual", 40), ("tally", 30)]),  # Tally shows more than was typed
    ([row("tally", 40, "2027-05-25"), row("manual", 30, "2027-06-02")], 40, [("manual", 30), ("tally", 40)]),  # a later payment Tally has not seen yet
    ([row("manual", 40, "2027-05-20")], 0, [("manual", 40)]),                                                  # not in Tally yet
    ([row("manual", 40, "2027-05-01"), row("bank", 40, "2027-05-28")], 80, [("bank", 40), ("manual", 40)]),    # two real payments of one amount
    ([row("manual", 10, "2027-05-20", "tds"), row("tally", 10, "2027-05-25")], 10, [("manual", 10)]),
])
def test_repeats_are_dropped_and_real_payments_kept(rows, reduction, expected):
    assert kept(rows, reduction) == expected


@pytest.mark.parametrize("second", ["tally", "bank"])
def test_the_interest_is_the_same_as_with_the_payment_recorded_once(env, tmp_path, monkeypatch, second):
    env.now = env.now.replace(month=6, day=1)
    monkeypatch.setattr(store_module, "now_iso", lambda: env.now.isoformat(timespec="seconds"))
    iid = env.inv("INV/1")["id"]
    assert env.post(f"/v1/invoices/{iid}/adjustments", {"kind": "payment", "amount": 40000, "date": "2027-05-20"}).status_code == 200
    if second == "tally":
        env.sync([{**RECS[0], "pending_amount": 60000}])
    else:
        env.import_csv('Date,Narration,Chq/Ref No,Withdrawal Amt,Deposit Amt\n20/05/27,UPI/412345678901/ZENITH TOOLING SYSTEMS/zenith@icici/INV/1,412345678901,,"40,000.00"\n')
        cid = env.credits()[40000.0]["id"]
        assert env.post(f"/v1/credits/{cid}/manual", {"allocations": [{"invoice_id": iid, "amount": 40000}]}).status_code == 200
    from dueclock.core.evaluation import facts_from_row
    stored = env.store.get_invoice(iid)
    assert len(stored["adjustments"]) == 2                                             # both records are kept
    facts, _ = facts_from_row(stored, env.store.get_supplier())
    assert [a.amount for a in facts.adjustments] == [40000.0] and facts.outstanding == 60000.0
    assert env.c.get(f"/v1/invoices/{iid}/certificate", headers=env.h).status_code == 200                        # the certificate still builds
