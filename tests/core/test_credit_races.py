"""One bank credit is one sum of money: however many people assign or confirm it at the same moment, no more than it holds is counted."""
import threading

import pytest

from dueclock.core import reconcile as R
from tests.core.test_twice import CSV, setup


def race(actions):
    gate, errors = threading.Barrier(len(actions)), []

    def go(f):
        gate.wait(timeout=10)
        try:
            f()
        except R.ReconError as ex:
            errors.append(str(ex))

    threads = [threading.Thread(target=go, args=(f,)) for f in actions]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    return errors


@pytest.mark.parametrize("attempt", range(5))
def test_two_bills_cannot_both_take_the_whole_credit(tmp_path, attempt):
    e = setup(tmp_path)
    assert e.c.post("/v1/credits/import", json={"format": "csv", "text": CSV}, headers=e.h).status_code < 300
    credit = e.store.list_credits()[0]
    bills = [i["id"] for i in e.store.list_invoices(True)]
    whole = credit["amount_paise"]
    errors = race([lambda i=i: R.assign_manually(e.store, credit["id"], [{"invoice_id": i, "paise": whole}], "owner") for i in bills])
    assert len(errors) == len(bills) - 1
    assert e.store.get_credit(credit["id"])["matched_paise"] == whole
    assert sum(int(i.get("unposted_paise") or 0) for i in e.store.list_invoices(True)) == whole


@pytest.mark.parametrize("attempt", range(5))
def test_the_same_credit_assigned_to_one_bill_by_many_counts_once(tmp_path, attempt):
    e = setup(tmp_path)
    e.c.post("/v1/credits/import", json={"format": "csv", "text": CSV}, headers=e.h)
    credit = e.store.list_credits()[0]
    errors = race([lambda: R.assign_manually(e.store, credit["id"], [{"invoice_id": e.iid, "paise": 1000_00}], "owner")] * 6)
    assert len(errors) == 5 and e.store.get_credit(credit["id"])["matched_paise"] == 1000_00
