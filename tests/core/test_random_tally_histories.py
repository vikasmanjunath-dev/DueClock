"""Tally is edited by people: bills are re-priced, part paid, reopened, buyers renamed, the same bill sent twice. Whatever the order, the books stay consistent."""
from datetime import timedelta

from hypothesis import HealthCheck, given, settings, strategies as st

from tests.core.test_reminders import Env, rec

NAMES = ["Zenith Tooling", "Zenith Tooling Pvt Ltd", "ZENITH  TOOLING", "Apex Auto"]
line = st.fixed_dictionaries({"n": st.integers(1, 3), "name": st.sampled_from(NAMES), "amount": st.sampled_from([50_000, 100_000, 150_000]),
                              "share": st.sampled_from([0.0, 0.3, 0.7, 1.0])})
history = st.lists(st.tuples(st.integers(0, 20), st.lists(line, min_size=1, max_size=4)), min_size=1, max_size=7)


def records(batch):
    return [rec(x["n"], buyer=x["name"], amount=x["amount"], pending=round(x["amount"] * x["share"], 2), date_="2026-10-01") for x in batch]


def books(e):
    rows = e.store.list_invoices(True)
    money = sorted((r["invoice_number"], r["amount_paise"], r["outstanding_paise"], r["status"]) for r in rows)
    entries = sorted((a["invoice_id"], a["kind"], a["paise"], a["source"]) for a in e.store.export_rows(False)["adjustments"])
    return rows, money, entries


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture])
@given(history=history)
def test_any_sequence_of_tally_changes_keeps_the_books_consistent(tmp_path_factory, history):
    e = Env(tmp_path_factory.mktemp("h"), records=[rec(1, date_="2026-10-01")])
    for days, batch in history:
        e.now += timedelta(days=days)
        r = e.sync(records(batch))
        assert r.status_code == 200 and not r.json()["errors"]
        last = {x["n"]: x for x in batch}                                     # the last line for a bill wins
        rows, money, entries = books(e)
        assert len({r["tally_guid"] for r in rows}) == len(rows)              # a rename or re-send never makes a second bill
        for n, x in last.items():
            row = next(r for r in rows if r["tally_guid"] == f"g{n}")
            assert row["amount_paise"] == x["amount"] * 100
            assert row["outstanding_paise"] == round(x["amount"] * x["share"] * 100)
        for row in rows:
            assert 0 <= row["outstanding_paise"] <= row["amount_paise"]
            reduced = sum(p for iid, _, p, src in entries if iid == row["id"] and src == "tally")
            assert 0 <= reduced <= row["amount_paise"], (row["invoice_number"], reduced, row["amount_paise"], entries)
        assert e.c.get("/v1/invoices", headers=e.h).status_code == 200 and e.c.get("/v1/report", headers=e.h).status_code == 200
        e.sync(records(list(last.values())))                                  # the connector retries: nothing moves
        assert books(e)[1:] == (money, entries)
