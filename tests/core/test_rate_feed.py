from datetime import date, timedelta

import pytest

from dueclock.core import rate_feed as rf
from dueclock.core.clock import InvoiceFacts, SupplierFacts, evaluate
from dueclock.core.rates import RateEntry, RateTable

# Synthetic page text in the shape the RBI home page showed on 2026-11-19 ("Bank Rate: 5.75%" under Current Rates > Policy Rates).
PAGE = "<div><h3>Current Rates</h3><ul><li>Policy Repo Rate: <b>5.50%</b></li><li>Standing Deposit Facility Rate: 5.25%</li>" \
       "<li>Marginal Standing Facility Rate: 5.75%</li><li>Bank Rate:&nbsp;5.75%</li><li>Fixed Reverse Repo Rate: 3.35%</li></ul></div>"


def test_parse_reads_bank_rate_not_other_rates():
    o = rf.parse_rbi_home(PAGE.replace("&nbsp;", " "))
    assert (o.bank_rate, o.repo_rate, o.sane) == (5.75, 5.5, True)


def test_parse_flags_a_misread_and_a_missing_rate():
    assert not rf.parse_rbi_home("Policy Repo Rate: 5.50% Bank Rate: 7.00%").sane
    o = rf.parse_rbi_home("<html>maintenance</html>")
    assert o.bank_rate is None and "layout" in o.note


def table():
    return RateTable([RateEntry(date(2025, 12, 5), 5.5, False), RateEntry(date(2026, 10, 7), 5.75, False)], date(2026, 11, 19))


def test_compare_statuses():
    assert rf.compare(table(), rf.Observation(5.75, 5.5, True)).status == "MATCHES"
    d = rf.compare(table(), rf.Observation(6.0, 5.75, True))
    assert d.status == "DIFFERS" and "--rate 6.0" in d.message
    assert rf.compare(table(), rf.Observation(None, None, False, "x")).status == "UNRELIABLE"


def test_check_never_changes_the_table():
    t = table()
    rf.compare(t, rf.Observation(9.0, 8.75, True))
    assert t.entries[-1].bank_rate_pct == 5.75 and not t.fully_confirmed


def test_confirm_needs_provenance_and_a_real_date():
    t = table()
    with pytest.raises(ValueError):
        rf.confirm(t, date(2026, 10, 7), 5.75, "", "", "A. Reviewer")
    with pytest.raises(ValueError):
        rf.confirm(t, date(2026, 10, 7), 5.75, "RBI notice", "", "")
    with pytest.raises(ValueError):
        rf.confirm(t, date.today() + timedelta(days=3), 5.75, "RBI notice", "", "A")
    new = rf.confirm(t, date(2026, 10, 7), 5.75, "RBI press release", "https://rbi.org.in/x", "A. Reviewer", today=date(2026, 11, 20))
    row = new.entries[-1]
    assert row.confirmed and "A. Reviewer" in row.source and row.source_url.endswith("/x") and new.verified_through == date(2026, 11, 20)
    assert len(new.entries) == 2


def test_json_round_trip_and_rates_file_env(tmp_path, monkeypatch):
    t = rf.confirm(table(), date(2026, 10, 7), 5.75, "RBI", "", "A", today=date(2026, 11, 20))
    path = tmp_path / "rates.json"
    path.write_text(t.to_json(), encoding="utf-8")
    monkeypatch.setenv("DUECLOCK_RATES_FILE", str(path))
    d = RateTable.default()
    assert d.verified_through == date(2026, 11, 20) and d.entries[-1].confirmed and len(d.entries) == 2


def test_cli_confirm_and_check(tmp_path, capsys):
    path = tmp_path / "r.json"
    assert rf.main(["export", str(path)]) == 0
    assert rf.main(["confirm", str(path), "--date", "2026-12-04", "--rate", "6.25", "--source", "RBI notice", "--by", "A"]) == 0
    html = tmp_path / "p.html"
    html.write_text(PAGE.replace("&nbsp;", " ").replace("5.75%", "6.25%").replace("5.50%", "6.00%"), encoding="utf-8")
    assert rf.main(["check", "--html", str(html), "--rates-file", str(path)]) == 0
    html.write_text(PAGE.replace("Bank Rate:&nbsp;5.75%", "Bank Rate: 6.50%").replace("5.50%", "6.25%"), encoding="utf-8")
    assert rf.main(["check", "--html", str(html), "--rates-file", str(path)]) == 2


def test_rate_before_table_is_flagged_not_silently_guessed():
    t = RateTable([RateEntry(date(2020, 1, 1), 5.0, True)], date(2026, 11, 19))
    old = evaluate(InvoiceFacts(date(2019, 3, 1), 1000.0, date(2019, 3, 1)), SupplierFacts("MICRO", "MANUFACTURING", date(2018, 1, 1)), date(2019, 6, 1), t)
    assert "RATE_BEFORE_TABLE" in old.review_flags
    new = evaluate(InvoiceFacts(date(2021, 3, 1), 1000.0, date(2021, 3, 1)), SupplierFacts("MICRO", "MANUFACTURING", date(2018, 1, 1)), date(2021, 6, 1), t)
    assert "RATE_BEFORE_TABLE" not in new.review_flags
