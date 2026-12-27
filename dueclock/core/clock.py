"""Statutory-clock engine: pure functions, no I/O, no LLM.

Rules implemented (validation report; MSMED Act ss.15-16, Income Tax Act s.43B(h)):
- Covered sellers are Udyam MICRO or SMALL manufacturers or service providers. Traders are not covered.
- Due date = delivery date (or invoice date) + 15 days, or + agreed days capped at 45 with a written agreement.
- Interest = 3x the bank rate, compounded monthly (30-day rests), pro-rata for the remaining days.

Open questions are kept as review flags, never silently decided (see QA Plan E11, E12):
- acceptance date vs delivery date: ignored unless ``use_acceptance_date=True`` (flag ACCEPTANCE_DATE_IGNORED)
- Udyam registration date after the supply date: flag REGISTERED_AFTER_SUPPLY (still computed)
- rate policy: AT_DUE_DATE (default) or THROUGH_PERIOD
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from .rates import RateTable
from . import rulings as _rulings
from .rules import MSMED_2006, RuleSet, ruleset_for
from .adjustments import Adjustment, simulate
from fractions import Fraction

ENGINE_VERSION = "clock-1.1.0"
# Defaults of the current rule set (see rules.py). evaluate() reads the rule set in force on the invoice's supply date, not these names.
INTEREST_MULTIPLIER = MSMED_2006.interest_multiplier
NO_AGREEMENT_DAYS = MSMED_2006.no_agreement_days
MAX_AGREEMENT_DAYS = MSMED_2006.max_agreement_days
NOT_COVERED_DEFAULT_DAYS = MSMED_2006.not_covered_default_days


class Coverage(str, Enum):
    COVERED = "COVERED"
    NOT_COVERED_TRADER = "NOT_COVERED_TRADER"
    NOT_COVERED_SIZE = "NOT_COVERED_SIZE"
    NOT_COVERED_REGISTRATION = "NOT_COVERED_REGISTRATION"   # only by reviewer ruling on Udyam registration date
    UNKNOWN = "UNKNOWN"


class RatePolicy(str, Enum):
    AT_DUE_DATE = "at_due_date"
    THROUGH_PERIOD = "through_period"


@dataclass(frozen=True)
class SupplierFacts:
    category: str                      # MICRO, SMALL, MEDIUM, LARGE, UNKNOWN
    activity: str                      # MANUFACTURING, SERVICES, TRADING, UNKNOWN
    udyam_registration_date: Optional[date] = None


@dataclass(frozen=True)
class InvoiceFacts:
    invoice_date: date
    outstanding: float
    delivery_date: Optional[date] = None
    acceptance_date: Optional[date] = None
    has_written_agreement: bool = False
    agreed_credit_days: int = 0
    original_amount: Optional[float] = None                      # invoice value; with ``adjustments`` the interest follows the balance day by day
    adjustments: Tuple[Adjustment, ...] = ()


@dataclass(frozen=True)
class ClockResult:
    coverage: str
    covered: bool
    base_date: date
    due_date: date
    statutory_cap_days: Optional[int]
    effective_days: int
    days_remaining: int
    overdue_days: int
    is_overdue: bool
    outstanding: float
    annual_interest_rate_pct: float
    interest: float
    disallowance_exposure: bool
    financial_year: str
    review_flags: List[str] = field(default_factory=list)
    trace: List[str] = field(default_factory=list)
    engine_version: str = ENGINE_VERSION
    ruling_ref: str = ""
    ruleset_id: str = ""
    interest_paid: float = 0.0
    principal_outstanding: Optional[float] = None
    adjustments_used: int = 0
    settled_interest: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        for k in ("base_date", "due_date"):
            d[k] = d[k].isoformat()
        return d


def assess_coverage(supplier: SupplierFacts) -> Coverage:
    cat, act = (supplier.category or "UNKNOWN").upper(), (supplier.activity or "UNKNOWN").upper()
    if act == "TRADING":
        return Coverage.NOT_COVERED_TRADER
    if cat in ("MEDIUM", "LARGE"):
        return Coverage.NOT_COVERED_SIZE
    if cat in ("MICRO", "SMALL") and act in ("MANUFACTURING", "SERVICES"):
        return Coverage.COVERED
    return Coverage.UNKNOWN


IST = timezone(timedelta(hours=5, minutes=30))


def ist_today(now: Optional[datetime] = None) -> date:
    """Today's date in India. A UTC host is a day behind from 18:30 to midnight, and interest days and due dates follow the Indian calendar."""
    return (now or datetime.now(timezone.utc)).astimezone(IST).date()


def compound_interest(principal: float, overdue_days: int, annual_rate_pct: float, rest_days: int = MSMED_2006.rest_days) -> float:
    """Monthly rests: each full rest period (30 days) compounds; the remainder days accrue pro-rata."""
    if principal <= 0 or overdue_days <= 0:
        return 0.0
    mr = annual_rate_pct / 100.0 / 12.0
    full, rem = divmod(overdue_days, rest_days)
    amount = principal * (1.0 + mr) ** full
    if rem:
        amount *= 1.0 + mr * rem / float(rest_days)
    return round(amount - principal, 2)


def _interest_through_period(principal: float, due: date, overdue_days: int, rates: RateTable, rs: RuleSet = MSMED_2006) -> float:
    full, rem = divmod(overdue_days, rs.rest_days)
    amount = principal
    for k in range(full):
        mr = rates.rate_on(due + timedelta(days=rs.rest_days * k)) * rs.interest_multiplier / 100.0 / 12.0
        amount *= 1.0 + mr
    if rem:
        mr = rates.rate_on(due + timedelta(days=rs.rest_days * full)) * rs.interest_multiplier / 100.0 / 12.0
        amount *= 1.0 + mr * rem / float(rs.rest_days)
    return round(amount - principal, 2)


def financial_year(d: date) -> str:
    y = d.year if d.month >= 4 else d.year - 1
    return f"FY {y}-{str(y + 1)[-2:]}"


def financial_year_end(d: date) -> date:
    return date(d.year + 1, 3, 31) if d.month >= 4 else date(d.year, 3, 31)


def evaluate(
    invoice: InvoiceFacts,
    supplier: SupplierFacts,
    as_of: date,
    rates: Optional[RateTable] = None,
    *,
    rate_policy: Optional[RatePolicy] = None,
    use_acceptance_date: Optional[bool] = None,
    rulings: Optional["_rulings.Rulings"] = None,
    ruleset: Optional[RuleSet] = None,
) -> ClockResult:
    """Explicit arguments win over reviewer rulings; rulings win over the defaults. Undecided rulings keep the default and its review flag."""
    rates = rates or RateTable.default()
    rl = rulings if rulings is not None else _rulings.current()
    if rate_policy is None:
        rate_policy = RatePolicy(rl.rate_policy) if rl.rate_policy != _rulings.UNDECIDED else RatePolicy.AT_DUE_DATE
    acceptance_ruled = use_acceptance_date is None and rl.acceptance_date != _rulings.UNDECIDED
    if use_acceptance_date is None:
        use_acceptance_date = rl.acceptance_date == "use_acceptance"
    flags: List[str] = []
    trace: List[str] = []

    base = invoice.delivery_date or invoice.invoice_date
    trace.append(f"base date = {'delivery' if invoice.delivery_date else 'invoice'} date {base.isoformat()}")
    if invoice.acceptance_date and invoice.acceptance_date != base:
        if use_acceptance_date:
            base = invoice.acceptance_date
            trace.append(f"acceptance date used: {base.isoformat()}")
        elif acceptance_ruled:
            trace.append(f"acceptance date ignored by reviewer ruling Q1 ({rl.reviewer}, {rl.reviewed_on})")
        else:
            flags.append("ACCEPTANCE_DATE_IGNORED")
            trace.append("acceptance date differs from delivery; ignored until the rule is confirmed")

    rs = ruleset or ruleset_for(base)                  # parameters in force on the supply date
    trace.append(f"rule set {rs.id}")
    coverage = assess_coverage(supplier)
    covered = coverage == Coverage.COVERED
    if coverage == Coverage.UNKNOWN:
        flags.append("SUPPLIER_PROFILE_INCOMPLETE")
    cov_value = coverage.value
    if covered:
        for cond, field_, flag, why in (
            (supplier.udyam_registration_date is None, "registration_missing", "REGISTRATION_DATE_MISSING", "Udyam registration date unknown"),
            (supplier.udyam_registration_date is not None and supplier.udyam_registration_date > base, "registered_after_supply", "REGISTERED_AFTER_SUPPLY", "supply before Udyam registration"),
        ):
            if not cond:
                continue
            ruling = getattr(rl, field_)
            if ruling == _rulings.UNDECIDED:
                flags.append(flag)
            elif ruling == "not_covered":
                covered, cov_value = False, Coverage.NOT_COVERED_REGISTRATION.value
                trace.append(f"{why}: not covered by reviewer ruling ({rl.reviewer}, {rl.reviewed_on})")
            else:
                trace.append(f"{why}: covered by reviewer ruling ({rl.reviewer}, {rl.reviewed_on})")

    cap: Optional[int]
    if covered:
        if invoice.has_written_agreement:
            cap = rs.max_agreement_days
            if invoice.agreed_credit_days <= 0:
                days = rs.no_agreement_days
                flags.append("AGREEMENT_DAYS_INVALID")
                trace.append("written agreement without valid days: 15-day rule applied")
            elif invoice.agreed_credit_days > rs.max_agreement_days:
                days = rs.max_agreement_days
                flags.append("AGREEMENT_CAPPED")
                trace.append(f"agreed {invoice.agreed_credit_days} days capped at {rs.max_agreement_days} (MSMED s.15)")
            else:
                days = invoice.agreed_credit_days
                trace.append(f"written agreement: {days} days (cap {rs.max_agreement_days})")
        else:
            cap, days = rs.no_agreement_days, rs.no_agreement_days
            trace.append("no written agreement: 15-day rule (MSMED s.15)")
    else:
        cap = None
        days = invoice.agreed_credit_days if invoice.agreed_credit_days > 0 else rs.not_covered_default_days
        trace.append(f"not covered ({cov_value}): agreed terms of {days} days, no statutory clock")

    due = base + timedelta(days=days)
    remaining = (due - as_of).days
    outstanding = max(0.0, round(invoice.outstanding, 2))
    overdue = max(0, (as_of - due).days) if outstanding > 0 else 0
    is_overdue = overdue > 0

    def _simulate(until: date) -> Dict[str, float]:
        alloc = rl.payment_allocation if rl.payment_allocation != _rulings.UNDECIDED else "principal_first"
        cn = rl.credit_note_timing if rl.credit_note_timing != _rulings.UNDECIDED else "from_date"
        after_due = [a for a in invoice.adjustments if a.on > due]
        if any(a.kind != "credit_note" for a in after_due) and rl.payment_allocation == _rulings.UNDECIDED:
            flags.append("PAYMENT_ALLOCATION_UNRULED")
        if any(a.kind == "credit_note" for a in invoice.adjustments) and rl.credit_note_timing == _rulings.UNDECIDED:
            flags.append("CREDIT_NOTE_TIMING_UNRULED")
        if any(a.approximate for a in invoice.adjustments):
            flags.append("ADJUSTMENT_DATES_APPROXIMATE")
        reduced = sum(a.amount for a in invoice.adjustments)
        original = invoice.original_amount if invoice.original_amount is not None else invoice.outstanding + reduced
        gap = round(original - reduced - invoice.outstanding, 2)
        adjs = list(invoice.adjustments)
        if gap > 0.005:                                   # reduction with no recorded history: treat as paid on the due date (the old behaviour) and say so
            adjs.append(Adjustment("payment", due, gap, True, "history not recorded"))
            flags.append("ADJUSTMENT_HISTORY_INCOMPLETE")
        if rate_policy == RatePolicy.THROUGH_PERIOD:
            mrate = lambda k: Fraction(str(rates.rate_on(due + timedelta(days=rs.rest_days * k)))) * rs.interest_multiplier / 1200
        else:
            mrate = lambda k: Fraction(str(rates.rate_on(due))) * rs.interest_multiplier / 1200
        sim = simulate(original, due, until, mrate, adjs, rest_days=rs.rest_days, allocation=alloc, credit_note_timing=cn)
        trace.append(f"interest follows {len(invoice.adjustments)} recorded adjustment(s): payments applied {alloc.replace('_', ' ')}, credit notes {cn.replace('_', ' ')}")
        return sim

    settled_interest = 0.0
    rate_pct = rates.rate_on(due) * rs.interest_multiplier
    interest = interest_paid = 0.0
    principal_out: Optional[float] = None
    if covered and is_overdue:
        if invoice.adjustments:
            sim = _simulate(as_of)
            interest, interest_paid, principal_out = round(sim["interest_outstanding"], 2), round(sim["interest_paid"], 2), round(sim["principal_outstanding"], 2)
        elif rate_policy == RatePolicy.THROUGH_PERIOD:
            interest = _interest_through_period(outstanding, due, overdue, rates, rs)
        else:
            interest = compound_interest(outstanding, overdue, rate_pct, rs.rest_days)
        trace.append(f"interest {rate_pct:.2f}% p.a. ({rs.interest_multiplier}x bank rate), monthly rests, {overdue} days overdue")
    if covered and not is_overdue and outstanding <= 0 and invoice.adjustments and max(a.on for a in invoice.adjustments) > due:
        last = min(as_of, max(a.on for a in invoice.adjustments))             # fully paid late: the interest accrued up to the last payment is still owed
        sim = _simulate(last)
        settled_interest = round(sim["interest_outstanding"], 2)
        interest_paid = round(sim["interest_paid"], 2)
        principal_out = round(sim["principal_outstanding"], 2)
    if covered and is_overdue and not rates.covers(due):
        flags.append("RATE_BEFORE_TABLE")
        trace.append(f"due date {due.isoformat()} is before the first rate row ({rates.first_date.isoformat()}); the first row's rate is a placeholder")
    if not rates.fully_confirmed:
        flags.append("RATE_TABLE_UNCONFIRMED")
    if rates.is_stale(as_of):
        flags.append("RATE_TABLE_STALE")

    exposure = covered and is_overdue
    if exposure:
        trace.append("43B(h) exposure flagged; payment-basis rule awaits reviewer confirmation")

    return ClockResult(
        coverage=cov_value, covered=covered, base_date=base, due_date=due, statutory_cap_days=cap,
        effective_days=days, days_remaining=remaining, overdue_days=overdue, is_overdue=is_overdue,
        outstanding=outstanding, annual_interest_rate_pct=round(rate_pct, 4), interest=interest,
        disallowance_exposure=exposure, financial_year=financial_year(as_of), review_flags=flags, trace=trace, ruling_ref=rl.ref, ruleset_id=rs.id, interest_paid=interest_paid, principal_outstanding=principal_out, adjustments_used=len(invoice.adjustments), settled_interest=settled_interest,
    )


def year_end_exposure(invoice: InvoiceFacts, supplier: SupplierFacts, any_date_in_fy: date, rates: Optional[RateTable] = None) -> ClockResult:
    """Evaluate as of the financial year end that contains ``any_date_in_fy``."""
    return evaluate(invoice, supplier, financial_year_end(any_date_in_fy), rates)
