"""F01: the whole system under random sequences of real actions, with the guardrails checked after every step.

Actions go through the HTTP routes people and the connector use. Invariants: no money column ever leaves its range; a reminder only goes to a
buyer who has agreed and not withdrawn, about a bill that is open, not disputed, not paused and not promised for later; at most one message
per buyer per day; and no screen ever answers with a server error. DUECLOCK_STATE_EXAMPLES raises the number of random runs.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import run_state_machine_as_test, RuleBasedStateMachine, initialize, invariant, rule

from dueclock.core.clock import RateTable
from dueclock.core.evaluation import evaluate_row
from dueclock.core.reminders import IST
from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}
BUYERS = {1: ("Zenith Tooling", "+91 98450 11111"), 2: ("Apex Parts", "+91 98450 22222"), 3: ("Zenith Unit Two", "98450-11111")}          # ledger 3 is the first firm again, on the same phone
BILLS = {1: (1, 100000, "2026-10-01"), 2: (1, 50000, "2026-12-01"), 3: (2, 80000, "2026-11-15"), 4: (2, 25000, "2026-12-28"), 5: (3, 60000, "2026-10-20")}
bills = st.sampled_from(sorted(BILLS))
buyers = st.sampled_from(sorted(BUYERS))


def record(n, pending):
    b, amount, on = BILLS[n]
    return rec(n, buyer=BUYERS[b][0], mobile=BUYERS[b][1], amount=amount, pending=pending, date_=on)


class Business(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.dir = tempfile.mkdtemp()

    @initialize()
    def open_the_books(self):
        self.e = Env(Path(self.dir), records=[record(n, BILLS[n][1]) for n in BILLS], optin=True)
        self.e.c.post("/app/login", content="key=" + self.e.h["X-API-Key"], headers=FORM)
        self.ids = {int(k.split("/")[1]): v["id"] for k, v in self.e.invoices().items()}
        self.sent_days = {}                      # (phone, IST day) -> messages
        self.stopped = set()                     # numbers whose holder said stop and has not said yes since

    def teardown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def row(self, n):
        return self.e.store.get_invoice(self.ids[n])

    def link(self, n):
        r = self.e.c.post(f"/v1/invoices/{self.ids[n]}/link", headers=self.e.h)
        return r.json()["url"].split("/p/")[1] if r.status_code == 200 else None

    def ok(self, response):
        assert response.status_code < 500, (response.status_code, response.text[:300])
        return response

    # ---- the accounting system
    @rule(n=bills, share=st.sampled_from([0.0, 0.25, 0.5, 1.0]))
    def tally_sync(self, n, share):
        self.ok(self.e.sync([record(n, round(BILLS[n][1] * share, 2))]))

    # ---- time and the sender
    @rule(days=st.integers(0, 25), hour=st.sampled_from([5, 5, 5, 6, 9, 13, 1, 16, 23]))          # UTC: mostly inside the Indian sending window
    def time_passes(self, days, hour):
        self.e.now = (self.e.now + timedelta(days=days)).replace(hour=hour)

    @rule()
    def reminders_run(self):
        before = len(self.e.sender.sent)
        state = {n: self.row(n) for n in BILLS}
        people = {n: self.e.store.get_buyer(state[n]["buyer_id"]) for n in BILLS}
        today = self.e.now.astimezone(IST).date().isoformat()
        supplier = self.e.store.get_supplier()
        self.ok(self.e.c.post("/v1/reminders/run", headers=self.e.h))
        for message in self.e.sender.sent[before:]:
            number = [v for v in message["vars"] if str(v).startswith("INV/")]
            assert number, message
            n = int(number[0].split("/")[1])
            bill, buyer, kind = state[n], people[n], message["template"]
            open_paise = round(evaluate_row(bill, supplier, self.e.now.astimezone(IST).date(), RateTable.default()).outstanding * 100)       # what the screens show
            assert buyer["opt_in_at"] and not buyer["opted_out_at"], f"INV/{n}: {kind} without consent"
            assert not bill["paused"], f"INV/{n}: {kind} while paused"
            if "payment_received" in kind:
                assert bill["outstanding_paise"] == 0, f"INV/{n}: thanked for a payment that is not complete"
            else:
                assert open_paise > 0, f"INV/{n}: {kind} about a settled bill"
                assert bill["status"] not in ("DISPUTED", "PAID"), f"INV/{n}: {kind} while {bill['status']}"
                quoted = float(str(message["vars"][3]).replace(",", ""))
                assert round(quoted * 100) == open_paise, f"INV/{n}: {kind} quotes {quoted} when {open_paise / 100} is open"
                if "promise_confirmation" not in kind:                                  # "we noted your date" is the one message a promise allows
                    assert not (bill["promised_date"] or "") > today, f"INV/{n}: {kind} before the promised date {bill['promised_date']}"
            assert message["to"][-10:] not in self.stopped, f"a message to {message['to']}, which said stop"
            key = (message["to"], today)
            self.sent_days[key] = self.sent_days.get(key, 0) + 1
            assert self.sent_days[key] <= 1, f"two messages to {message['to']} on {today}"

    # ---- the owner
    @rule(n=bills, agreed=st.sampled_from([True, True, True, False]))
    def consent(self, n, agreed):
        buyer = self.row(n)["buyer_id"]
        if agreed:
            self.ok(self.e.c.put(f"/v1/buyers/{buyer}/opt-in", json={"source": "test"}, headers=self.e.h))
            self.stopped.discard(self.number_of(buyer))
        else:
            self.e.store.opt_out(buyer, self.e.now.isoformat(timespec="seconds"))

    @rule(n=bills, paused=st.booleans())
    def pause(self, n, paused):
        self.e.store.set_invoice_paused(self.ids[n], paused)

    @rule(n=bills)
    def settle_dispute(self, n):
        self.e.store.resolve_dispute(self.ids[n])

    @rule(n=bills, kind=st.sampled_from(["payment", "credit_note", "tds", "advance"]), amount=st.sampled_from([1, 5000, 25000, 50000, 100000, 200000]), back=st.integers(0, 40))
    def record_adjustment(self, n, kind, amount, back):
        on = (self.e.now.astimezone(IST).date() - timedelta(days=back)).isoformat()
        self.ok(self.e.c.post(f"/v1/invoices/{self.ids[n]}/adjustments", json={"kind": kind, "date": on, "amount": amount}, headers=self.e.h))

    @rule(n=bills)
    def remove_adjustment(self, n):
        have = self.e.store.list_adjustments(self.ids[n])
        if have:
            self.ok(self.e.c.delete(f"/v1/invoices/{self.ids[n]}/adjustments/{have[-1]['id']}", headers=self.e.h))

    # ---- the bank
    @rule(n=bills, amount=st.sampled_from([5000, 25000, 50000, 80000, 100000, 130000, 150000]), named=st.booleans())
    def bank_credit(self, n, amount, named):
        day = self.e.now.astimezone(IST).date()
        narration = f"NEFT {BUYERS[BILLS[n][0]][0]}" + (f" INV/{n}" if named else "")
        csv = f"Date,Narration,Debit,Credit\n{day:%d/%m/%Y},{narration} {len(self.e.store.list_credits())},,{amount}.00\n"
        self.ok(self.e.c.post("/v1/credits/import", json={"format": "csv", "text": csv}, headers=self.e.h))

    def matches(self, status):
        return [m for c in self.e.store.list_credits() for m in self.e.store.matches_for_credit(c["id"]) if m["status"] == status]

    @rule(pick=st.integers(0, 50), action=st.sampled_from(["confirm", "reject"]))
    def decide_match(self, pick, action):
        found = self.matches("suggested")
        if found:
            self.ok(self.e.c.post(f"/v1/matches/{found[pick % len(found)]['id']}/{action}", headers=self.e.h))

    @rule(pick=st.integers(0, 50))
    def undo_match(self, pick):
        found = self.matches("confirmed")
        if found:
            self.ok(self.e.c.post(f"/v1/matches/{found[pick % len(found)]['id']}/unconfirm", headers=self.e.h))

    @rule(pick=st.integers(0, 50), n=bills, amount=st.sampled_from([1000, 25000, 100000]))
    def assign_by_hand(self, pick, n, amount):
        credits = self.e.store.list_credits()
        if credits:
            self.ok(self.e.c.post(f"/v1/credits/{credits[pick % len(credits)]['id']}/manual", json={"allocations": [{"invoice_id": self.ids[n], "amount": amount}]}, headers=self.e.h))

    # ---- the owner, on the buyer's page
    def number_of(self, buyer_id):
        return "".join(c for c in (self.e.store.get_buyer(buyer_id).get("mobile") or "") if c.isdigit())[-10:]

    def screen(self, buyer_id, path, **data):
        self.e.c.post("/app/login", content="key=" + self.e.h["X-API-Key"], headers=FORM)              # time has passed: sign in again
        token = self.e.c.get(f"/app/buyers/{buyer_id}").text.split('name="csrf" value="')[1].split('"')[0]
        self.ok(self.e.c.post(f"/app/buyers/{buyer_id}/{path}", content=urlencode({"csrf": token, **data}), headers=FORM))

    @rule(n=bills, ahead=st.integers(0, 30), again=st.sampled_from([0, 3, 10]))
    def note_a_call(self, n, ahead, again):
        today = self.e.now.astimezone(IST).date()
        extra = {"next": (today + timedelta(days=again)).isoformat()} if again else {}
        self.screen(self.row(n)["buyer_id"], "followups", kind="call", outcome="promised", promised=(today + timedelta(days=ahead)).isoformat(), **{"bill_" + self.ids[n]: "on"}, **extra)

    @rule(n=bills, pick=st.integers(0, 9))
    def delete_a_note(self, n, pick):
        buyer = self.row(n)["buyer_id"]
        notes = self.e.store.followups(buyer)
        if notes:
            self.screen(buyer, f"followups/{notes[pick % len(notes)]['id']}/delete")

    @rule(n=bills, number=st.sampled_from(["", "+91 98450 11111", "9845022222", "098450 33333"]), then_agrees=st.booleans())
    def change_number(self, n, number, then_agrees):
        buyer = self.row(n)["buyer_id"]
        self.screen(buyer, "contact", mobile=number, email="")
        if then_agrees and number:                                             # the owner asks the person at the new number
            self.consent(n, True)

    @rule(n=bills)
    def buyer_says_stop(self, n):
        token, number = self.link(n), self.number_of(self.row(n)["buyer_id"])
        if token and number:
            r = self.ok(self.e.c.post(f"/p/{token}/privacy", content="kind=withdraw", headers=FORM, follow_redirects=False))
            if r.status_code == 303:
                self.stopped.add(number)

    # ---- the buyer
    @rule(n=bills, ahead=st.integers(1, 40))
    def buyer_promises(self, n, ahead):
        token = self.link(n)
        if token:
            on = (self.e.now.astimezone(IST).date() + timedelta(days=ahead)).isoformat()
            self.ok(self.e.c.post(f"/p/{token}/promise", content=f"date={on}", headers=FORM))

    @rule(n=bills)
    def buyer_disputes(self, n):
        token = self.link(n)
        if token:
            self.ok(self.e.c.post(f"/p/{token}/dispute", content="reason=Other", headers=FORM))

    @rule(n=bills)
    def buyer_looks(self, n):
        token = self.link(n)
        if token:
            for path in (f"/p/{token}", f"/p/{token}/statement"):
                self.ok(self.e.c.get(path))

    @rule(path=st.sampled_from(["/app", "/app/buyers", "/app/worklist", "/app/payments", "/app/insights", "/app/report", "/app/treds", "/app/ask?q=who+is+late", "invoice"]), n=bills)
    def owner_looks(self, path, n):
        self.ok(self.e.c.get(f"/app/invoices/{self.ids[n]}" if path == "invoice" else path))

    # ---- always true
    @invariant()
    def money_stays_in_range(self):
        if not hasattr(self, "e"):
            return
        for n in BILLS:
            r = self.row(n)
            assert 0 <= r["outstanding_paise"] <= r["amount_paise"], (n, r["outstanding_paise"], r["amount_paise"])
            assert int(r.get("unposted_paise") or 0) >= 0, (n, r["unposted_paise"])
        for c in self.e.store.list_credits():
            confirmed = sum(a["paise"] for m in self.e.store.matches_for_credit(c["id"]) if m["status"] == "confirmed" for a in m["allocations"])
            assert confirmed <= c["amount_paise"] and confirmed == c["matched_paise"], (confirmed, c["matched_paise"], c["amount_paise"])


Business.TestCase.settings = settings(max_examples=int(os.environ.get("DUECLOCK_STATE_EXAMPLES", "6")), stateful_step_count=30, deadline=None,
                                      suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much], print_blob=True)
TestBusiness = Business.TestCase


def test_the_random_runs_really_do_send_messages():
    """A guard on the test above: its message rules are worthless if nothing is ever sent."""
    sent = []

    class Counting(Business):
        def teardown(self):
            sent.append(len(self.e.sender.sent))
            super().teardown()

    run_state_machine_as_test(Counting, settings=settings(max_examples=8, stateful_step_count=30, deadline=None, database=None, derandomize=True,
                                                          suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much]))
    assert sum(sent) > 10, sent
