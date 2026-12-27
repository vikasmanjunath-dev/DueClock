"""Plain-language explanation of a clock result (F-038). Deterministic text built from the numbers and rule references the engine already
produced: no model, nothing invented. Every sentence names the rule it rests on so a reader can check it. The wording has not been reviewed by a lawyer
or accountant yet (tracker F-038); it describes what the engine did, it does not advise.
"""
from __future__ import annotations

from datetime import date

from .clock import financial_year
from .money import counted
from .money import rupees_sign

from typing import Any, Dict, List

FLAG_TEXT: Dict[str, str] = {
    "SUPPLIER_PROFILE_INCOMPLETE": "Your business profile does not say whether you are a micro or small manufacturer or service provider, so the statutory clock is not applied until you complete it.",
    "REGISTRATION_DATE_MISSING": "Your Udyam registration date is missing. Whether the Act covers a supply made before registration is an open question for the reviewer, so this result is provisional.",
    "REGISTERED_AFTER_SUPPLY": "This supply was made before your Udyam registration. Whether the Act covers it is an open question for the reviewer, so this result is provisional.",
    "AGREEMENT_DAYS_INVALID": "A written agreement is recorded but without a usable number of days, so the 15-day rule was used.",
    "AGREEMENT_CAPPED": "The agreed credit period is longer than the 45 days the Act allows, so 45 days were used.",
    "ACCEPTANCE_DATE_IGNORED": "An acceptance date was recorded but the clock starts from delivery until the reviewer rules on acceptance.",
    "PAYMENT_ALLOCATION_UNRULED": "Part payments are applied to the principal first. Whether they should go to interest first is an open question for the reviewer.",
    "CREDIT_NOTE_TIMING_UNRULED": "Credit notes reduce the balance from their own date. Whether they should reduce it from the invoice date is an open question for the reviewer.",
    "ADJUSTMENT_DATES_APPROXIMATE": "At least one payment or credit has an estimated date, so the interest is approximate.",
    "ADJUSTMENT_HISTORY_INCOMPLETE": "The recorded payments and credits do not add up to the change in the balance, so the interest may be off until the history is completed.",
    "RATE_BEFORE_TABLE": "The due date is earlier than the first bank-rate entry held, so that entry's rate was used as a placeholder.",
    "RATE_TABLE_UNCONFIRMED": "The bank-rate table has entries not yet confirmed against the published rates.",
    "RATE_TABLE_STALE": "The bank-rate table has not been updated recently; a newer rate may apply.",
}

COVERAGE_TEXT = {
    "COVERED": "You are a micro or small enterprise supplying goods or services, so sections 15 and 16 of the MSMED Act apply.",
    "NOT_COVERED_TRADER": "You are registered as a trader. The Act's payment-period and interest rules do not apply to traders, so only the agreed terms matter.",
    "NOT_COVERED_SIZE": "You are a medium or large enterprise, so the Act's payment-period and interest rules do not apply.",
    "NOT_COVERED_REGISTRATION": "A reviewer ruled that supplies made before registration are outside the Act.",
    "UNKNOWN": "Your business profile is incomplete, so it is not known whether the Act applies.",
}


def _rs(x: float) -> str:
    return rupees_sign(x)


def _step(title: str, text: str, rule: str = "", ids: tuple = ()) -> Dict[str, Any]:
    """``ids`` are the IDs from rule_index.RULES (docs/Rules_Index.md), so a reader can go from a sentence to the rule, its wording and the tests that pin it."""
    return {"title": title, "text": text, "rule": rule, "rule_ids": list(ids)}


def explain(c: Dict[str, Any]) -> Dict[str, Any]:
    """c: ClockResult.to_dict(). Returns {'summary', 'steps': [{title, text, rule}], 'flags': [{flag, text}]}."""
    trace = c.get("trace") or []
    steps: List[Dict[str, Any]] = [_step("Does the Act apply?", COVERAGE_TEXT.get(c["coverage"], c["coverage"]), "MSMED Act s.2, s.15", ("R-01",) + (("R-09",) if c["coverage"] == "NOT_COVERED_REGISTRATION" else ()))]
    base_kind = "delivery" if any(t.startswith("base date = delivery") for t in trace) else "invoice"
    steps.append(_step("Where the clock starts", f"It starts on the {base_kind} date, {c['base_date']}.", "MSMED Act s.15 (day of acceptance or deemed acceptance; the engine uses delivery until ruled)", ("R-02",)))
    covered = c["covered"]
    if covered:
        if any(t.startswith("no written agreement") for t in trace):
            why, rule, ids = "There is no written agreement, so the payment is due within 15 days.", "MSMED Act s.15", ("R-03",)
        elif any("capped" in t for t in trace):
            why, rule, ids = f"The written agreement asked for more than the limit, so the limit of {c['statutory_cap_days']} days applies.", "MSMED Act s.15 proviso", ("R-04",)
        elif any("without valid days" in t for t in trace):
            why, rule, ids = "A written agreement is recorded without a number of days, so 15 days apply.", "MSMED Act s.15", ("R-04",)
        else:
            why, rule, ids = f"A written agreement allows {c['effective_days']} days (never more than {c['statutory_cap_days']}).", "MSMED Act s.15", ("R-04",)
        steps.append(_step("Days allowed", why, rule, ids))
    else:
        steps.append(_step("Days allowed", f"Only the agreed terms of {c['effective_days']} days apply; there is no statutory clock.", "", ("R-05",)))
    left = c["days_remaining"]
    state = (f"That makes the due date {c['due_date']}, which is {counted(left, 'day')} away." if left > 0 else f"That makes the due date {c['due_date']}, which is today." if left == 0
             else f"That made the due date {c['due_date']}, so the invoice is {counted(c['overdue_days'], 'day')} overdue.")
    steps.append(_step("Due date", state))
    if covered and c["is_overdue"]:
        adj = c.get("adjustments_used") or 0
        t = (f"Interest runs at {c['annual_interest_rate_pct']:.2f}% a year: three times the bank rate in force on the due date. Unpaid interest is added to the balance at the end of every month. "
             f"On {_rs(c['outstanding'])} outstanding for {c['overdue_days']} days that is {_rs(c['interest'])}.")
        if adj:
            t += f" It follows the {adj} payment(s) or credit(s) recorded, day by day, instead of a single balance."
        steps.append(_step("Interest", t, "MSMED Act s.16; compound with monthly rests", ("R-06", "R-07") + (("R-08",) if adj else ())))
        steps.append(_step("Income-tax effect", f"This is overdue beyond the statutory period. An expense for it may not be deductible for {financial_year(date.fromisoformat(c['due_date']))} until it is paid. Your accountant decides; DueClock only flags it.", "Income-tax Act s.43B(h)", ("R-10",)))
    elif covered and (c.get("settled_interest") or 0) > 0:
        steps.append(_step("Interest", f"It was paid late; interest of {_rs(c['settled_interest'])} had accrued up to the last payment.", "MSMED Act s.16", ("R-06", "R-08")))
    elif covered:
        steps.append(_step("Interest", "Nothing is overdue, so no interest has accrued.", "MSMED Act s.16", ("R-06",)))
    flags = [{"flag": f, "text": FLAG_TEXT.get(f, f)} for f in c.get("review_flags") or []]
    head = f"Invoice due {c['due_date']}; "
    summary = head + ("not covered by the Act." if not covered else f"{counted(c['overdue_days'], 'day')} overdue with {_rs(c['interest'])} interest." if c["is_overdue"] else "not overdue.")
    return {"summary": summary, "steps": steps, "flags": flags, "ruling_ref": c.get("ruling_ref") or "", "ruleset": c.get("ruleset_id") or ""}
