# plan.md — WHEN / ORDER
Status per task lives in tracker.md. Numbers [A] unless marked [F]. Capacity: 1 developer ≈25 productive h/week (A-004) + owner for externals (R-010).

## Milestones
| M | Name | Goal | Scope (IDs) | Exit criteria (testable) | Deps | P50 / P90 | Risks | Demo |
|---|---|---|---|---|---|---|---|---|
| M0 | Foundation | Engine + store + ingest | F-001..F-007, F-013..F-018 | engine ≡ independent model (KR1.2) | — | done 2026-11-19 [F] | R-001 | clock CLI |
| M1 | Walking skeleton | Tally→core→buyer page | F-004, F-011, F-019, F-021 | sync→overdue list→buyer link works on real TallyPrime 7.2 VM [F] | M0 | done 2026-11-20 [F] | R-002 | live VM |
| M2 | MVP in code | all 66 roadmap rows built or explicitly blocked | T-030 | suites green; unverified-externally list published (`docs/Architecture.md`) | M1 | done 2026-11-24 [F] | R-001..R-004 | owner screen |
| M3 | Hardening + dependency upgrade | no known advisories; audits automated; hardening backlog | T-001..T-011, T-021..T-029, T-039..T-075 | CI `tests` green on HEAD; T-059 done; T-071 committed before PR #1 merges (other open tasks are stretch, D-014); KR4.1=0 findings; G5 measured | M2 | done 2026-12-23 at bd63eca [F]; stretch open | R-005, R-009, R-012 | green PR checks |
| M4 | Pilot readiness | externals verified | T-013..T-020 | KR2.1 ≥5 fixtures; KR2.2 100%; KR3.1/3.2 measured; KR1.1 8/8; KR5.1 delivered | M3, owner | dev 10 h; lead time 6 / 10 weeks (externals) | R-001..R-004, R-010 | install on clean PC |
| M5 | Pilot launch | ≥3 businesses live | T-034..T-036, T-038 | KR2.3, KR3.3=0, KR5.2=100% | M4 | 2 / 4 weeks | R-002, R-008 | pilot owner screen |
| M6 | Post-launch | scale + deferred features | T-031..T-033, T-012 | decided from pilot data; K-criteria reviewed | M5 | — | R-011 | — |
| M7 | Hardening round 2 | sweeps, mutation, CI and operability gaps | T-076..T-143 | all P0 and P1 ✅; suites green | M3 | est. in tracker.md; does not gate M4 | R-005, R-012 | sweep tests |

## Critical path
M3 exit → T-016 (hosting) → T-018 (installer) → T-019 (pilot recruit) → T-034 → M5. Runs in parallel now, no dev dependency: T-013 (real Tally, earliest test of K1/R-002), T-014 (reviewer, gates KR1.1/R-001), T-015 (WhatsApp lead time).
```mermaid
flowchart LR
  M3((M3 exit)) --> T016[T-016 host] --> T018[T-018 installer] --> T019[T-019 pilot recruit] --> T034[T-034 pilot run] --> M5((M5))
  T013[T-013 real Tally, now] --> T034
  T014[T-014 reviewer, now] --> T035[T-035 language gate] --> M5
  T015[T-015 WhatsApp, now] --> T034
```
Lanes: Dev (M3 backlog) · Owner (T-013, T-015..T-019) · Reviewer (T-014). One writer per working tree: a second session uses its own worktree.

## Release strategy
Branch `build/autonomous-loop` → PR to `main` when M3 exits; tag per milestone; merging to `main` triggers `fly-deploy.yml` (deploys only after tests pass, D-013); after deploy run `scripts/verify_deployment.py`; rollback = previous image (migrations additive). Comms: tracker changelog + LOG.md.

## Capacity / buffer
M3 open hours: tracker.md progress table; new scope is >20% over the 20 h / 28 h baseline, so re-baselined via D-014. M4 lead time dominated by owner/reviewer, buffer 4 weeks on P90.

## Definitions
DoR: acceptance command written; deps ✅; files named. DoD: acceptance passes AND seen working (command output or browser check logged in LOG.md); suites green (SQLite; 3 PG for DB/route changes) and CI `tests` green on the pushed commit before ✅; docs regenerated (`python3 scripts/make_docs.py`); tracker row + changelog updated; `python3 scripts/check_os_files.py` OK; commit small, on branch.
Change control: milestone slip >20% → ADR in blueprint.md + replan here. Goal change → goals.md + ADR.
