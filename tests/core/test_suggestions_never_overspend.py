"""Whatever arrives at the bank, a suggested match never gives a bill more than it owes or spends more than the credit holds."""
from hypothesis import HealthCheck, given, settings, strategies as st

from dueclock.core import reconcile as R
from tests.core.test_reminders import Env, rec

amounts = st.sampled_from([1000, 2500, 40000, 60000, 100000, 100001])
bills = st.lists(st.tuples(amounts, st.sampled_from([0.0, 0.25, 0.5, 1.0]), st.sampled_from(["Zenith Tooling", "Apex Auto"])), min_size=1, max_size=4)
credits = st.lists(st.tuples(amounts, st.sampled_from(["NEFT ZENITH TOOLING INV/1", "NEFT APEX AUTO INV/2 INV/3", "UPI SOMEONE", "RTGS ZENITH TOOLING"])), min_size=1, max_size=4)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(bills=bills, credits=credits)
def test_suggestions_stay_within_the_bill_and_the_credit(tmp_path_factory, bills, credits):
    records = [rec(n, buyer=who, amount=a, pending=round(a * share, 2), mobile="+91 98450 1234" + str(int(who == "Apex Auto")), date_="2026-10-01")
               for n, (a, share, who) in enumerate(bills, 1)]
    e = Env(tmp_path_factory.mktemp("m"), records=records)
    text = "Date,Narration,Debit,Credit\n" + "".join(f"{10 + i}/01/2027,{words} REF{i},,{a}.00\n" for i, (a, words) in enumerate(credits))
    assert e.c.post("/v1/credits/import", json={"format": "csv", "text": text}, headers=e.h).status_code < 300

    def check():
        owed = {i["id"]: i["outstanding_paise"] - int(i.get("unposted_paise") or 0) for i in e.store.list_invoices(True)}
        for c in e.store.list_credits():
            for m in e.store.matches_for_credit(c["id"]):
                if m["status"] != "suggested":
                    continue
                ids = [a["invoice_id"] for a in m["allocations"]]
                assert len(ids) == len(set(ids))
                assert sum(a["paise"] for a in m["allocations"]) <= c["amount_paise"] - c["matched_paise"]
                assert all(0 < a["paise"] <= owed[a["invoice_id"]] for a in m["allocations"]), (m, owed)

    check()
    # confirming one suggestion must leave no other suggestion offering money that is now spoken for
    offered = [m for c in e.store.list_credits() for m in e.store.matches_for_credit(c["id"]) if m["status"] == "suggested"]
    if offered:
        R.confirm(e.store, offered[0]["id"], "owner")
        for m in offered[1:]:
            current = e.store.get_match(m["id"])
            if current and current["status"] == "suggested":
                try:
                    R.confirm(e.store, m["id"], "owner")
                except R.ReconError:
                    pass
        for i in e.store.list_invoices(True):
            assert 0 <= int(i.get("unposted_paise") or 0) <= i["outstanding_paise"]
        for c in e.store.list_credits():
            assert 0 <= c["matched_paise"] <= c["amount_paise"]


def test_the_shapes_used_above_do_produce_suggestions(tmp_path):
    e = Env(tmp_path, records=[rec(1, amount=40000, date_="2026-10-01")])
    e.c.post("/v1/credits/import", json={"format": "csv", "text": "Date,Narration,Debit,Credit\n10/01/2027,NEFT ZENITH TOOLING INV/1 REF0,,40000.00\n"}, headers=e.h)
    assert [m["status"] for c in e.store.list_credits() for m in e.store.matches_for_credit(c["id"])] == ["suggested"]
