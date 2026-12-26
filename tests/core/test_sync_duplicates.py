"""D06: one upload listing a bill twice cannot invent a payment (the last line wins, as tests/core/test_money_properties.py requires)."""
from tests.core.test_reconcile_api import RECS, env  # noqa: F401  (fixture)


def test_the_difference_between_two_lines_is_not_recorded_as_a_payment(env):
    twice = [{**RECS[0], "guid": "dup", "invoice_number": "INV/9"}, {**RECS[0], "guid": "dup", "invoice_number": "INV/9", "pending_amount": 60000}]
    r = env.c.post("/v1/connector/sync", json={"connector_version": "0.1", "records": twice}, headers=env.h).json()
    assert (r["inserted"], r["updated"]) == (1, 1), r
    assert env.inv("INV/9")["outstanding"] == 60000.0 and not env.store.list_adjustments(env.inv("INV/9")["id"])


def test_a_real_drop_in_a_later_upload_is_still_recorded(env):
    env.sync([{**RECS[0], "pending_amount": 60000}])
    assert [a["source"] for a in env.store.list_adjustments(env.inv("INV/1")["id"])] == ["tally"]
