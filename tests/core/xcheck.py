"""Independent re-implementation of the statutory rules, written from the rule text (not from clock.py) with different mechanics:
exact fractions, a day-by-day simulation of interest, plain ordinal date arithmetic, bisect for the rate lookup.
Used only by tests to catch bugs the production code and its own tests might share."""
from bisect import bisect_right
from datetime import date
from fractions import Fraction


def x_rate(rows, d):
    """rows: sorted [(effective_from, pct)]. Rate in force on d; before the first row the first row applies."""
    i = bisect_right([r[0] for r in rows], d) - 1
    return Fraction(str(rows[max(i, 0)][1]))


def x_coverage(category, activity):
    cat, act = (category or "UNKNOWN").upper(), (activity or "UNKNOWN").upper()
    if act == "TRADING":
        return "NOT_COVERED_TRADER"
    if cat in ("MEDIUM", "LARGE"):
        return "NOT_COVERED_SIZE"
    return "COVERED" if cat in ("MICRO", "SMALL") and act in ("MANUFACTURING", "SERVICES") else "UNKNOWN"


def x_days(covered, agreement, agreed):
    if not covered:
        return agreed if agreed > 0 else 30
    if not agreement:
        return 15
    if agreed <= 0:
        return 15
    return min(agreed, 45)


def x_interest(principal, overdue, due, rows, through_period):
    """Day-by-day: simple interest accrues each day on the balance at the start of the 30-day rest; at the end of each full rest it is added to the balance."""
    balance, accrued = Fraction(principal), Fraction(0)
    for day in range(1, overdue + 1):
        rest = (day - 1) // 30
        at = date.fromordinal(due.toordinal() + 30 * rest) if through_period else due
        monthly = x_rate(rows, at) * 3 / 100 / 12
        accrued += balance * monthly / 30
        if day % 30 == 0:
            balance += accrued
            accrued = Fraction(0)
    return balance + accrued - Fraction(principal)


def x_evaluate(category, activity, invoice_date, delivery_date, outstanding, agreement, agreed, as_of, rows, through_period=False):
    base = delivery_date or invoice_date
    covered = x_coverage(category, activity) == "COVERED"
    days = x_days(covered, agreement, agreed)
    due = date.fromordinal(base.toordinal() + days)
    out = Fraction(str(max(0.0, round(outstanding, 2))))
    overdue = max(0, as_of.toordinal() - due.toordinal()) if out > 0 else 0
    interest = x_interest(out, overdue, due, rows, through_period) if covered and overdue > 0 else Fraction(0)
    return {"coverage": x_coverage(category, activity), "due_date": due.isoformat(), "overdue_days": overdue,
            "rate_pct": float(x_rate(rows, due) * 3), "interest": float(interest), "exposure": covered and overdue > 0}


def x_adjusted(original, due, as_of, rows, events, through, allocation, cn_mode):
    """Independent day-by-day model with adjustments. events: [(date, kind, amount)]. Returns (principal, interest_unpaid, interest_paid)."""
    by_day = {}
    principal = Fraction(str(original))
    for d, kind, amt in sorted(events):
        a = Fraction(str(amt))
        if kind == "credit_note" and cn_mode == "retroactive":
            principal = max(Fraction(0), principal - a)
        elif d <= due:
            principal = max(Fraction(0), principal - a)
        else:
            by_day.setdefault(d, []).append((kind, a))
    capitalised, accruing, paid = Fraction(0), Fraction(0), Fraction(0)
    n = min((as_of - due).days, 3650)
    for i in range(1, n + 1):
        rest_no = (i - 1) // 30
        at = date.fromordinal(due.toordinal() + 30 * rest_no) if through else due
        accruing += (principal + capitalised) * (x_rate(rows, at) * 3 / 1200) / 30
        if i % 30 == 0:
            capitalised, accruing = capitalised + accruing, Fraction(0)
        for kind, a in by_day.get(date.fromordinal(due.toordinal() + i), []):
            if kind == "credit_note":
                principal = max(Fraction(0), principal - a)
            elif allocation == "interest_first":
                t = min(accruing, a); accruing -= t; paid += t; a -= t
                t = min(capitalised, a); capitalised -= t; paid += t; a -= t
                principal -= min(principal, a)
            else:
                t = min(principal, a); principal -= t; a -= t
                t = min(accruing, a); accruing -= t; paid += t; a -= t
                t = min(capitalised, a); capitalised -= t; paid += t
    return float(principal), float(capitalised + accruing), float(paid)
