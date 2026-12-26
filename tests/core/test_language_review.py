import json

import pytest

from dueclock.core import i18n, language_review as lr
from dueclock.core.reminders import ReminderEngine


@pytest.fixture()
def ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("DUECLOCK_LANG_REVIEWS_FILE", str(tmp_path / "reviews.json"))
    monkeypatch.delenv("DUECLOCK_ENV", raising=False)
    monkeypatch.delenv("DUECLOCK_ALLOW_UNREVIEWED_LANGS", raising=False)
    return tmp_path / "reviews.json"


def test_nothing_is_approved_without_a_signoff(ledger):
    assert lr.reviewed_languages() == ("en",)
    assert lr.status("hi")["native"] == "missing"


def test_signoff_approves_until_the_text_changes(ledger, monkeypatch):
    lr.sign("hi", "A. Native", "native", "2026-12-01")
    assert lr.reviewed_languages() == ("en", "hi") and lr.status("hi")["reviewer"] == "A. Native"
    assert lr.status("kn")["approved"] is False                       # per language
    monkeypatch.setitem(i18n._REASONS, "extra_reason", ("x", "y", "z"))
    assert lr.reviewed_languages() == ("en",) and lr.status("hi")["native"].startswith("STALE")


def test_tax_role_alone_does_not_approve(ledger):
    lr.sign("kn", "CA", "tax", "2026-12-01")
    assert "kn" not in lr.reviewed_languages() and lr.status("kn")["tax"] == "current"


def test_sign_refuses_bad_input(ledger):
    for args in (("en", "A", "native", "2026-12-01"), ("hi", "", "native", "2026-12-01"), ("hi", "A", "boss", "2026-12-01"), ("hi", "A", "native", "tomorrow")):
        with pytest.raises(ValueError):
            lr.sign(*args)


def test_gate_only_active_in_production(ledger, monkeypatch):
    assert lr.offered_languages() == i18n.LANGS
    monkeypatch.setenv("DUECLOCK_ENV", "production")
    assert lr.offered_languages() == ("en",)
    monkeypatch.setenv("DUECLOCK_ALLOW_UNREVIEWED_LANGS", "1")
    assert lr.offered_languages() == i18n.LANGS


def test_reminder_language_needs_both_approval_and_review(ledger, monkeypatch):
    from dueclock.core.templates import pick_language
    monkeypatch.setenv("DUECLOCK_ENV", "production")
    allowed = lambda approved: tuple(l for l in approved if l in lr.offered_languages())
    assert pick_language("hi", allowed(("en", "hi"))) == "en"
    lr.sign("hi", "A. Native", "native", "2026-12-01")
    assert pick_language("hi", allowed(("en", "hi"))) == "hi"
    assert pick_language("hi", allowed(("en",))) == "en"             # owner approval is still required


def test_sheet_lists_every_string_with_tax_flags(ledger, tmp_path):
    from openpyxl import load_workbook
    path = lr.build_sheet("hi", str(tmp_path / "hi.xlsx"))
    ws = load_workbook(path)["Strings"]
    assert ws.max_row - 1 == len(lr.strings("hi")) and ws.cell(row=1, column=3).value == i18n.LANG_NAMES["hi"]
    assert any(ws.cell(row=r, column=4).value == "yes" for r in range(2, ws.max_row + 1))


def test_cli_sign_and_status(ledger, capsys):
    assert lr.main(["sign", "hi", "--reviewer", "A", "--role", "native", "--date", "2026-12-01"]) == 0
    assert lr.main(["sign", "hi", "--reviewer", "A", "--role", "native", "--date", "bad"]) == 1
    lr.main(["status"])
    out = capsys.readouterr().out
    assert '"approved": true' in out and json.loads(ledger.read_text(encoding="utf-8"))[0]["lang"] == "hi"
