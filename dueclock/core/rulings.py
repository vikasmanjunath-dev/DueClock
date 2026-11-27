"""Reviewer rulings that drive the statutory engine (F-001).

Each open question in the reviewer pack has a structured answer. ``undecided`` keeps today's behaviour and its review flag; a decided value
changes the engine and clears that flag. Every result carries ``ruling_ref`` (a short hash of the rulings used) so a number can be tied to the
rulings in force when it was computed.

The file is produced from a signed pack by ``python -m dueclock.core.review_pack rulings signed.xlsx --out rulings.json`` and activated with
DUECLOCK_RULINGS_FILE. Fields marked "recorded" are stored for the audit trail but the engine does not use them yet.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, fields
from typing import Dict, Optional, Tuple

UNDECIDED = "undecided"

# field -> (question id, allowed values besides "undecided", enforced by the engine?)
SCHEMA: Dict[str, Tuple[str, Tuple[str, ...], bool]] = {
    "acceptance_date": ("Q1", ("use_acceptance", "ignore_acceptance"), True),
    "registered_after_supply": ("Q2", ("covered", "not_covered"), True),
    "registration_missing": ("Q8", ("covered", "not_covered"), True),
    "year_end_exposure": ("Q3", ("as_implemented",), False),
    "rate_policy": ("Q4", ("at_due_date", "through_period"), True),
    "interest_method": ("Q5", ("as_implemented",), False),
    "written_agreement": ("Q6", ("must_predate_supply", "not_required"), False),
    "dispute_interest": ("Q9", ("pauses_interest", "no_pause"), False),
    "payment_allocation": ("Q10", ("principal_first", "interest_first"), True),
    "credit_note_timing": ("Q11", ("from_date", "retroactive"), True),
}
BY_QUESTION = {q: f for f, (q, _, _) in SCHEMA.items()}


@dataclass(frozen=True)
class Rulings:
    acceptance_date: str = UNDECIDED
    registered_after_supply: str = UNDECIDED
    registration_missing: str = UNDECIDED
    year_end_exposure: str = UNDECIDED
    rate_policy: str = UNDECIDED
    interest_method: str = UNDECIDED
    written_agreement: str = UNDECIDED
    dispute_interest: str = UNDECIDED
    payment_allocation: str = UNDECIDED
    credit_note_timing: str = UNDECIDED
    reviewer: str = ""
    reviewed_on: str = ""
    source: str = ""            # e.g. sha256 of the signed pack

    def validate(self) -> None:
        for f, (_, allowed, _) in SCHEMA.items():
            v = getattr(self, f)
            if v != UNDECIDED and v not in allowed:
                raise ValueError(f"ruling {f}='{v}' is not one of {', '.join(allowed)}")
        if self.decided() and not (self.reviewer and self.reviewed_on):
            raise ValueError("decided rulings need the reviewer's name and the review date")

    def decided(self) -> Dict[str, str]:
        return {f: getattr(self, f) for f in SCHEMA if getattr(self, f) != UNDECIDED}

    def undecided(self):
        return [f for f in SCHEMA if getattr(self, f) == UNDECIDED]

    @property
    def ref(self) -> str:
        d = self.decided()
        if not d:
            return ""
        return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:8]

    def to_json(self) -> str:
        return json.dumps({**asdict(self), "ref": self.ref}, indent=2)

    @classmethod
    def from_json(cls, text: str) -> "Rulings":
        raw = json.loads(text)
        names = {f.name for f in fields(cls)}
        r = cls(**{k: v for k, v in raw.items() if k in names})
        r.validate()
        return r


_cache: Dict[str, Tuple[float, Rulings]] = {}


def current() -> Rulings:
    """Rulings from DUECLOCK_RULINGS_FILE (re-read when the file changes), else all undecided."""
    path = os.environ.get("DUECLOCK_RULINGS_FILE")
    if not path or not os.path.exists(path):
        return Rulings()
    m = os.path.getmtime(path)
    hit = _cache.get(path)
    if hit and hit[0] == m:
        return hit[1]
    with open(path, encoding="utf-8") as f:
        r = Rulings.from_json(f.read())
    _cache[path] = (m, r)
    return r
