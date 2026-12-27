"""Payments an earlier build inferred wrongly are found, removed where that is safe, and otherwise left to the owner."""
from dueclock.core import tally_repair as TR
from tests.core.test_tally_balance_changes import bill, fresh


def phantom(e, paise, when="2027-01-05"):
    iid = e.store.list_invoices(True)[0]["id"]
    e.store.add_adjustment(iid, "payment", when, paise, "tally", f"old:{when}", True, "balance dropped in Tally")
    return iid


def test_a_receipt_tally_took_back_is_removed_once_and_only_on_apply(tmp_path):
    e = fresh(tmp_path)
    phantom(e, 40_000_00)
    assert [(r["excess_paise"], r["action"]) for r in TR.review(e.store)] == [(40_000_00, "remove")]
    assert len(e.store.export_rows(False)["adjustments"]) == 1
    TR.apply(e.store, "operator")
    assert e.store.export_rows(False)["adjustments"] == [] and TR.review(e.store) == [] and TR.apply(e.store, "operator") == []
    assert e.store.audit_verify()["ok"]


def test_the_newest_is_the_one_taken_back(tmp_path):
    e = fresh(tmp_path)
    e.sync([bill(100_000, 60_000)])
    phantom(e, 25_000_00, "2027-01-09")
    TR.apply(e.store, "operator")
    assert [a["paise"] for a in e.store.export_rows(False)["adjustments"]] == [40_000_00]


def test_a_repriced_bill_is_left_for_the_owner_and_shown_in_data_checks(tmp_path):
    e = fresh(tmp_path)
    e.sync([bill(50_000, 50_000)])
    phantom(e, 50_000_00)
    TR.apply(e.store, "operator")
    TR.apply(e.store, "operator")
    assert len(e.store.export_rows(False)["adjustments"]) == 1
    assert [a["kind"] for a in e.store.list_anomalies()].count(TR.CHECK) == 1


def test_healthy_books_are_reported_clean(tmp_path):
    e = fresh(tmp_path)
    e.sync([bill(100_000, 30_000)])
    assert TR.review(e.store) == []


def test_the_command_lists_then_applies(tmp_path, capsys, monkeypatch):
    import sys
    from dueclock.core import cli
    e = fresh(tmp_path)
    phantom(e, 10_000_00)
    for extra, words in (([], "can be removed safely"), (["--apply"], "1 removed")):
        monkeypatch.setattr(sys, "argv", ["x", "repair-tally-payments", e.tid, "--data-dir", str(tmp_path), *extra])
        cli.main()
        assert words in capsys.readouterr().out
    assert TR.review(e.store) == []
