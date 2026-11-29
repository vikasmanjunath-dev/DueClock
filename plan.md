# plan.md — WHEN / ORDER
Status per task lives in tracker.md. Numbers [A] unless marked [F]. Capacity: 1 developer ≈25 productive h/week (A-004) + owner for externals (R-010).

## Milestones
| M | Name | Goal | Scope (IDs) | Exit criteria (testable) | Deps | P50 / P90 | Risks | Demo |
|---|---|---|---|---|---|---|---|---|
| M0 | Foundation | Engine + store + ingest | F-001..F-007, F-013..F-018 | engine ≡ independent model (KR1.2) | — | done 2026-11-19 [F] | R-001 | clock CLI |
| M1 | Walking skeleton | Tally→core→buyer page | F-004, F-011, F-019, F-021 | sync→overdue list→buyer link works on real TallyPrime 7.2 VM [F] | M0 | done 2026-11-20 [F] | R-002 | live VM |
| M2 | MVP in code | all 66 roadmap rows built or explicitly blocked | T-030 | suites green; unverified-externally list published (`docs/Architecture.md`) | M1 | done 2026-11-24 [F] | R-001..R-004 | owner screen |
| M3 | Hardening + dependency upgrade | no known advisories; audits automated | T-001..T-011, T-021..T-029 | KR4.1=0 findings; KR4.2 green on upgraded stack; CI workflows parse; G5 measured | M2 | 15 h left of 20 h / 28 h | R-005, R-009, R-012 | pip-audit clean + suites |
| M4 | Pilot readiness | externals verified | T-013..T-020 | KR2.1 ≥5 fixtures; KR2.2 100%; KR3.1/3.2 measured; KR1.1 8/8; KR5.1 delivered | M3, owner | dev 10 h; lead time 6 / 10 weeks (externals) | R-001..R-004, R-010 | install on clean PC |
| M5 | Pilot launch | ≥3 businesses live | T-034..T-036, T-038 | KR2.3, KR3.3=0, KR5.2=100% | M4 | 2 / 4 weeks | R-002, R-008 | pilot owner screen |
| M6 | Post-launch | scale + deferred features | T-031..T-033, T-012 | decided from pilot data; K-criteria reviewed | M5 | — | R-011 | — |

## Critical path
T-001 → T-002 (M3 exit) ‖ owner lanes: T-016 (hosting) → T-018 (installer) → T-013 (real Tally) → T-019 (pilot recruit) → T-034. Longest lane = owner-dependent: reviewer T-014 (A-003) gates KR1.1 and P-risk R-001.
```mermaid
flowchart LR
  T001[T-001 upgrade] --> T002[T-002 PG on upgrade] --> M3((M3 exit))
  T003[T-003 audit CI] --> M3
  T004[T-004 tests CI] --> M3
  M3 --> T016[T-016 host spike] --> T018[T-018 installer] --> T013[T-013 real Tally]
  T013 --> T019[T-019 pilot recruit] --> T034[T-034 pilot run] --> M5((M5))
  T014[T-014 reviewer] --> T035[T-035 prod language gate] --> M5
  T015[T-015 WhatsApp] --> T034
```
Parallel lanes: Dev (T-001..T-011) · Owner (T-013..T-015, T-017..T-019) · Reviewer (T-014).

## Release strategy
Branch `build/autonomous-loop` → PR to `main` when M3 exits; tag per milestone; image redeploy; rollback = previous image (migrations additive). Comms: tracker changelog + LOG.md.

## Capacity / buffer
M3 dev hours: sum(T-003..T-011 open) = 15 h P50 (T-001, T-002 done) → 28 h P90 (+20% buffer = 34 h ≈ 1.4 weeks). M4 lead time dominated by owner/reviewer, buffer 4 weeks on P90.

## Definitions
DoR: acceptance command written; deps ✅; files named. DoD: acceptance passes AND seen working (command output or browser check logged in LOG.md); suites green (SQLite; 3 PG for DB/route changes); docs regenerated (`python3 scripts/make_docs.py`); tracker row + changelog updated; `python3 scripts/check_os_files.py` OK; commit small, on branch.
Change control: milestone slip >20% → ADR in blueprint.md + replan here. Goal change → goals.md + ADR.
