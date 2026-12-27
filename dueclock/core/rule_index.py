"""Rules as code, indexed (F-065). Every statutory rule the engine applies has an ID, its wording, the section of docs/Statutory_Rules.md that explains it,
the function that implements it, and the tests that pin it. tests/core/test_rule_index.py fails when a section, function or test named here does not exist,
and when a flag the engine can raise has no rule, so the documentation cannot drift from the code.
"""
from __future__ import annotations

from typing import Dict, List

C = "tests/core/test_clock.py::"
CB = "tests/core/test_clock_boundaries.py::"
A = "tests/core/test_adjustments.py::"
R = "tests/core/test_rulings.py::"
RS = "tests/core/test_rules_impact.py::"

# id, title, rule in one sentence, doc section anchor, implementing function (module:name), tests, flags the rule can raise
RULES: List[Dict[str, object]] = [
    {"id": "R-01", "title": "Who is covered", "text": "Micro or small sellers that manufacture or provide services are covered; traders, medium and large sellers are not; an unknown profile is not decided.",
     "doc": "who-is-covered", "code": "clock:assess_coverage", "tests": [C + "test_coverage_matrix", C + "test_e4_trader_is_not_clocked", "tests/core/test_decision_table.py::test_engine_follows_the_table"], "flags": ["SUPPLIER_PROFILE_INCOMPLETE"]},
    {"id": "R-02", "title": "Clock start", "text": "The period runs from the delivery date, or the invoice date when delivery is unknown. An acceptance date is stored but ignored until the reviewer rules (Q1).",
     "doc": "due-date", "code": "clock:evaluate", "tests": [C + "test_open_question_acceptance_date_is_flagged_not_used", R + "test_acceptance_rulings"], "flags": ["ACCEPTANCE_DATE_IGNORED"]},
    {"id": "R-03", "title": "No written agreement: 15 days", "text": "Without a written agreement payment is due 15 days after the start date.",
     "doc": "due-date", "code": "clock:evaluate", "tests": [C + "test_e1_no_agreement_is_15_days"], "flags": []},
    {"id": "R-04", "title": "Written agreement: agreed days, never above 45", "text": "A written agreement sets the days, capped at 45; an agreement without valid days falls back to 15.",
     "doc": "due-date", "code": "clock:evaluate", "tests": [C + "test_e2_agreement_45_days", C + "test_e3_agreement_above_45_is_capped_and_flagged", C + "test_agreement_without_days_falls_back_to_15", CB + "test_exactly_45_agreed_days_is_not_flagged_as_capped"], "flags": ["AGREEMENT_CAPPED", "AGREEMENT_DAYS_INVALID"]},
    {"id": "R-05", "title": "Not covered: agreed terms only", "text": "A seller who is not covered keeps the agreed terms (30 days by default) with no statutory clock or interest.",
     "doc": "due-date", "code": "clock:evaluate", "tests": [C + "test_e4_trader_is_not_clocked"], "flags": []},
    {"id": "R-06", "title": "Interest rate: three times the bank rate", "text": "Interest after the due date is three times the bank rate in force on the due date, or in each month when the reviewer rules so (Q4).",
     "doc": "interest", "code": "clock:evaluate", "tests": [C + "test_e10_rate_policy_changes_interest_when_rate_moves", C + "test_rate_in_force_at_due_date_vs_through_period", R + "test_rate_policy_ruling_drives_interest"], "flags": []},
    {"id": "R-07", "title": "Monthly rests", "text": "Interest is compounded with monthly rests of 30 days; simple interest accrues within a rest.",
     "doc": "interest", "code": "clock:compound_interest", "tests": [C + "test_e5_interest_one_month_plus_28_days", C + "test_e6_interest_exactly_one_month", C + "test_e7_interest_on_outstanding_balance_only", RS + "test_rest_days_parameter", "tests/core/test_xcheck_property.py::test_production_clock_matches_independent_calculator"], "flags": []},
    {"id": "R-08", "title": "Part payments, credit notes, TDS and advances", "text": "Interest follows the balance day by day; payments go to principal first (or interest first by ruling Q10), credit notes reduce from their date (or retroactively by ruling Q11).",
     "doc": "interest", "code": "clock:evaluate", "tests": [A + "test_part_payment_principal_first_then_interest_first", A + "test_credit_note_from_date_vs_retroactive", A + "test_payment_before_the_due_date_just_shrinks_the_bill", "tests/core/test_xcheck_property.py::test_interest_with_adjustments_matches_independent_model"],
     "flags": ["PAYMENT_ALLOCATION_UNRULED", "CREDIT_NOTE_TIMING_UNRULED", "ADJUSTMENT_DATES_APPROXIMATE", "ADJUSTMENT_HISTORY_INCOMPLETE"]},
    {"id": "R-09", "title": "Registration after supply", "text": "Whether a supply made before the Udyam registration date, or with no registration date, is covered is open (Q2, Q8) until ruled.",
     "doc": "review-flags", "code": "clock:evaluate", "tests": [C + "test_open_question_registration_after_supply_is_flagged", CB + "test_registration_on_the_supply_date_is_not_after_supply", R + "test_registration_rulings"], "flags": ["REGISTRATION_DATE_MISSING", "REGISTERED_AFTER_SUPPLY"]},
    {"id": "R-10", "title": "Year-end exposure (Section 43B(h))", "text": "A covered invoice that is overdue and unpaid at the year end is flagged as exposed; payment-basis timing is open (Q3).",
     "doc": "year-end-exposure-section-43bh", "code": "clock:evaluate", "tests": [C + "test_e8_year_end_exposure_flagged", C + "test_e9_invoice_due_after_year_end_has_no_exposure", C + "test_financial_year_boundaries"], "flags": []},
    {"id": "R-11", "title": "Bank-rate table", "text": "Rates come from an effective-dated table; entries not confirmed, not refreshed for 60 days, or missing for the period are flagged.",
     "doc": "review-flags", "code": "rates:RateTable.rate_on", "tests": [C + "test_rate_table_lookup", C + "test_rbi_history_unconfirmed_and_staleness_flags", C + "test_default_rate_table_is_flagged_unconfirmed"], "flags": ["RATE_TABLE_UNCONFIRMED", "RATE_TABLE_STALE", "RATE_BEFORE_TABLE"]},
    {"id": "R-12", "title": "Rules change with the supply date", "text": "The parameters (15, 45, 3x, 30 days) belong to an effective-dated rule set chosen by the supply date, so a change in law is a new row, not an edit.",
     "doc": "interest", "code": "rules:ruleset_for", "tests": [RS + "test_ruleset_selection_by_supply_date", RS + "test_engine_reads_the_rule_set_and_reports_it", RS + "test_impact_report_lists_only_what_changes"], "flags": []},
    {"id": "R-13", "title": "Agreement accepted online counts from acceptance", "text": "A buyer's online acceptance of payment terms is a written agreement for invoices dated on or after the day it was accepted.",
     "doc": "agreement-accepted-online", "code": "store:TenantStore.accept_terms", "tests": ["tests/core/test_terms_digest_explain.py::test_terms_acceptance_counts_from_the_acceptance_date"], "flags": []},
]


def markdown() -> str:
    out = ["# Rules index", "", "Generated from `dueclock/core/rule_index.py`; do not edit by hand. Every rule links to its explanation, its code and the tests that pin it.", "",
           "| ID | Rule | Explained in | Code | Tests | Flags |", "|---|---|---|---|---|---|"]
    for r in RULES:
        tests = "<br>".join(f"`{t.split('::')[1]}`" for t in r["tests"])             # type: ignore[union-attr]
        out.append(f"| {r['id']} | **{r['title']}**: {r['text']} | [Statutory_Rules](Statutory_Rules.md#{r['doc']}) | `{r['code']}` | {tests} | {', '.join('`' + f + '`' for f in r['flags']) or ''} |")    # type: ignore[union-attr]
    return "\n".join(out) + "\n"
