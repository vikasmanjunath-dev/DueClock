from datetime import date

import pytest
from openpyxl import load_workbook

from dueclock.core import review_pack as rp
from dueclock.core import rulings as rl
from dueclock.core.clock import InvoiceFacts, RatePolicy, SupplierFacts, evaluate
from dueclock.core.rates import RateEntry, RateTable

T = RateTable([RateEntry(date(2020, 1, 1), 6.0, True), RateEntry(date(2027, 2, 1), 5.0, True)], date(2027, 3, 1))
COV = SupplierFacts("MICRO", "MANUFACTURING", date(2024, 1, 1))
R = dict(reviewer="A. Reviewer", reviewed_on="2026-12-01")


def inv(**k):
    return InvoiceFacts(**{"invoice_date": date(2027, 1, 1), "outstanding": 100000.0, "delivery_date": date(2027, 1, 1), **k})


def test_undecided_rulings_change_nothing():
    a = evaluate(inv(acceptance_date=date(2027, 1, 5)), COV, date(2027, 3, 1), T, rulings=rl.Rulings())
    b = evaluate(inv(acceptance_date=date(2027, 1, 5)), COV, date(2027, 3, 1), T)
    assert a.to_dict() == b.to_dict() and "ACCEPTANCE_DATE_IGNORED" in a.review_flags and a.ruling_ref == ""


def test_acceptance_rulings():
    f = inv(acceptance_date=date(2027, 1, 5))
    use = evaluate(f, COV, date(2027, 3, 1), T, rulings=rl.Rulings(acceptance_date="use_acceptance", **R))
    ign = evaluate(f, COV, date(2027, 3, 1), T, rulings=rl.Rulings(acceptance_date="ignore_acceptance", **R))
    assert use.base_date == date(2027, 1, 5) and use.due_date == date(2027, 1, 20) and "ACCEPTANCE_DATE_IGNORED" not in use.review_flags
    assert ign.base_date == date(2027, 1, 1) and "ACCEPTANCE_DATE_IGNORED" not in ign.review_flags and any("ruling Q1" in t for t in ign.trace)
    assert use.ruling_ref and use.ruling_ref != ign.ruling_ref


def test_explicit_argument_beats_ruling():
    f = inv(acceptance_date=date(2027, 1, 5))
    r = evaluate(f, COV, date(2027, 3, 1), T, use_acceptance_date=False, rulings=rl.Rulings(acceptance_date="use_acceptance", **R))
    assert r.base_date == date(2027, 1, 1)


def test_rate_policy_ruling_drives_interest():
    f = inv()
    base = evaluate(f, COV, date(2027, 3, 31), T, rulings=rl.Rulings())
    through = evaluate(f, COV, date(2027, 3, 31), T, rulings=rl.Rulings(rate_policy="through_period", **R))
    explicit = evaluate(f, COV, date(2027, 3, 31), T, rate_policy=RatePolicy.THROUGH_PERIOD)
    assert through.interest < base.interest and through.interest == explicit.interest


def test_registration_rulings():
    late = SupplierFacts("MICRO", "MANUFACTURING", date(2027, 6, 1))
    flagged = evaluate(inv(), late, date(2027, 3, 1), T, rulings=rl.Rulings())
    assert "REGISTERED_AFTER_SUPPLY" in flagged.review_flags and flagged.covered and flagged.interest > 0
    cov = evaluate(inv(), late, date(2027, 3, 1), T, rulings=rl.Rulings(registered_after_supply="covered", **R))
    assert "REGISTERED_AFTER_SUPPLY" not in cov.review_flags and cov.covered and cov.interest == flagged.interest
    no = evaluate(inv(), late, date(2027, 3, 1), T, rulings=rl.Rulings(registered_after_supply="not_covered", **R))
    assert not no.covered and no.coverage == "NOT_COVERED_REGISTRATION" and no.interest == 0 and not no.disallowance_exposure and no.effective_days == 30
    missing = SupplierFacts("MICRO", "MANUFACTURING")
    assert "REGISTRATION_DATE_MISSING" in evaluate(inv(), missing, date(2027, 3, 1), T, rulings=rl.Rulings()).review_flags
    assert not evaluate(inv(), missing, date(2027, 3, 1), T, rulings=rl.Rulings(registration_missing="not_covered", **R)).covered


def test_invalid_and_unattributed_rulings_are_refused():
    with pytest.raises(ValueError):
        rl.Rulings(rate_policy="sometimes", **R).validate()
    with pytest.raises(ValueError):
        rl.Rulings(acceptance_date="use_acceptance").validate()          # no reviewer or date
    rl.Rulings().validate()


def test_env_file_is_used_and_reloaded(tmp_path, monkeypatch):
    p = tmp_path / "rulings.json"
    p.write_text(rl.Rulings(acceptance_date="use_acceptance", **R).to_json(), encoding="utf-8")
    monkeypatch.setenv("DUECLOCK_RULINGS_FILE", str(p))
    r = evaluate(inv(acceptance_date=date(2027, 1, 5)), COV, date(2027, 3, 1), T)
    assert r.base_date == date(2027, 1, 5) and r.ruling_ref
    p.write_text(rl.Rulings().to_json(), encoding="utf-8")
    import os
    os.utime(p, (os.path.getmtime(p) + 5, os.path.getmtime(p) + 5))
    assert evaluate(inv(acceptance_date=date(2027, 1, 5)), COV, date(2027, 3, 1), T).base_date == date(2027, 1, 1)


def test_pack_issue_fill_intake_round_trip(tmp_path):
    path = rp.build_workbook(str(tmp_path / "pack.xlsx"))
    wb = load_workbook(path)
    cs, qs = wb["Cases"], wb["Open questions"]
    cs["B1"], cs["B2"] = "A. Reviewer", "2026-12-01"
    for r in range(rp.HEADER_ROW + 1, cs.max_row + 1):
        cs.cell(row=r, column=21).value = "Agree"
    picks = {"Q1": "use_acceptance", "Q4": "through_period", "Q2": "covered"}
    for r in range(2, qs.max_row + 1):
        if qs.cell(row=r, column=1).value in picks:
            qs.cell(row=r, column=7).value = picks[qs.cell(row=r, column=1).value]
    signed = tmp_path / "signed.xlsx"
    wb.save(signed)
    dec = rp.read_decisions(str(signed))
    r = rp.rulings_from_decisions(dec, source="x")
    assert r.decided() == {"acceptance_date": "use_acceptance", "registered_after_supply": "covered", "rate_policy": "through_period"}
    assert "registration_missing" in r.undecided() and r.reviewer == "A. Reviewer"
    out = tmp_path / "rulings.json"
    assert rp.main(["rulings", str(signed), "--out", str(out)]) == 0
    assert rl.Rulings.from_json(out.read_text(encoding="utf-8")).ref == r.ref


def test_intake_refuses_a_bad_pick_and_an_unsigned_pack(tmp_path):
    path = rp.build_workbook(str(tmp_path / "pack.xlsx"))
    wb = load_workbook(path)
    qs = wb["Open questions"]
    qs.cell(row=2, column=7).value = "whatever"
    wb.save(tmp_path / "bad.xlsx")
    with pytest.raises(ValueError):
        rp.rulings_from_decisions(rp.read_decisions(str(tmp_path / "bad.xlsx")))
    wb2 = load_workbook(path)
    wb2["Open questions"].cell(row=2, column=7).value = "use_acceptance"          # a ruling but no reviewer name or date
    wb2.save(tmp_path / "unsigned.xlsx")
    with pytest.raises(ValueError):
        rp.rulings_from_decisions(rp.read_decisions(str(tmp_path / "unsigned.xlsx")))
