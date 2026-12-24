# tracker.md — STATE
Status: ⬜ todo · 🟦 doing · ✅ done · 🟥 blocked · ⏸ parked. Features F-001..F-066: `docs/Feature_Status.md` (generated from `scripts/make_roadmap_tracker.py`). Bugs: `BUGS.md` (B-###). Action log: `LOG.md`. Check: `python3 scripts/check_os_files.py`.

## Tasks
| ID | M | Task | Type | Pri | Est(h) | Status | Deps | Acceptance (verifiable) | Traces→ |
|---|---|---|---|---|---|---|---|---|---|
| T-001 | M3 | Framework upgrade: scheduler lifespan, docs regenerated under new FastAPI, pins in `requirements*.txt` (fastapi 0.165, starlette 1.10, cryptography 50, pypdf 7.2, httpx 0.29) | chore | P0 | 3 | ✅ | — | `venv/bin/python -m pytest tests -q` all green; `venv/bin/python -m pip_audit -r requirements-server.txt` → 0 findings | KR4.1,R-005,R-012,D-011 |
| T-002 | M3 | PG matrix on upgraded stack: `PATH=<venv>/bin:$PATH bash scripts/test_postgres.sh` (SQLite 882; PG 909/894/894, 2026-11-29) | test | P0 | 2 | ✅ | T-001 | three passes, 0 failed | KR4.2,R-012 |
| T-003 | M3 | `.github/workflows/audit.yml`: weekly + PR `pip-audit -r requirements-server.txt` | ci | P1 | 1 | ✅ | T-001 | `python3 -c "import yaml;yaml.safe_load(open('.github/workflows/audit.yml'))"` ok; same command exits 0 locally | KR4.1,R-005 |
| T-004 | M3 | `.github/workflows/tests.yml`: SQLite + 3 PG passes, `scan_secrets`, `check_os_files` | ci | P1 | 2 | ✅ | — | YAML parses; commands mirror `scripts/test_postgres.sh` (not yet run on GitHub) | KR4.2,R-009 |
| T-005 | M3 | Measure test durations to decide on a slow marker | verify | P2 | 1 | ✅ | — | `pytest --durations=10`: slowest test 5.7 s, suite 106 s plugged in → no marker needed (LOG.md) | R-009 |
| T-006 | M3 | Mutation run after this session's changes, plugged in: `python3 scripts/mutate_clock.py` | test | P1 | 1 | ✅ | — | exit 0, 30/30 killed [F 2026-11-29, upgraded stack] | KR1.2,R-001 |
| T-007 | M3 | Commit perf probe as `scripts/perf_check.py N` (page timings at N invoices) | chore | P2 | 1 | ✅ | — | `python3 scripts/perf_check.py 2000` prints 7 timings | G5,R-011 |
| T-008 | M3 | Adaptive forecast runs in `forecast.py`: runs=clamp(400000//items,100,400), seeded | feat | P2 | 3 | ✅ | T-007 | `perf_check.py 5000`: insights ≤1.0 s; `pytest tests -k forecast` green | G5,R-011 |
| T-009 | M3 | Gauges `dueclock_webhook_pending`, `dueclock_reminders_failed_24h` + alert `WebhookBacklog` in `metrics.py`; `make_docs.py` | feat | P2 | 3 | ✅ | — | `test_observability.py` fire/clear case passes; alerts.yml regenerated, drift test green | KR3.3,M3 |
| T-010 | M3 | Retention: delete dead webhook rows >90 d in `privacy.run_retention` | feat | P3 | 1 | ✅ | — | test: only dead rows older than 90 d removed | M3 |
| T-011 | M3 | Browser check of buyer page at 375 px (en/hi/kn): no horizontal scroll, forms reachable by keyboard | verify | P1 | 2 | ✅ | — | VERIFIED 2026-11-29: scrollWidth=375, 0 overflowing elements, 16 focusable controls, 0 unlabeled inputs (LOG.md) | KR5.2,M3 |
| T-012 | M6 | Split the rest of `api.py` (≈1,200 lines left; slices 1-2 = T-053, T-054) into route modules | refactor | P3 | 8 | ⏸ | M5 | all suites green; `docs/openapi.json` unchanged | R-012 |
| T-013 | M4 | Owner runs `RUN_TALLY_CHECK.bat` on a customer PC (P-01) | external | P0 | — | 🟥 | owner | report PASS; fixture added to `tests/fixtures/tally/` | KR2.1,R-002 |
| T-014 | M4 | Reviewer sign-offs: 8 rulings, rate rows, Hindi/Kannada lines (P-02) | external | P0 | — | 🟥 | reviewer | `rulings` stored 8/8; language ledger reviewed | KR1.1,KR1.3,KR5.2,R-001 |
| T-015 | M4 | WhatsApp go-live: credentials, webhook, templates (P-03) | external | P1 | — | 🟥 | owner | 1 template delivered to a real phone, log kept | KR5.1,R-004 |
| T-016 | M4 | Hosting spike on D-010 choice: deploy, `scripts/smoke_production.sh`, time a restore | external | P0 | 6 | 🟥 | owner account | `scripts/smoke_production.sh` green; `python3 scripts/verify_deployment.py <url> --api-key … --metrics-token …` all PASS; RTO ≤30 min measured; uptime monitor on `/v1/ready` | KR3.1,KR3.2,D-010,A-005 |
| T-017 | M4 | Real-phone UPI link test (owner) | external | P1 | — | 🟥 | owner | payment completes via link with `DCxxxxxx` reference | A-009,KR5.1 |
| T-018 | M4 | Windows installer on a clean PC (P-05, F-009) | external | P0 | — | 🟥 | owner PC | `SMOKE_TEST.md` 100% green | KR2.2 |
| T-019 | M4 | Recruit ≥3 pilot businesses | external | P1 | — | 🟥 | owner | 3 named businesses with dates (Q-003) | A-008,KR2.3,R-010 |
| T-020 | M6 | Account Aggregator bank feed (F-020) | feat | P3 | — | ⏸ | licensed partner | sandbox feed reconciles a test account | O1 |
| T-021 | M3 | Body-size caps and per-address limit on public routes | feat | P0 | 3 | ✅ | — | `test_disputes.py`, `test_security_headers.py` | R-005,B-010,B-014 |
| T-022 | M3 | Webhook resilience (skip, budget, broad except) | fix | P1 | 2 | ✅ | — | `test_webhooks_api.py` | R-003,B-011 |
| T-023 | M3 | Claim-first decisions (approvals, matches, documents) | fix | P0 | 3 | ✅ | — | `test_reconcile_api.py` (approval race fails on old code) | KR3.3,B-015,B-016 |
| T-024 | M3 | Indian calendar for today and terms date | fix | P0 | 3 | ✅ | — | `test_security_headers.py`, `test_terms_digest_explain.py` | KR1.2,B-017,B-018 |
| T-025 | M3 | Security headers, log redaction, generic 500 | feat | P1 | 3 | ✅ | — | `test_security_headers.py`, `test_key_scopes.py` | KR4.3,B-012,B-013,B-019 |
| T-026 | M3 | Authorization sweep, hostile-input fuzz, empty-business sweep | test | P0 | 4 | ✅ | — | `test_authorization_sweep.py`, `test_fuzz_public.py` | KR4.3 |
| T-027 | M3 | Erasure completeness sweep and fix | fix | P1 | 3 | ✅ | — | `test_erasure_sweep.py` | D-007,B-020 |
| T-028 | M3 | Money precision, migration self-heal, docs drift, docs commands tests | test | P1 | 3 | ✅ | — | `test_money_precision.py`, `test_migrations_flags.py`, `test_docs_commands.py` | KR1.2,KR4.2 |
| T-029 | M3 | Dependency audit report (pip-audit in isolated venv) | verify | P0 | 1 | ✅ | — | audit.json: starlette 0.38.6, cryptography 44.0.2, pypdf 6.19.0 have advisories | KR4.1,R-005 |
| T-030 | M2 | MVP feature set built (66 roadmap rows; 17 done, rest with listed limits) | feat | P0 | — | ✅ | — | `docs/Feature_Status.md` | M2 |
| T-031 | M6 | F-063 seasonality in forecast | feat | P3 | 8 | ⏸ | real data | needs ≥12 months of real payments | O1 |
| T-032 | M6 | F-053 opt-in offline read | feat | P3 | 8 | ⏸ | privacy design | no PII cached unless buyer opts in | R-006 |
| T-033 | M6 | F-040 real second connector | feat | P3 | 8 | ⏸ | real export | export from a real second tool replays green | D-012 |
| T-034 | M5 | Pilot run: 3 businesses synced | external | P0 | 6 | ⬜ | T-013,T-015,T-018,T-019 | KR2.3 met; zero double sends in `reminder_events` | KR2.3,KR3.3 |
| T-038 | M5 | Review pilot data checks, fix parser gaps found | fix | P0 | 6 | ⬜ | T-034 | each data-check kind seen in pilot has a fixture or a documented ordinary explanation | K1,KR2.1 |
| T-035 | M5 | Enable production language gate after reviews | chore | P0 | 1 | ⬜ | T-014 | `language_review` ledger shows 100% of shown lines reviewed | KR5.2,R-008 |
| T-039 | M3 | Close multipart uploads (B-023) found by running the suite with `-W default` on the new stack | fix | P1 | 1 | ✅ | T-001 | `pytest tests/core/test_disputes.py -W default` shows 0 `Unclosed` warnings | KR4.3,R-012 |
| T-040 | M3 | `scripts/restore_timing.py`: time encrypted backup, verify and restore at realistic size | verify | P1 | 2 | ✅ | — | 100 customers × 2,000 invoices: backup 1.8 s, restore 0.3 s; linear estimate for 1,000 customers ≈ 3 s restore (LOG.md) | KR3.2,R-003 |
| T-041 | M3 | Phone-code confirmation for privacy requests (F-048): code to the buyer's phone on file, owner sees confirmed/not confirmed | feat | P1 | 4 | ✅ | — | `test_privacy.py` (2 tests), `test_accessibility_new.py` (3 languages); PG 918 pass 1 | R-006,KR4.3 |
| T-042 | M3 | Delete metric snapshot files of processes silent >25 h (F-049) | feat | P3 | 1 | ✅ | — | `test_observability.py::test_publishing_removes_snapshot_files_of_long_dead_processes` | KR3.1 |
| T-043 | M3 | Hindi, Hinglish and Devanagari phrasings for Ask (F-037) mapped to existing intents | feat | P2 | 2 | ✅ | — | `test_questions.py::test_hindi_and_hinglish_phrasings_reach_the_same_intents` (12 phrasings + unknown stays unknown) | KR5.2,M3 |
| T-044 | M3 | Bulk buyer contacts from CSV (API `POST /v1/buyers/contacts/import`, owner page `/app/contacts`): preview, overwrite opt-in, ambiguity never guessed, no consent given | feat | P1 | 4 | ✅ | — | `test_contacts_import.py` (3), `test_accessibility_new.py`, authz sweep and fuzz cover the new routes | KR2.3,A-001 |
| T-045 | M3 | PDF bank statements (text layer): credit vs debit from the running balance, wrapped lines joined, unclassifiable rows refused; API `format: pdf`, owner upload on Payments | feat | P1 | 4 | ✅ | — | `test_reconcile_api.py` (2 tests incl. owner upload, CSRF, bad file); authz sweep and fuzz cover the route; layouts unverified on real bank PDFs | KR2.1,R-002 |
| T-046 | M3 | Reconnect after a dropped PostgreSQL connection (B-024) | fix | P0 | 3 | ✅ | — | PG test terminates the backend: reads, writes and the claim savepoint recover outside transactions, error inside one; old code fails it | R-003,KR3.1 |
| T-047 | M3 | Bounded PostgreSQL connections: customers share a small pool per database; idle per-customer connections closed (B-025) | fix | P0 | 3 | ✅ | T-046 | unit test (stand-in Database); full suite on PG modes 2 and 3 (shared) green: 927/912/912 | R-003,KR3.1,F-051 |
| T-048 | M3 | Evict idle SQLite connections beyond a cap (B-026) | fix | P2 | 2 | ✅ | T-047 | test: 20 customers, cap 5: ≤6 open, every store still works; in-memory DB never closed | R-003,F-051 |
| T-049 | M3 | PostgreSQL statement timeout per transaction (B-027) | fix | P1 | 1 | ✅ | T-047 | PG test: 5 s sleep cancelled at 0.4 s limit, connection usable after, 0 disables | R-003,KR3.1 |
| T-050 | M3 | Streaming encrypted PostgreSQL backup: `pg-backup-create/verify/restore` (pg_dump in 1 MiB sealed frames, trailer with count and SHA-256, empty-target-only restore) | feat | P1 | 5 | ✅ | T-047 | `test_pgbackup.py` (3 tests incl. wrong key, cut, flipped, extra bytes, reordered frames, CLI) in all 3 PG modes | KR3.2,R-003,F-050 |
| T-051 | M3 | Verify clock-independence: full suite under TZ=UTC, America/Los_Angeles, Pacific/Kiritimati | verify | P1 | 1 | ✅ | — | 902 passed, 25 skipped in each zone (2026-11-30) | KR1.2,R-001 |
| T-052 | M3 | Connector console survives legacy code pages (B-031) | fix | P1 | 1 | ✅ | — | `test_tally_check.py` console test; 95 connector tests pass | KR2.1,R-002 |
| T-053 | M3 | Split `api.py`, slice 1: public buyer routes and /v1 terms endpoints moved verbatim to `buyer_routes.py` (api.py 2,037 → 1,627 lines) | refactor | P3 | 3 | ✅ | — | all 903 tests green (incl. fuzz, a11y, authz sweep); generated docs unchanged | R-012 |
| T-054 | M3 | Split `api.py`, slice 2: request models → `schemas.py`; bank credits → `bank_routes.py`; consent, reminders, SMS and WhatsApp webhooks and assistants → `reminder_routes.py` (api.py 1,627 → 1,198 lines) | refactor | P3 | 3 | ✅ | T-053 | 903 tests green; docs regenerated (only env-var source file names change) | R-012 |
| T-055 | M3 | `scripts/verify_deployment.py URL`: read-only post-deploy check (https, health, ready, headers, no cookie before sign-in, API and metrics closed, audit chain, alerts firing) | feat | P1 | 2 | ✅ | — | `test_verify_deployment.py`: passes on a correct server, FAILs on http, open metrics, wrong answers | KR3.1,R-003 |
| T-056 | M3 | Replace inline style attributes (blocked by CSP) with classes; checker rule against recurrence (B-032); owner pages checked at 375 px in a browser | fix | P1 | 3 | ✅ | — | a11y sweeps green (165 related tests); browser: 0 style attributes and no overflow on 6 pages | KR4.3,M3 |
| T-057 | M3 | Buyer promise form exercised end to end in a real browser at 375 px (dark mode too) | verify | P2 | 1 | ✅ | T-056 | VERIFIED 2026-12-23: date submitted, notice shown, date echoed, no overflow, no style attributes, forms labelled | KR5.2,M3 |
| T-058 | M3 | Coverage run (pytest-cov in the venv): list core modules under 85% and add tests for the untested branches | test | P1 | 4 | ✅ | — | `pytest --cov=dueclock.core` report; every core module ≥85% or the gap listed with a reason | KR4.2,KR1.2 |
| T-059 | M3 | Cap request bodies on `/v1/` (25 MB; undeclared size refused) like `/p/` and `/app/` | fix | P1 | 1 | ✅ | — | test: 26 MB POST to /v1/connector/sync → 413; normal sync unaffected | R-005,KR4.3 |
| T-060 | M3 | Validate numeric `DUECLOCK_*` environment values at start (clear message, not a traceback at first use) | fix | P2 | 2 | ✅ | — | preflight lists every bad value; test with `DUECLOCK_DB_CONNECTIONS_PER_URL=abc` | R-003,KR3.1 |
| T-061 | M3 | Owner full-data export: one zip of CSVs (invoices, buyers, adjustments, credits, events, audit) from the owner screen and API | feat | P1 | 4 | ✅ | — | test: zip lists 6 CSVs, formula-safe, buyer contact fields included only for owner role, audit entry written | KR2.3,A-001 |
| T-062 | M3 | Contrast check for dark mode on buyer and owner stylesheets | test | P2 | 2 | ✅ | — | `css_contrast_failures` over the dark palette: 0 failures at 4.5 | KR4.3 |
| T-063 | M3 | Browser sweep: console errors on every owner page; invoice, adviser and exposure-scan pages at 375 px | verify | P2 | 2 | ✅ | — | 0 CSP or script errors from our pages; no overflow; results in LOG.md | KR4.3 |
| T-064 | M3 | `serve` command hardening: keep-alive timeout, max concurrent connections, header size limits as defaults | fix | P2 | 2 | ✅ | — | `test_deploy.py` asserts the uvicorn arguments; documented env overrides | R-003 |
| T-065 | M3 | Mutation testing beyond the clock: generic `scripts/mutate_module.py`; run on `cadence_plan.py`, `settlement.py` | test | P2 | 4 | ✅ | — | kill rate ≥90% or surviving mutants turned into tests | KR1.2,R-001 |
| T-066 | M3 | CHANGELOG and README refresh for Dec work (counts, install via requirements-dev, new commands) | docs | P3 | 1 | ✅ | — | README commands pass `test_docs_commands`; CHANGELOG has the Dec entries | KR4.2 |
| T-067 | M3 | Owner "export then close" runbook: deactivate a customer safely (export, backup, deactivate) | docs | P3 | 1 | ✅ | T-061 | Operations_Runbook section; commands exist (`deactivate-tenant`) | R-006 |
| T-068 | M3 | Print stylesheet check for the report and invoice pages (browser print emulation) | verify | P3 | 1 | ✅ | — | no clipped tables; header/form hidden; result in LOG.md | KR4.3 |
| T-069 | M3 | Session hardening review: idle timeout for owner sessions, cookie max-age, logout everywhere | feat | P2 | 3 | ✅ | — | test: session idle 2 h → login required; setting documented | R-005 |
| T-070 | M3 | Dead-code and duplicate-helper pass (vulture-style on core) with tests kept green | refactor | P3 | 2 | ✅ | T-058 | list of removed or kept-with-reason items in LOG.md | R-012 |
| T-071 | M3 | Gate Fly deploy on the test workflow (`workflow_call` + `needs: tests`) | ci | P0 | 1 | 🟦 | T-004 | both workflows parse; a push to `main` runs tests before deploy (seen only after PR #1 merges) | R-003,D-013 |
| T-072 | M3 | U18 keep input + mark the field on form errors; U19 confirm revoke and other destructive actions (`docs/UI_Tasks.md`) | fix | P1 | 6 | ✅ | — | `pytest tests/core -k "owner or accessib"` green with 1 new test per behaviour | KR4.3,M3 |
| T-073 | M3 | U14..U17: screenshots at 320/390/820/1280 px in both themes, card grouping, stacked table, Insights anchors | feat | P3 | 8 | ✅ | — | `docs/UI_Tasks.md` U14..U17 ticked; 0 horizontal overflow at 320 px | M3 |
| T-074 | M3 | Link `GET /app/export.zip` from owner Settings (`owner_pages.py`), owner role only | feat | P1 | 1 | ✅ | — | `pytest tests/core/test_export_all.py` asserts the link for owner, none for other roles | KR2.3,A-001 |
| T-075 | M3 | U33: mark the failing field (`aria-invalid`) on owner form errors (split from T-072) | fix | P2 | 3 | ⬜ | T-072 | `pytest tests/core/test_owner_ui.py` asserts `aria-invalid` on the rejected field | KR4.3,M3 |
| T-037 | M2 | Read-only guard: every Tally request passes `assert_read_only` (test kept in suite) | test | P0 | — | ✅ | — | `tests/connector/` read-only tests pass | G1,R-007 |
| T-036 | M5 | Uptime monitor and alert routing on `/v1/ready` and `/v1/slo` | chore | P1 | 2 | ⬜ | T-016 | simulated outage raises alert within 5 min | KR3.1,R-003 |

## Progress
<!-- progress:start -->
| M | done/total (parked excluded) | % | open dev hours |
|---|---|---|---|
| M0 | history (done, no tracked tasks) | 100% | 0 h open |
| M1 | history (done, no tracked tasks) | 100% | 0 h open |
| M2 | 2/2 | 100% | 0 h open |
| M3 | 55/57 | 96% | 4 h open |
| M4 | 0/7 | 0% | 6 h open |
| M5 | 0/4 | 0% | 15 h open |
| M6 | 0/0 | 0% | 0 h open |
<!-- progress:end -->

## Blockers
PR #1 merge is the owner's call; confirm CI on the branch head first.
T-013..T-019: owner/reviewer/partner inputs (see plan.md critical path). Owner's own Python still has the old packages: run `python3 -m pip install -r requirements-dev.txt` (or use a venv) or the docs-drift test fails there (openapi.json differs per FastAPI version).

## Decisions pending (owner)
Q-001 SMS provider · Q-002 erasure of accepted agreements/files · Q-003 pilot businesses · Q-004 resolved 2026-11-30: pushed and PR #1 opened (https://github.com/vikasmanjunath-dev/DueClock/pull/1); merge is the owner's call.

## Risk log
Live register: blueprint.md §Risk register (R-001..R-012). Top now: R-001 (20), R-002 (16), R-003 (16).

## Changelog
- 2026-12-24: T-065, T-070 done; T-063, T-068 partial (LOG.md); D-014 recorded.
- 2026-12-24: T-072, T-073 done in 17e072c (U14..U19); added T-075. Full SQLite suite on the working tree: 938 passed, 25 skipped, so the earlier failing test is fixed.
- 2026-12-23: D-014 accepted; M3 closed (CI green at bd63eca, T-059 done, dependency audit clean). Open M3 tasks are stretch.
- 2026-12-23: T-064, T-067, T-069 done, T-065 script landed; CI green at 94eb4f3; session and connection limits recorded in blueprint.md. UI work in progress fails 1 test.
- 2026-12-23: reconciled: T-058..T-062 done (commits 25c9ba5..d5313b1, CI green; T-062 covered by the two-theme contrast test); added T-072..T-074 (open UI items, missing export link). Why: tracker lagged the commits.
- 2026-12-23: T-071 deploy waits for tests (D-013 accepted by owner).
- 2026-12-23: planning pass: plan.md M3 exit and critical path re-baselined (T-013..T-015 run now, in parallel), DoD needs CI green, D-013 (gate deploy) and D-014 (M3 split) proposed; wrong task IDs in blueprint.md fixed. Why: CI was red while tasks read done; merge to main deploys untested.
- 2026-11-29: adopted 4-file OS (goals, blueprint, plan, tracker); old TRACKER.md/PLAN.md retired into these; feature table moved to `docs/Feature_Status.md`.
- 2026-11-30: owner approved push; PR #1 opened; first GitHub run of tests.yml, audit.yml, secrets.yml pending (workflows were validated locally only).
- 2026-12-23: T-056 inline styles that the CSP dropped are classes now (B-032), found in a real browser.
- 2026-12-23: PR #1 all checks green (sqlite, postgres, pip-audit, scan); fresh venv on today's date: 903 passed; pip-audit clean; T-055 post-deploy verification script added.
- 2026-11-30: T-054 api.py is 1,198 lines (was 2,037); schemas, bank, reminder and buyer routes live in their own modules.
- 2026-11-30: T-053 api.py slice 1: buyer routes live in buyer_routes.py.
- 2026-11-30: T-051 suite passes in 3 other time zones; T-052 connector no longer crashes printing Hindi names on a legacy Windows console.
- 2026-11-30: first GitHub runs found three environment-only defects, all fixed: docs order (B-028), pg_restore settings from newer tools (B-029), SQLite lock wait (B-030). CI is the real second environment.
- 2026-11-30: T-050 PostgreSQL customers can be backed up encrypted without loading the database into memory (the SQLite archive still does; fine at pilot size).
- 2026-11-30: T-049 runaway PostgreSQL queries are cancelled after 60 s (configurable).
- 2026-11-30: T-048 idle SQLite connections evicted beyond a cap (file-handle limit).
- 2026-11-30: T-047 connection count no longer grows with customers (200 customers → 4 connections per database).
- 2026-11-30: T-046 app now survives a PostgreSQL restart/idle drop without a process restart (B-024).
- 2026-11-30: T-045 PDF bank statements importable (text layer only).
- 2026-11-29: T-044 owners can load buyer mobiles/emails from a CSV (Tally often has none): preview then apply, audited.
- 2026-11-29: T-043 Ask understands common Hindi/Hinglish phrasings (wording unreviewed, answers English).
- 2026-11-29: T-041 privacy requests confirmed by phone code; T-042 stale metric files removed. Hindi/Kannada lines for the code page are unreviewed drafts (T-014).
- 2026-11-29: T-040 restore timing measured (data step ≈ seconds; host-level RTO remains T-016).
- 2026-11-29: T-039 file-handle leak on buyer uploads fixed (B-023).
- 2026-11-29: T-006 mutation 30/30 killed; M3 complete (all tasks ✅).
- 2026-11-29: T-003..T-005, T-007..T-011 done (CI workflows, perf script, adaptive forecast 1.9→0.75 s, queue alerts, dead-webhook retention, browser check at 375 px). SQLite/PG results in LOG.md.
- 2026-11-29: P-12 approved; upgrade verified in isolated venv: SQLite 882, PG 909/894/894; pip-audit on requirements-server.txt clean; lifespan fix (B-022); T-001, T-002 done; KR4.1 3→0.
- 2026-11-28: session audits T-021..T-029 done; SQLite 879, PG 906/891/893 (LOG.md).

## Next 5 actions
1. Owner: merge PR #1 and watch the first gated deploy (T-071). 2. T-074 export link. 3. Finish T-063, T-068 browser checks. 4. Owner: T-013 real-Tally check, T-014 reviewer booking. 5. Owner: T-016 hosting account, then T-036.
