"""D01-D04: money from one bank credit, and money owed on one invoice, are never counted more than once."""
import threading
import time

from tests.core.test_reconcile_api import CSV, env  # noqa: F401  (fixture)


def manual(env, credit_id, *pairs):
    return env.post(f"/v1/credits/{credit_id}/manual", {"allocations": [{"invoice_id": env.inv(n)["id"], "amount": a} for n, a in pairs]})


def test_listing_one_invoice_twice_cannot_exceed_what_it_owes(env):
    env.import_csv()
    cid = env.credits()[100000.0]["id"]
    r = manual(env, cid, ("INV/2", 40000), ("INV/2", 40000))                 # INV/2 owes 50,000
    assert r.status_code in (409, 422), r.text
    assert env.inv("INV/2")["unposted_payments"] == 0.0 and env.inv("INV/2")["outstanding"] == 50000.0


def test_simultaneous_manual_assignments_cannot_spend_a_credit_twice(env, monkeypatch):
    env.import_csv()
    cid = env.credits()[100000.0]["id"]
    real = type(env.store).get_credit

    def slow(self, credit_id):
        row = real(self, credit_id)
        time.sleep(0.05)                                                      # widen the gap between reading the credit and using what was read
        return row
    monkeypatch.setattr(type(env.store), "get_credit", slow)
    codes, gate = [], threading.Barrier(2)

    def go(number, amount):
        gate.wait()
        codes.append(manual(env, cid, (number, amount)).status_code)
    ts = [threading.Thread(target=go, args=a) for a in (("INV/1", 90000), ("INV/3", 70000))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    monkeypatch.undo()
    assert sorted(codes) == [200, 409], codes
    assert env.inv("INV/1")["unposted_payments"] + env.inv("INV/3")["unposted_payments"] <= 100000.0


def test_the_same_statement_again_adds_nothing(env):
    first, again = env.import_csv().json(), env.import_csv().json()
    assert again["imported"] == 0 and again["duplicates"] == first["imported"]
    assert len(env.c.get("/v1/credits", headers=env.h).json()["credits"]) == first["imported"]
    shouted = CSV.replace("zenith@icici", "ZENITH@ICICI")                     # the same transaction, printed differently by the bank
    assert env.import_csv(shouted).json()["imported"] == 0


def test_undoing_one_of_two_allocations_leaves_the_other(env):
    env.import_csv()
    cid = env.credits()[100000.0]["id"]
    assert manual(env, cid, ("INV/1", 30000)).status_code == 200
    assert manual(env, cid, ("INV/2", 20000)).status_code == 200
    mine = [m for m in env.credits()[100000.0]["matches"] if m["status"] == "confirmed" and m["allocations"][0]["invoice_number"] == "INV/1"]
    assert env.post(f"/v1/matches/{mine[0]['id']}/unconfirm").status_code == 200
    assert (env.inv("INV/1")["unposted_payments"], env.inv("INV/2")["unposted_payments"]) == (0.0, 20000.0)
    assert env.credits()[100000.0]["status"] == "partial"
    assert [a["paise"] for a in env.store.list_adjustments(env.inv("INV/2")["id"]) if a["source"] == "bank"] == [2000000]
    assert not [a for a in env.store.list_adjustments(env.inv("INV/1")["id"]) if a["source"] == "bank"]
