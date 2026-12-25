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
| T-141 | M3 | Static asset routes ignore the query string (B-044) | fix | P0 | 2 | ✅ | — | `pytest tests/core/test_hostile_get.py` | R-005,KR4.3 |
| T-142 | M3 | Every `/v1` route refuses a request with no key | test | P0 | 2 | ✅ | — | `tests/core/test_sweeps.py`: status in 401/403/404 for each, exceptions listed with reason | KR4.3 |
| T-143 | M3 | Cross-tenant sweep: tenant B's key on tenant A's ids | test | P0 | 3 | ✅ | — | sweeps test: no 2xx carrying A's data on any route | KR4.3,D-004 |
| T-144 | M3 | Every owner POST without CSRF token changes nothing | test | P0 | 2 | ✅ | — | sweeps test: 4xx/303 for each, audit count unchanged | KR4.3,D-005 |
| T-145 | M3 | Security headers on every GET response | test | P1 | 2 | ✅ | — | sweeps test: CSP, nosniff, frame and referrer headers present | KR4.3 |
| T-146 | M3 | Authenticated responses carry `Cache-Control: no-store` | test | P1 | 2 | ✅ | — | sweeps test over `/app` and `/v1` GETs; static assets listed | KR4.3,R-006 |
| T-147 | M3 | Buyer error pages use the Indian calendar, not `date.today()` (`buyer_page.py`) | fix | P1 | 1 | ✅ | — | test with a clock at 20:00 UTC on 31 March | KR1.2,D-006 |
| T-148 | M3 | Lint test: no naive `date.today()`/`datetime.now()` in `dueclock/core` | test | P1 | 2 | ✅ | — | AST test with an allow list | KR1.2,D-006 |
| T-149 | M3 | Mutation run: `matching.py` | test | P1 | 3 | ⬜ | — | `python3 scripts/mutate_module.py` kill rate ≥90% | KR1.2 |
| T-150 | M3 | Mutation run: `reconcile.py` | test | P1 | 3 | ⬜ | — | kill rate ≥90% | KR1.2,KR3.3 |
| T-151 | M3 | Mutation run: `upi.py` | test | P2 | 2 | ✅ | — | kill rate ≥90% | KR1.2,A-009 |
| T-152 | M3 | Mutation run: `limits.py` and `validate.py` | test | P2 | 2 | ⬜ | — | kill rate ≥90% | KR4.3 |
| T-153 | M3 | Mutation run: `rbac.py` | test | P1 | 2 | ✅ | — | kill rate 100% | KR4.3 |
| T-154 | M3 | Mutation run: `tokens.py` | test | P1 | 2 | ✅ | — | kill rate 100% | KR4.3 |
| T-155 | M3 | Mutation run: `csvsafe.py` | test | P2 | 2 | ✅ | — | kill rate 100% | KR4.3 |
| T-156 | M3 | Mutation run: `redact.py` | test | P2 | 2 | ⬜ | — | kill rate ≥90% | R-006 |
| T-157 | M3 | Mutation run: `messaging.py` and `channels.py` | test | P2 | 3 | ⬜ | — | kill rate ≥90% | KR5.1 |
| T-158 | M3 | Mutation run: `promises.py` and `disputes.py` | test | P2 | 3 | ⬜ | — | kill rate ≥90% | M3 |
| T-159 | M3 | Property test: interest never decreases as days pass | test | P1 | 2 | ✅ | — | Hypothesis, 2000 cases, rate constant | KR1.2,R-001 |
| T-160 | M3 | Property test: a part payment never increases what is owed | test | P1 | 2 | ✅ | — | Hypothesis over amounts and dates | KR1.2,R-001 |
| T-161 | M3 | Property test: settlement waiver 100% leaves principal only | test | P2 | 2 | ✅ | — | Hypothesis | KR1.2 |
| T-162 | M3 | Property test: ingest twice is a no-op for random records | test | P2 | 2 | ✅ | — | Hypothesis: second run all unchanged | D-002 |
| T-163 | M3 | Property test: paise conversion round-trips up to the amount limit | test | P2 | 2 | ✅ | — | Hypothesis to 1e11 rupees | KR1.2 |
| T-164 | M3 | Webhook SSRF cases: IPv6-mapped, decimal IP, userinfo, redirect | test | P1 | 3 | ✅ | — | each refused at create and at send | KR4.3 |
| T-165 | M3 | Signed link tampering: flip each character of a token | test | P1 | 2 | ✅ | — | all answer not-found, none 500 | KR4.3 |
| T-166 | M3 | Session cookie tampering and expiry | test | P1 | 2 | ✅ | — | altered, truncated, expired cookie → sign-in page | KR4.3 |
| T-167 | M3 | Idempotency-Key replayed concurrently | test | P2 | 3 | ✅ | — | 20 threads, one effect | KR3.3,D-003 |
| T-168 | M3 | Reminder claim under 20 threads sends once | test | P1 | 3 | ✅ | — | test with mock sender on SQLite and PG | KR3.3,D-003 |
| T-169 | M3 | Evidence upload magic-byte mismatches | test | P2 | 2 | ✅ | — | each type with wrong bytes refused | KR4.3 |
| T-170 | M3 | Bank import hostile files (huge line, NUL, BOM, UTF-16) | test | P2 | 2 | ✅ | — | no 500, clear message | KR4.3 |
| T-171 | M3 | PDF statement parser on broken PDFs | test | P2 | 2 | ✅ | — | 10 corrupted inputs → 400 | KR4.3 |
| T-172 | M3 | Tally XML parser on truncated replies | test | P2 | 2 | ✅ | — | every prefix of a fixture raises the typed error | KR2.1,R-002 |
| T-173 | M3 | Connector queue survives a kill between send and ack | test | P2 | 3 | ✅ | — | test replays without duplicate | D-002,KR2.1 |
| T-174 | M3 | Connector retries with backoff when the server is down | test | P2 | 2 | ✅ | — | fake server: bounded attempts | KR2.1 |
| T-175 | M3 | Python SDK client against the in-process app | test | P2 | 3 | ✅ | — | each public method has one passing call | KR2.1,D-012 |
| T-176 | M3 | JS SDK smoke test under node in CI | test | P3 | 3 | ✅ | — | `node --test` calls 3 routes on a mock | D-012 |
| T-177 | M3 | `openapi.json` routes all appear in `docs/API_Reference.md` | test | P2 | 2 | ✅ | — | drift test | KR4.2 |
| T-178 | M3 | Every env var read in code is in `docs/CLI_and_Config.md` | test | P2 | 2 | ✅ | — | AST test | KR4.2 |
| T-179 | M3 | Every audit action name is listed in the runbook | test | P2 | 2 | ✅ | — | AST test | G4 |
| T-180 | M3 | Audit chain verifies after the whole suite's main flow | test | P1 | 2 | ✅ | — | flow test ends with `/v1/audit/verify` ok | G4 |
| T-181 | M3 | Migrations open an older database fixture | test | P2 | 2 | ✅ | — | fixture DB from tag opens, verify passes | KR3.2 |
| T-182 | M3 | Backup round trip includes every table | test | P1 | 3 | ✅ | — | test enumerates tables from the schema | KR3.2,R-003 |
| T-183 | M3 | Erasure sweep covers tables added since T-027 | test | P1 | 3 | ✅ | — | test fails if a new buyer column is not classified | D-007 |
| T-184 | M3 | Full export covers every buyer-facing table or names why not | test | P2 | 3 | ✅ | — | test over schema | D-007 |
| T-185 | M3 | `scripts/scan_secrets.py --history` scans git history | feat | P2 | 3 | ✅ | — | planted secret in a temp repo is found | KR4.3 |
| T-186 | M3 | CI job proves the secret scanner can fail | ci | P1 | 1 | ✅ | — | planted case in a temp dir exits 1 | KR4.3 |
| T-187 | M3 | CI runs `scripts/check_os_files.py` self-test with a planted error | ci | P2 | 2 | ✅ | — | exit 1 observed | KR4.2 |
| T-188 | M3 | Cache pip in the test workflow | ci | P2 | 1 | ✅ | — | run time recorded before and after | KR4.2 |
| T-189 | M3 | Coverage report job with a floor of 85% | ci | P2 | 2 | ⬜ | — | workflow fails below floor | KR4.2 |
| T-190 | M3 | Docker image runs `preflight` in CI build | fix | P2 | 2 | ✅ | — | `docker build` job green | R-003 |
| T-191 | M3 | `/v1/ready` reports scheduler staleness in the body | feat | P2 | 3 | ✅ | — | test stale and fresh | KR3.1 |
| T-192 | M3 | Slow-request log above 1 s without query values | feat | P2 | 3 | ✅ | — | test with a slow route | G5 |
| T-193 | M3 | Page timings at 5,000 invoices stay inside G5 | test | P2 | 3 | ⬜ | — | `perf_check.py 5000` recorded in LOG.md | G5,R-011 |
| T-194 | M3 | Scheduler pass at 1,000 tenants re-measured | test | P2 | 3 | ⬜ | — | `load_test.py` ≤600 s recorded | KR3.1 |
| T-195 | M3 | Split `owner_ui.py` into route modules | refactor | P3 | 6 | ⬜ | — | a11y and authz sweeps green | R-012 |
| T-196 | M3 | Runbook: rotate the token secret and API keys | docs | P2 | 2 | ✅ | — | commands run in `test_docs_commands` | R-005 |
| T-197 | M3 | Runbook: PostgreSQL restore on a new host | docs | P2 | 2 | ✅ | — | commands exist and are tested | KR3.2 |
| T-198 | M3 | Security.md: threat notes for the service worker and static assets | docs | P3 | 2 | ✅ | — | mentions B-040 rule | R-005 |
| T-199 | M3 | `store.py` silent `except: pass` paths log once (line 279) and scheduler (194) | fix | P3 | 1 | ✅ | — | test captures the log line | R-003 |
| T-037 | M2 | Read-only guard: every Tally request passes `assert_read_only` (test kept in suite) | test | P0 | — | ✅ | — | `tests/connector/` read-only tests pass | G1,R-007 |
| T-036 | M5 | Uptime monitor and alert routing on `/v1/ready` and `/v1/slo` | chore | P1 | 2 | ⬜ | T-016 | simulated outage raises alert within 5 min | KR3.1,R-003 |
| T-076 | M3 | Fuzz every `/v1` POST/PUT JSON string field from the OpenAPI schema with NUL, 10k-char and Unicode values | test | P1 | 3 | ✅ | — | `pytest tests/core/test_fuzz_openapi.py`: 0 responses ≥500 on SQLite and the 3 PG passes | KR4.3,R-002 |
| T-077 | M3 | Fuzz public buyer-page POSTs (promise, dispute, terms, privacy) with NUL, huge numbers and bad dates on PG | test | P1 | 2 | ⬜ | — | `bash scripts/test_postgres.sh tests/core/test_fuzz_public.py` 3 passes, 0 failed | KR4.3 |
| T-078 | M3 | Audit SQL for SQLite-vs-PG differences (LIKE case, ORDER BY collation, boolean/int, NULL ordering) with mixed-case/Unicode names | test | P1 | 4 | ⬜ | — | `tests/core/test_sql_portability.py` green on SQLite and 3 PG passes; findings in BUGS.md | KR4.2,R-002 |
| T-079 | M3 | Fuzz every GET query parameter (negative/huge `limit`, bad enums, repeated params) on `/v1` and `/app` | test | P1 | 3 | ✅ | — | `pytest tests/core/test_fuzz_query.py`: 0 responses ≥500 | KR4.3 |
| T-080 | M3 | Clock and forecast with extreme dates (year 1, 9999, leap days, 29 Feb due dates): no OverflowError | test | P1 | 2 | ✅ | — | `pytest tests/core/test_extreme_dates.py` green; property test 500 cases | KR1.2,R-001 |
| T-081 | M3 | Sync field-length limits: invoice_number/buyer_name up to 10,000 chars refused or stored without index errors on PG | fix | P1 | 3 | ⬜ | — | `bash scripts/test_postgres.sh tests/core/test_sync_lengths.py` 3 passes | KR4.3,R-002 |
| T-082 | M3 | Unicode normalisation of buyer names (NFC/NFKC, zero-width, Devanagari/Kannada joiners) for de-duplication | fix | P2 | 3 | ⬜ | — | `tests/core/test_buyer_names.py`: 12 name pairs that look equal map to one buyer | R-002 |
| T-083 | M3 | Timestamp audit: stored UTC, shown IST; boundary cases at 23:30 UTC and 18:30 UTC on owner and buyer pages | test | P2 | 2 | ⬜ | — | `pytest tests/core/test_time_display.py` green under 3 TZ env values | KR4.3 |
| T-084 | M3 | Refuse JSON bodies nested deeper than 64 levels with 422, not RecursionError | fix | P1 | 2 | ⬜ | — | `pytest tests/core/test_json_depth.py`: depth 10,000 body → 422 on 5 routes | KR4.3 |
| T-085 | M3 | Integer paise audit: every money column write goes through `to_paise`; grep test fails on a raw float insert | test | P2 | 2 | ⬜ | — | `pytest tests/core/test_money_writes.py` green | KR1.2 |
| T-086 | M3 | Cookie flag matrix: every `set_cookie` call is HttpOnly + SameSite and Secure on https (AST test) | test | P1 | 2 | ✅ | — | `pytest tests/core/test_cookie_flags.py` green; fails when a flag is dropped (mutant) | KR4.3,R-005 |
| T-087 | M3 | CSRF sweep: every owner POST without or with a wrong token returns 403 and changes nothing | test | P0 | 3 | ✅ | — | `pytest tests/core/test_csrf_sweep.py`: all POST routes checked; DB row counts unchanged | KR4.3 |
| T-088 | M3 | Open-redirect audit of login, flash and back redirects (`//evil`, `http:`, backslash forms) | test | P1 | 2 | ✅ | — | `pytest tests/core/test_open_redirect.py`: 0 off-site Locations from 30 payloads | KR4.3 |
| T-089 | M3 | Forwarded-header spoofing: `X-Forwarded-For/Host/Proto` ignored unless proxy trust is set; rate limits not bypassable | test | P1 | 3 | ✅ | — | `pytest tests/core/test_forwarded_headers.py` green | KR4.3,R-003 |
| T-090 | M3 | API keys: 46-char random, stored only as hashes, a one-character change is refused (the API limiter is per key; guessing is infeasible) | test | P1 | 3 | ✅ | — | `pytest tests/core/test_key_guessing.py`: 61st bad key in a minute → 429; `hmac.compare_digest` used (AST) | KR4.3 |
| T-091 | M3 | Owner/adviser login throttle: lockout after N bad passwords, resets, same message for unknown email | test | P1 | 2 | ✅ | — | `pytest tests/core/test_login_throttle.py` green | KR4.3 |
| T-092 | M3 | Password policy and hash cost: length ≥10, common-password list, hash parameters asserted | test | P2 | 2 | ⬜ | — | `pytest tests/core/test_password_policy.py` green | KR4.3 |
| T-093 | M3 | Buyer link forging matrix: tampered, expired, revoked, other-tenant, truncated tokens all give the same 404 | test | P0 | 2 | ✅ | — | `pytest tests/core/test_link_matrix.py`: 12 variants, identical body and status | KR4.3,G2 |
| T-094 | M3 | Tenant isolation sweep: with two tenants, every GET route given the other tenant's ids returns 404/403, never data | test | P0 | 4 | ✅ | — | `pytest tests/core/test_tenant_isolation_sweep.py` covers every `/v1` and `/app` route with an id parameter | KR4.3,R-001 |
| T-095 | M3 | Secrets-in-logs sweep: run 10 flows, capture all log output, assert no API key, token, mobile or email | test | P1 | 3 | ⬜ | — | `pytest tests/core/test_log_secrets.py` green | KR4.3 |
| T-096 | M3 | HTTP verb sweep: HEAD/OPTIONS/TRACE/PUT on every route gives 2xx/4xx, never 5xx | test | P2 | 2 | ⬜ | — | `pytest tests/core/test_verb_sweep.py` green | KR4.3 |
| T-097 | M3 | CORS audit: no wildcard with credentials; preflight answers asserted for `/v1` and none for `/app` | test | P2 | 2 | ⬜ | — | `pytest tests/core/test_cors.py` green | KR4.3 |
| T-098 | M3 | Content-type confusion: JSON routes given form/multipart/XML bodies return 4xx | test | P2 | 2 | ⬜ | — | `pytest tests/core/test_content_types.py` green | KR4.3 |
| T-099 | M3 | `docs/Security.md`: threat model, trust boundaries and the test that backs each control | docs | P2 | 3 | ⬜ | — | every control row names an existing test file (checked by `tests/core/test_security_doc.py`) | R-005,KR4.3 |
| T-100 | M3 | API-level chaos: database connection killed mid-request returns 503 and the next request succeeds (SQLite and PG) | test | P1 | 4 | ⬜ | — | `tests/core/test_chaos_db.py` green on SQLite and PG pass 1 | KR3.1,R-003 |
| T-101 | M3 | Scheduler lease takeover: worker killed mid-pass, second worker takes over after lease expiry, no double send | test | P0 | 3 | ✅ | — | `pytest tests/core/test_lease_takeover.py` green; `reminder_events` unique per step | KR3.3,G2 |
| T-102 | M3 | Webhook retry/backoff schedule asserted with a fake clock (attempt times, dead-letter after N) | test | P2 | 2 | ⬜ | — | `pytest tests/core/test_webhook_backoff.py` green | KR3.1 |
| T-103 | M3 | Large-sync budget: 5,000 records sync in ≤30 s and ≤300 MB peak on SQLite (`scripts/perf_check.py`) | test | P2 | 2 | ⬜ | — | `python3 scripts/perf_check.py --records 5000` prints PASS | A-007,R-011 |
| T-104 | M3 | Concurrent syncs for one tenant from 4 threads: no duplicates, no deadlock, final counts exact | test | P1 | 3 | ✅ | — | `pytest tests/core/test_concurrent_sync.py` green on SQLite and PG | KR3.3,KR4.3 |
| T-105 | M3 | Two reminder runs at once across 3 tenants: zero double sends (property test, 200 seeds) | test | P0 | 3 | ✅ | — | `pytest tests/core/test_double_send_property.py` green | KR3.3,G2 |
| T-106 | M3 | Backup/restore round trip: restore a backup then the full export zip equals the pre-backup export | test | P1 | 3 | ⬜ | — | `pytest tests/core/test_backup_export_roundtrip.py` green | KR3.2 |
| T-107 | M3 | Read-only or full data directory at start: preflight reports a clear failure, no traceback | fix | P2 | 2 | ⬜ | — | `pytest tests/core/test_data_dir_failures.py` green | KR3.1 |
| T-108 | M3 | SIGTERM during a reminder pass: the pass finishes the current buyer, releases the lease, exit code 0 | test | P1 | 3 | ⬜ | — | `pytest tests/core/test_worker_sigterm.py` green (subprocess test) | KR3.3,KR3.1 |
| T-109 | M3 | Architecture doc refresh: module map after the `api.py` split, `envcfg`, `export_all`, `limits` | docs | P3 | 2 | ⬜ | — | `docs/Architecture.md` names every `dueclock/core/*.py` module (checked by test) | R-012 |
| T-110 | M3 | Key-leak incident drill: runbook steps run against a sandbox tenant (create, contain, new key, audit) | test | P1 | 3 | ⬜ | — | `pytest tests/core/test_incident_drill.py` runs the runbook commands and checks results | R-005,KR4.3 |
| T-111 | M3 | Env-var drift test: every `DUECLOCK_*` name in code appears in `docs/CLI_and_Config.md` and `deploy/README_DEPLOY.md` | test | P2 | 2 | ⬜ | — | `pytest tests/core/test_env_docs.py` green | KR4.2 |
| T-112 | M3 | Preflight sanity ranges: warn on idle minutes >720, connections >5,000, statement timeout <1,000 ms | feat | P3 | 2 | ⬜ | — | `pytest tests/core/test_deploy.py -k ranges` green | KR3.1 |
| T-113 | M3 | Expose the build id (git sha) in `/v1/ready` so `verify_deployment.py` can compare with the pushed commit | feat | P2 | 2 | ⬜ | — | `pytest tests/core/test_ready_build.py` green; `scripts/verify_deployment.py` prints the id | KR3.1,R-003 |
| T-114 | M3 | Container: HEALTHCHECK using `worker --check` and `/v1/ready`; non-root user asserted | ci | P2 | 2 | ⬜ | — | `pytest tests/core/test_dockerfile.py` parses the Dockerfile and asserts USER and HEALTHCHECK | KR3.1 |
| T-115 | M3 | Actions pinned by commit SHA in all workflows, asserted by a test | ci | P2 | 2 | ⬜ | — | `pytest tests/core/test_workflow_pins.py` green | R-005 |
| T-116 | M3 | `.github/dependabot.yml` for pip and github-actions weekly | ci | P3 | 1 | ⬜ | — | YAML parses; ecosystems listed (test) | R-005,KR4.1 |
| T-117 | M3 | CHANGELOG check: dates ascend, no empty days, every entry ≤ 300 chars | test | P3 | 1 | ⬜ | — | `pytest tests/core/test_changelog.py` green | KR4.2 |
| T-118 | M3 | `check_os_files.py` also validates the LOG.md line format (date, text and result separated by bars) | test | P3 | 2 | ⬜ | — | `python3 scripts/check_os_files.py` fails on a malformed LOG.md line (test) | KR4.2 |
| T-119 | M3 | Request-id header on every response and in every log line of that request | feat | P1 | 3 | ⬜ | — | `pytest tests/core/test_request_id.py`: header present, inbound id echoed if valid, appears in log record | KR3.1,KR4.3 |
| T-120 | M3 | Optional JSON log lines (`DUECLOCK_LOG_JSON=1`) with level, time, request id, route, status, ms | feat | P2 | 3 | ⬜ | — | `pytest tests/core/test_json_logs.py` parses 10 lines as JSON | KR3.1 |
| T-121 | M3 | Rate-limit headers (`X-RateLimit-Limit/Remaining/Reset`) on `/v1` responses | feat | P3 | 2 | ⬜ | — | `pytest tests/core/test_rate_headers.py` green | KR3.1 |
| T-122 | M3 | Pagination for `/v1/invoices` and `/v1/credits` (`limit`, `cursor`) with stable order | feat | P1 | 5 | ⬜ | — | `pytest tests/core/test_pagination.py`: 5,000 rows read in pages of 200 with no gaps or repeats; docs regenerated | A-007,R-011 |
| T-123 | M3 | ETag/If-None-Match on `/v1/invoices` and `/v1/invoices/{id}` (304 when unchanged) | feat | P3 | 3 | ⬜ | — | `pytest tests/core/test_etag.py` green | R-011 |
| T-124 | M3 | OpenAPI examples for the 10 most used routes (sync, adjustments, settlement, credits import) | docs | P3 | 3 | ⬜ | — | `docs/openapi.json` has examples on 10 operations (test counts) | KR2.3 |
| T-125 | M3 | Webhook event catalogue generated into docs (event names, payload fields) with a drift test | docs | P3 | 3 | ⬜ | — | `pytest tests/core/test_event_catalogue.py` green | KR4.2 |
| T-126 | M3 | Metrics for exports, session expiries and refused amounts; alert rule for refused-amount spikes | feat | P3 | 3 | ⬜ | — | `pytest tests/core/test_metrics_new.py` green; `deploy/alerts.yml` regenerated | KR3.1 |
| T-127 | M3 | `noindex` and `no-store` on every `/app` page; `/robots.txt` disallows `/app` and `/p` | test | P2 | 2 | ⬜ | — | `pytest tests/core/test_noindex.py` green | KR4.3 |
| T-128 | M3 | i18n completeness: every English key exists in hi and kn tables or is listed as intentionally English | test | P2 | 2 | ⬜ | — | `pytest tests/core/test_i18n_complete.py` green | KR5.2,R-008 |
| T-129 | M3 | Long-word overflow check: Hindi/Kannada buyer page at 320 px with 60-character words, no horizontal scroll | test | P2 | 3 | ⬜ | — | `pytest tests/core/test_long_words.py` asserts `overflow-wrap` rules; browser check logged | KR5.2,KR4.3 |
| T-130 | M3 | Focus-visible and reduced-motion rules asserted in the shared stylesheet | test | P3 | 1 | ⬜ | — | `pytest tests/core/test_css_a11y_rules.py` green | KR4.3 |
| T-131 | M3 | Heading order and landmark check on every owner and buyer page (one h1, no skipped levels) | test | P2 | 3 | ⬜ | — | `pytest tests/core/test_headings.py` green on 20 pages | KR4.3 |
| T-132 | M3 | Form label audit: every input has a label or aria-label on every page | test | P2 | 2 | ⬜ | — | `pytest tests/core/test_labels.py` green | KR4.3 |
| T-133 | M3 | Field-level server errors: `aria-invalid` and message beside the field on the 6 most used owner forms (T-075 first slice) | feat | P2 | 5 | ⬜ | T-075 | `pytest tests/core/test_owner_ui.py -k invalid` green for 6 forms | KR4.3 |
| T-134 | M3 | Type-hint gate: `mypy --strict` on `clock.py`, `rules.py`, `adjustments.py`, `settlement.py` with 0 errors | ci | P3 | 4 | ⬜ | — | `python3 -m mypy --strict dueclock/core/clock.py …` prints 0 errors | KR1.2,R-001 |
| T-135 | M3 | Complexity report: list functions with cyclomatic complexity >15 in `dueclock/core` and split the worst 3 | refactor | P3 | 5 | ⬜ | — | `scripts/complexity.py` prints ≤0 functions >15 in the 3 files; tests green | R-012 |
| T-136 | M3 | Split `store.py` (≈2,000 lines) into modules by area behind the same `TenantStore` interface (first slice: privacy and disputes) | refactor | P3 | 8 | ⬜ | — | `pytest tests -q` green; `store.py` ≤1,700 lines | R-012 |
| T-137 | M3 | Test-time budget: mark the 20 slowest tests, report durations in CI, keep SQLite suite ≤10 min | ci | P3 | 3 | ⬜ | — | `pytest --durations=20` output stored in CI summary; suite wall time ≤10 min on CI | R-009 |
| T-138 | M3 | Flaky-test detector: run the suite twice with random order (`-p randomly`) in a weekly workflow | ci | P3 | 3 | ⬜ | — | workflow YAML parses; one local random-order run green | R-009,KR4.2 |
| T-139 | M3 | Mutation run on `adjustments.py` and `gstin.py` with `scripts/mutate_module.py` to ≥90% killed | test | P2 | 4 | ⬜ | — | `python3 scripts/mutate_module.py dueclock/core/adjustments.py` prints ≥90% | KR1.2,R-001 |
| T-140 | M3 | Mutation run on `rules.py` and `rates.py`, surviving mutants turned into tests | test | P2 | 4 | ⬜ | — | both modules ≥90% killed (output in LOG.md) | KR1.2,R-001 |

## Progress
<!-- progress:start -->
| M | done/total (parked excluded) | % | open dev hours |
|---|---|---|---|
| M0 | history (done, no tracked tasks) | 100% | 0 h open |
| M1 | history (done, no tracked tasks) | 100% | 0 h open |
| M2 | 2/2 | 100% | 0 h open |
| M3 | 118/181 | 65% | 175 h open |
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
- 2026-12-25: hostile-input probing fixed B-044..B-049 (static assets served query text, cached private responses, CGNAT webhook target, long CSV line, SDK and non-ASCII token crashes); added T-141..T-199.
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
