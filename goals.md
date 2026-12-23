# goals.md — WHY / WHAT-success
Tags: [F]act [A]ssumption [R]isk. Detail lives elsewhere: design→blueprint.md, order→plan.md, state→tracker.md. Scope note: technical product only; commercial/legal/agreement planning is out of these files by owner instruction.

## Vision
DueClock tells a micro/small manufacturer on TallyPrime exactly which buyer owes what, what the statute (MSMED ss.15–16, IT s.43B(h)) says is due, and gets it paid — with every number reproducible and nothing sent or written without a person's yes.

## Problem [F]
Overdue receivables + statutory interest are computed by hand or ignored; calculation errors and silent sends destroy trust. Tally holds the data; no tool applies the Act per invoice with a traceable rule.

## Personas
| ID | Who | Job | Activation moment |
|---|---|---|---|
| U1 | Owner/MD of micro/small manufacturer | Know who to chase today; chase safely | First sync shows overdue list with statutory interest |
| U2 | Accountant / CA adviser (many clients) | Review, correct, export for many businesses | Client list with data checks, bulk-safe actions |
| U3 | Buyer's AP clerk | Pay the right amount, dispute with proof | Opens invoice link: amount, UPI pay, promise/dispute |

## North Star
Statutory-correct overdue invoices that reach "paid or promised" within 14 days of first reminder, per active business. Baseline: no live customers [F]; measured from the audit log + buyer events once piloted.
Input metrics: sync freshness (<24 h), reminder delivery rate, buyer-page open rate, dispute-resolved-in-21-days rate.

## OKRs (technical; dates are targets [A])
| ID | Objective / KR | Baseline → Target | By | Source |
|---|---|---|---|---|
| O1 | Every number is right and reviewable | | | |
| KR1.1 | Review flags ruled by a named reviewer | 0/8 → 8/8 | 2027-02-28 | reviewer pack, `rulings.py` |
| KR1.2 | Engine agrees with independent model; planted bugs caught | 3,000 cases/run, 30/30 mutants [F, mutation last run 2026-11-19] → same after every clock change | each release | `test_xcheck_property.py`, `scripts/mutate_clock.py` |
| KR1.3 | RBI rate rows verified to notification | unverified → 100% rows | 2027-01-31 | rate table, reviewer |
| O2 | Works on real customer machines | | | |
| KR2.1 | Real Tally fixtures replayed green | 1 release (7.2 Educational) → ≥5 fixtures, ≥3 releases | 2027-03-31 | `tests/fixtures/tally/real_*.xml` |
| KR2.2 | Windows installer clean-PC checklist | never run → 100% green | 2027-02-15 | `packaging/windows/SMOKE_TEST.md` |
| KR2.3 | First sync succeeds on pilot businesses | 0 → ≥3 businesses ≤30 min each | 2027-03-15 | sync log |
| O3 | Recoverable and always on (numbers below) | | | |
| KR3.1 | Always-on uptime, 30 days | no host → ≥99.5% | 2027-02-28 | `/v1/ready` monitor |
| KR3.2 | Restore rehearsal | weekly automated, RTO unmeasured → RTO ≤30 min, RPO ≤24 h measured once on host | 2027-02-28 | `backup.drill`, runbook |
| KR3.3 | Double-sends | 0 known (claim-first tests) → 0 in production | continuous | `reminder_events` uniqueness |
| O4 | Safe by construction | | | |
| KR4.1 | Runtime dependencies with known advisories | 3 (starlette, cryptography, pypdf) → 0 [F, reached 2026-11-29 in venv; CI guard = T-003] | 2026-12-13 | `pip-audit` |
| KR4.2 | Suites green on every push | SQLite 906 passed/25 skipped [F 2026-12-23, local]; CI green at d5313b1 [F 2026-12-23] → stays green, no skips added | each push | GitHub `tests` workflow |
| KR4.3 | Hostile-input/authz sweeps | 0 server errors, 0 role bypasses [F] → stays 0 | each release | `test_fuzz_public.py`, `test_authorization_sweep.py` |
| O5 | Buyers actually get messages in their language | | | |
| KR5.1 | Real provider delivery (WhatsApp) | mock only → 1 approved template delivered end-to-end | 2027-03-15 | provider log |
| KR5.2 | Hindi/Kannada lines native-reviewed before prod enabling | 0% → 100% of lines shown | 2027-03-15 | `language_review.py` ledger |

## Guardrails (never trade away)
G1 connector sends zero write requests to Tally (`assert_read_only`). G2 no reminder without opt-in; ≤1 message per buyer per day. G3 nothing changes by itself: findings are prompts; apply only on a person's yes. G4 audit chain verifies (`/v1/audit/verify`) after every release. G5 p95 owner page ≤1.0 s except insights/report ≤2.5 s at 5,000 invoices (now 0.4 s and 1.9–2.0 s [F]).

## Scope (MoSCoW)
Must: statutory engine, Tally read-only connector, reminders (opt-in), buyer page, bank match, audit/evidence, owner screen, backups. Should: adviser console, digests, benchmarks (opt-in), PDF notices (draft), Ask. Could: TReDS pack, filing pack, owner WhatsApp bot. Won't (now): Account Aggregator feed F-020, verified-invoice network F-058, buyer-side mode F-062, more connectors F-039 until a real second export exists.

## Non-goals
Auto-sending legal notices; write-back to Tally by default; credit scoring of buyers; language-model drafting of statutory text; storing card/bank credentials.

## Kill / pivot criteria
K1 Real TallyPrime XML parse failures >5% across ≥5 real fixtures by 2027-03-31 → pivot to CSV/Excel-first import (new ADR).
K2 Hosting uptime <99% two months running after 2027-02-28 → move scheduler+DB to managed platform (ADR D-010 revisit).
K3 Reviewer overturns >2 of the 13 rows in `docs/Rules_Index.md` materially → freeze releases, re-baseline engine before any pilot.
K4 No pilot business completes first sync by 2027-04-30 → stop feature work, fix onboarding (F-008/F-009) only.
