"""Effective-dated statutory parameters (F-015).

The numbers the clock uses (15 / 45 days, 3x bank rate, 30-day rests) live in a RuleSet with an effective-from date, so a future change in
law is a new row, not an edit, and any past date can be recalculated under the rules that applied then. The rule set is chosen by the
supply (base) date of the invoice: the date the clock starts. (Whether a change applies by supply date or by due date is a reviewer
question; the selector is one function, ``ruleset_for``, so changing it is one line.)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Sequence


@dataclass(frozen=True)
class RuleSet:
    id: str
    effective_from: date
    no_agreement_days: int = 15
    max_agreement_days: int = 45
    interest_multiplier: int = 3
    rest_days: int = 30
    not_covered_default_days: int = 30
    source: str = ""


MSMED_2006 = RuleSet("msmed-2006", date(2006, 10, 2), source="MSMED Act 2006, ss.15-16 (in force from 2 Oct 2006); interest at 3x the RBI bank rate with monthly rests")
RULESETS: Sequence[RuleSet] = (MSMED_2006,)


def ruleset_for(base: date, sets: Sequence[RuleSet] = RULESETS) -> RuleSet:
    """The newest rule set in force on ``base``; before the first one, the first one (the engine flags such dates elsewhere)."""
    ordered = sorted(sets, key=lambda r: r.effective_from)
    chosen = ordered[0]
    for r in ordered:
        if r.effective_from <= base:
            chosen = r
    return chosen
