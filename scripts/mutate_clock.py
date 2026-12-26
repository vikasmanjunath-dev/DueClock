"""Mutation test for the statutory clock (F-064). Applies one small bug at a time to a COPY of dueclock/core/clock.py and runs the clock tests;
a mutant that the tests do not catch ("survived") means a rule is not really pinned down. Never touches the real source.

    python scripts/mutate_clock.py [--min-score 90]
"""
import argparse
import concurrent.futures as cf
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = ["tests/core/test_clock.py", "tests/core/test_xcheck_property.py", "tests/core/test_decision_table.py", "tests/core/test_review_pack.py",
         "tests/core/test_rulings.py", "tests/core/test_coverage_doctor.py", "tests/core/test_certificate.py", "tests/core/test_clock_boundaries.py", "tests/core/test_rules_impact.py", "tests/core/test_adjustments.py"]
MUTANTS = [
    ("no-agreement days 15->16", "no_agreement_days: int = 15", "no_agreement_days: int = 16", "rules.py"),
    ("max agreement 45->46", "max_agreement_days: int = 45", "max_agreement_days: int = 46", "rules.py"),
    ("multiplier 3->2", "interest_multiplier: int = 3", "interest_multiplier: int = 2", "rules.py"),
    ("not-covered default 30->31", "not_covered_default_days: int = 30", "not_covered_default_days: int = 31", "rules.py"),
    ("rest period 30->31", "rest_days: int = 30", "rest_days: int = 31", "rules.py"),
    ("monthly rate /12 -> /13", "mr = annual_rate_pct / 100.0 / 12.0", "mr = annual_rate_pct / 100.0 / 13.0"),
    ("pro-rata divisor", "amount *= 1.0 + mr * rem / float(rest_days)", "amount *= 1.0 + mr * rem / float(rest_days + 1)"),
    ("overdue off by one", "overdue = max(0, (as_of - due).days) if outstanding > 0 else 0", "overdue = max(0, (as_of - due).days + 1) if outstanding > 0 else 0"),
    ("overdue on due date", "is_overdue = overdue > 0", "is_overdue = overdue >= 0"),
    ("base date prefers invoice", "base = invoice.delivery_date or invoice.invoice_date", "base = invoice.invoice_date or invoice.delivery_date"),
    ("medium only", 'if cat in ("MEDIUM", "LARGE"):', 'if cat in ("MEDIUM",):'),
    ("services as trader", 'if act == "TRADING":', 'if act == "SERVICES":'),
    ("cap flag at 45", "elif invoice.agreed_credit_days > rs.max_agreement_days:", "elif invoice.agreed_credit_days >= rs.max_agreement_days:"),
    ("zero days valid", "if invoice.agreed_credit_days <= 0:\n                days = rs.no_agreement_days", "if invoice.agreed_credit_days < 0:\n                days = rs.no_agreement_days"),
    ("due date +1", "due = base + timedelta(days=days)", "due = base + timedelta(days=days + 1)"),
    ("rate on base not due", "rate_pct = rates.rate_on(due) * rs.interest_multiplier", "rate_pct = rates.rate_on(base) * rs.interest_multiplier"),
    ("exposure without overdue", "exposure = covered and is_overdue", "exposure = covered"),
    ("interest without overdue", "if covered and is_overdue:\n        if invoice.adjustments:", "if covered:\n        if invoice.adjustments:"),
    ("fy boundary", "y = d.year if d.month >= 4 else d.year - 1", "y = d.year if d.month > 4 else d.year - 1"),
    ("fy end boundary", "return date(d.year + 1, 3, 31) if d.month >= 4 else date(d.year, 3, 31)", "return date(d.year + 1, 3, 31) if d.month > 4 else date(d.year, 3, 31)"),
    ("rounding", "return round(amount - principal, 2)", "return round(amount - principal, 1)"),
    ("through-period month step", "rates.rate_on(due + timedelta(days=rs.rest_days * k))", "rates.rate_on(due + timedelta(days=rs.rest_days * (k + 1)))"),
    ("adj: capitalise on wrong day", "if day % rest_days == 0:", "if day % rest_days == 1:", "adjustments.py"),
    ("adj: interest ignores capitalised", "R += (P + C) * monthly_rate(k) / rest_days", "R += P * monthly_rate(k) / rest_days", "adjustments.py"),
    ("adj: due-date payment counts as late", "elif a.on <= due:", "elif a.on < due:", "adjustments.py"),
    ("adj: allocation order swapped", '("R", "C", "P") if allocation == "interest_first" else ("P", "R", "C")', '("P", "R", "C") if allocation == "interest_first" else ("R", "C", "P")', "adjustments.py"),
    ("adj: retroactive credit note ignored", 'if a.kind == "credit_note" and credit_note_timing == "retroactive":', 'if a.kind == "credit_note" and credit_note_timing == "never":', "adjustments.py"),
    ("adj: overpayment goes negative", "take = min(P, x); P -= take", "take = x; P -= take", "adjustments.py"),
    ("stale check inverted", "if rates.is_stale(as_of):", "if not rates.is_stale(as_of):"),
    ("registration after supply >=", "supplier.udyam_registration_date > base, \"registered_after_supply\"", "supplier.udyam_registration_date >= base, \"registered_after_supply\""),
]


def run(i):
    name, old, new, *rest = MUTANTS[i]
    target = rest[0] if rest else "clock.py"
    tmp = tempfile.mkdtemp(prefix="mut")
    try:
        shutil.copytree(os.path.join(ROOT, "dueclock"), os.path.join(tmp, "dueclock"), ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(os.path.join(ROOT, "tests"), os.path.join(tmp, "tests"), ignore=shutil.ignore_patterns("__pycache__"))
        p = os.path.join(tmp, "dueclock", "core", target)
        src = open(p, encoding="utf-8").read()
        if old not in src:
            return name, "NOT-APPLIED"
        open(p, "w", encoding="utf-8").write(src.replace(old, new, 1))
        r = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *TESTS], cwd=tmp, capture_output=True, text=True, timeout=300)
        return name, "survived" if r.returncode == 0 else "killed"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--min-score", type=float, default=90)
    a = ap.parse_args()
    with cf.ThreadPoolExecutor(4) as ex:
        res = list(ex.map(run, range(len(MUTANTS))))
    applied = [r for r in res if r[1] != "NOT-APPLIED"]
    killed = sum(1 for r in applied if r[1] == "killed")
    for n, s in res:
        print(f"{s:11} {n}")
    score = 100.0 * killed / max(1, len(applied))
    print(f"mutation score: {score:.0f}% ({killed}/{len(applied)} killed; {len(res) - len(applied)} not applied)")
    return 0 if score >= a.min_score and len(applied) == len(res) else 1


if __name__ == "__main__":
    sys.exit(main())
