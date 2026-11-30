# Statutory rules as implemented

Source of truth is the code (`dueclock/core/clock.py`) and the reviewer-readable table `tests/core/decision_table_due_days.csv`. This page explains them. Nothing here is legal advice; anything marked **open** is waiting for a named reviewer.

## Who is covered
Udyam **micro or small** sellers that **manufacture or provide services**. Traders are not covered; medium and large sellers are not covered. Unknown category or activity gives coverage `UNKNOWN`, never an assumption. A seller can also be excluded by reviewer ruling for supplies before its Udyam registration date (`NOT_COVERED_REGISTRATION`, only if ruled).

## Due date
Clock start = delivery date, or the invoice date if delivery is missing (an acceptance date is stored but ignored until ruling Q1).
- No written agreement: start + **15 days**.
- Written agreement with agreed days: start + agreed days, **capped at 45** (`AGREEMENT_CAPPED`); an agreement with no valid days falls back to 15 (`AGREEMENT_DAYS_INVALID`).
- Not-covered sellers: agreed days, or 30 by default, with no statutory clock.
Tally credit terms are shown to the owner as a hint but are **not** a written agreement; only the owner recording one changes the clock.

## Interest
3 times the bank rate in force on the due date (`AT_DUE_DATE`, default) or in each month (`THROUGH_PERIOD`, ruling Q4), compounded with **monthly rests of 30 days**, the remainder pro rata, on the outstanding balance. Rates come from the dated table in `rates.py`; a due date before the first row raises `RATE_BEFORE_TABLE`.
With recorded adjustments (`adjustments.py`) the balance changes on each payment, credit note, TDS or advance date: part payments are applied principal first by default (ruling Q10), credit notes reduce principal from their date (ruling Q11). A fully paid but late invoice reports `settled_interest`.
Parameters (15, 45, 3x, 30 days) live in an effective-dated `RuleSet` chosen by the supply date, so a change in law is a new row (`rules.py`).

## Agreement accepted online
A buyer can accept proposed payment terms (1 to 45 days) on their invoice link: fixed wording, typed name, a tick, recorded with the time and fingerprints of network address and browser. It counts as the written agreement **for invoices dated on or after the acceptance date**; earlier invoices stay on the 15-day rule. Whether an agreement made after a supply can govern that supply is the open question Q6, so the engine takes the cautious reading. Evidence: `GET /v1/terms/{offer}/evidence`.

## Year-end exposure (Section 43B(h))
Flagged when a covered invoice is overdue and unpaid on the as-of date (31 March for the year-end view). Payment-basis timing (paid after year-end) is **open** (Q3).

## Review flags
| Flag | Meaning |
|---|---|
| `ACCEPTANCE_DATE_IGNORED` | An acceptance date exists but the clock starts at delivery (Q1 open). |
| `REGISTERED_AFTER_SUPPLY`, `REGISTRATION_DATE_MISSING` | Supply predates the Udyam registration date, or the date is unknown (Q2, Q8 open). |
| `SUPPLIER_PROFILE_INCOMPLETE` | Category or activity missing. |
| `AGREEMENT_CAPPED`, `AGREEMENT_DAYS_INVALID` | See due date. |
| `RATE_TABLE_UNCONFIRMED`, `RATE_TABLE_STALE`, `RATE_BEFORE_TABLE` | Rate table not fully verified against RBI, not checked for 60 days, or missing for the period. |
| `PAYMENT_ALLOCATION_UNRULED`, `CREDIT_NOTE_TIMING_UNRULED` | Adjustments exist and Q10 or Q11 is not ruled. |
| `ADJUSTMENT_DATES_APPROXIMATE`, `ADJUSTMENT_HISTORY_INCOMPLETE` | A payment date is a guess (balance dropped in Tally), or part of a reduction has no recorded history (treated as paid on the due date). |

## Reviewer questions (rulings)
Q1 acceptance date; Q2 supply before registration; Q3 year-end exposure; Q4 rate policy; Q5 interest method (confirmation); Q6 written agreement timing and proof; Q7 rate rows; Q8 registration date unknown; Q9 disputes and interest (recorded, not yet enforced); Q10 payment allocation; Q11 credit note timing. They are asked in the reviewer pack (`reviewer_pack/DueClock_Reviewer_Pack.xlsx`) with a structured answer column; `Reviewer_Guide.md` explains intake.

## Explanations and proof
Every result has a trace. `coverage_doctor` explains why a rule applies and what the owner can fix. A calculation certificate embeds the inputs, rate rows and rulings so the number can be recomputed on any machine.
