"""The same buyer typed in different Unicode forms stays one buyer (T-082)."""
import pytest

from dueclock.core.names import buyer_key, legacy_key
from tests.core.test_reminders import Env, rec

SAME = [("Café Traders", "Cafe\u0301 Traders"), ("Zenith Tooling", "Ｚｅｎｉｔｈ Tooling"), ("Zenith Tooling", "Zen\u200bith\u00a0 Tooling\ufeff"),
        ("क़लम उद्योग", "क\u093cलम उद्योग"), ("Straße Works", "STRASSE WORKS")]


@pytest.mark.parametrize("a,b", SAME)
def test_variants_make_one_buyer(tmp_path, a, b):
    e = Env(tmp_path, records=[rec(1, buyer=a)])
    e.sync([rec(2, buyer=b)])
    assert len({i["buyer_id"] for i in e.invoices().values()}) == 1


def test_different_names_stay_apart():
    assert buyer_key("Zenith Tooling") != buyer_key("Zenith Tools") and buyer_key("ಜೆನಿತ್") != buyer_key("ಜನಿತ್")


def test_a_buyer_stored_with_the_old_key_is_still_found(tmp_path):
    e = Env(tmp_path, records=[rec(1, buyer="Straße Works")])
    bid = e.invoices()["INV/1"]["buyer_id"]
    e.store.db.execute("UPDATE buyers SET name_key = ? WHERE id = ? AND tenant_id = ?", (legacy_key("Straße Works"), bid, e.tid))
    e.sync([rec(2, buyer="Straße Works")])
    assert e.invoices()["INV/2"]["buyer_id"] == bid
