"""Part payments, credit notes, TDS and advances inside the interest calculation (F-017).

Interest follows the money: the principal that bears interest changes on the day each adjustment happens. The simulation runs day by day
from the due date with exact fractions; monthly rests capitalise accrued interest every ``rest_days`` days, so with no adjustments it equals
the closed-form calculation in clock.py.

Treatment choices that are reviewer questions (rulings Q10, Q11) are parameters here, never silently fixed:
- ``allocation``: a payment after the due date is applied "principal_first" (as Tally's books do) or "interest_first".
- ``credit_note_timing``: "from_date" (principal drops on the note's date) or "retroactive" (as if the invoice had been for less).
TDS withheld by the buyer is treated as a payment on the day it is recorded. An advance dated before the invoice reduces it from day one.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction
from typing import Any, Callable, Dict, List, Mapping, Sequence

KINDS = ("payment", "credit_note", "tds", "advance")
MAX_DAYS = 3650


@dataclass(frozen=True)
class Adjustment:
    kind: str
    on: date
    amount: float
    approximate: bool = False        # the date is a best guess (e.g. the day Tally's balance was seen to drop)
    note: str = ""


SAME_PAYMENT_DAYS = 7


def without_repeats(rows: Sequence[Mapping[str, Any]], reduction_paise: int) -> List[Dict[str, Any]]:
    """One payment can be recorded three ways: typed by the owner, matched from the bank, and seen as a lower balance in Tally. When the records together take off more
    than the invoice has actually come down (``reduction_paise``), drop the repeats, for the calculation only (nothing stored changes):
    a hand entry that a bank credit of the same amount within a week also shows; then the undated "Tally balance dropped" entry, as far as dated entries from no later than it cover it.
    Money recorded by hand that Tally has not caught up with is kept."""
    out = [dict(r) for r in rows]
    excess = sum(int(r["paise"]) for r in out) - max(0, reduction_paise)
    banked = [r for r in out if r.get("source") == "bank"]
    for r in list(out):
        if excess <= 0:
            break
        if r.get("source") != "manual" or r["kind"] != "payment" or int(r["paise"]) > excess:
            continue
        twin = next((b for b in banked if int(b["paise"]) == int(r["paise"]) and abs((date.fromisoformat(b["event_date"]) - date.fromisoformat(r["event_date"])).days) <= SAME_PAYMENT_DAYS), None)
        if twin is not None:
            banked.remove(twin)
            out.remove(r)
            excess -= int(r["paise"])
    used = 0
    for t in sorted((r for r in out if r.get("source") == "tally"), key=lambda r: r["event_date"]):
        latest = (date.fromisoformat(t["event_date"]) + timedelta(days=SAME_PAYMENT_DAYS)).isoformat()      # typed a few days after Tally showed it: same money
        covered = sum(int(r["paise"]) for r in out if r.get("source") in ("manual", "bank")
                      and (r["event_date"] <= t["event_date"] or int(r["paise"]) == int(t["paise"]) and r["event_date"] <= latest)) - used
        cut = max(0, min(excess, int(t["paise"]), covered))
        t["paise"] = int(t["paise"]) - cut
        excess -= cut
        used += cut
    return [r for r in out if int(r["paise"]) > 0]


def simulate(original: float, due: date, as_of: date, monthly_rate: Callable[[int], Fraction], adjustments: Sequence[Adjustment], *, rest_days: int = 30,
             allocation: str = "principal_first", credit_note_timing: str = "from_date") -> Dict[str, float]:
    """``monthly_rate(k)``: the monthly rate (fraction, e.g. 0.015) for the k-th rest period from the due date.
    Returns principal_outstanding, interest_outstanding, interest_paid (rupees, unrounded floats from exact fractions)."""
    P = Fraction(str(round(original, 2)))
    C = R = paid_interest = Fraction(0)
    events = sorted(adjustments, key=lambda a: (a.on, a.kind))
    pending = []
    for a in events:
        x = Fraction(str(round(a.amount, 2)))
        if a.kind == "credit_note" and credit_note_timing == "retroactive":
            P = max(Fraction(0), P - x)
        elif a.on <= due:
            P = max(Fraction(0), P - x)                        # before interest starts: simply a smaller bill
        else:
            pending.append((a, x))
    days = min((as_of - due).days, MAX_DAYS)
    ei = 0
    for day in range(1, days + 1):
        k = (day - 1) // rest_days
        R += (P + C) * monthly_rate(k) / rest_days
        if day % rest_days == 0:
            C, R = C + R, Fraction(0)
        today = due + timedelta(days=day)
        while ei < len(pending) and pending[ei][0].on <= today:
            a, x = pending[ei]
            ei += 1
            if a.kind == "credit_note":
                P = max(Fraction(0), P - x)
                continue
            for bucket in (("R", "C", "P") if allocation == "interest_first" else ("P", "R", "C")):
                if x <= 0:
                    break
                if bucket == "P":
                    take = min(P, x); P -= take
                elif bucket == "R":
                    take = min(R, x); R -= take; paid_interest += take
                else:
                    take = min(C, x); C -= take; paid_interest += take
                x -= take
    return {"principal_outstanding": float(P), "interest_outstanding": float(R + C), "interest_paid": float(paid_interest)}


REPEAT_SECONDS = 120


class AlreadyRecorded(ValueError):
    """The same entry, typed by hand, a moment ago: a double click or a retried request, not a second credit note."""


def entered_just_now(existing: Sequence[Mapping[str, Any]], kind: str, event_date: str, paise: int, note: str, now: str) -> bool:
    from datetime import datetime
    return any(a["source"] == "manual" and a["kind"] == kind and a["event_date"] == event_date and a["paise"] == paise and (a["note"] or "") == note[:200]
               and abs((datetime.fromisoformat(now) - datetime.fromisoformat(a["created_at"])).total_seconds()) < REPEAT_SECONDS for a in existing)
