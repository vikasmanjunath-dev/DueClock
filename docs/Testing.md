# Testing

## Layers
| Layer | What | Where |
|---|---|---|
| Unit and API | Clock, rules, rulings, rates, matching, reminders, channels, certificates, evidence, audit, owner screens | `tests/core/`, `tests/connector/` |
| Decision table | Statutory due-date rules as a CSV a reviewer can read; one generated test per row | `tests/core/decision_table_due_days.csv`, `test_decision_table.py` |
| Independent model | A second calculator (exact fractions, day-by-day) compared with the engine on thousands of random invoices, with and without adjustments (Hypothesis) | `tests/core/xcheck.py`, `test_xcheck_property.py` |
| Mutation | 30 planted bugs in the clock and adjustment code must all be caught | `scripts/mutate_clock.py` (about 4 minutes; last run 30 of 30 killed) |
| Benchmark | Labelled synthetic bank credits: at least 90% correct, zero wrong auto-confirms, over 5 seeds | `tests/core/matching_bench.py`, `test_matching_benchmark.py` |
| Real-system fixtures | Captures from TallyPrime 7.2 replayed by the parser | `tests/fixtures/tally/real_*.xml` |
| Database matrix | The whole suite on real PostgreSQL in three modes: one database per tenant; all tenants in one schema; plus the control plane in PostgreSQL | `scripts/test_postgres.sh` |
| Production smoke | Boot from a clean virtualenv in production mode against PostgreSQL | `scripts/smoke_production.sh` |
| Accessibility | Automated WCAG checks over every page a person sees, plus contrast of every stylesheet colour and page-weight and compression limits | `dueclock/core/a11y.py`, `test_accessibility.py` |
| Fault drills | Injected failures make each SLO alert fire and clear | `test_observability.py` |
| Contract | The connector SDK's rules agree with the server's validation | `test_connector_sdk.py` |
| Docs in step | Rules index, alert rules and API reference are generated; tests fail when stale | `test_terms_digest_explain.py`, `test_observability.py` |
| Secrets | Scanner with a planted-secret test | `scripts/scan_secrets.py`, `tests/core/test_key_scopes.py` |
| Authorization | Every owner-screen route is called as viewer, accountant, manager and owner; a 403 must appear exactly where the role rules forbid it | `test_authorization_sweep.py` |
| Hostile input | Hypothesis posts random and hostile text to every public buyer form, every owner form and every API write route: no answer may be a server error | `test_fuzz_public.py` |
| Concurrency | Eight simultaneous confirmations of one bank match record one payment; two people deciding one approval, one wins | `test_reconcile_api.py` |
| Money | Float interest agrees with exact decimal arithmetic to the paisa over random invoices; interest never falls as days or principal grow; 10,000 invoices add up | `test_money_precision.py` |
| Upgrade safety | Every late-added column is dropped and re-added on an old database by the migration | `test_migrations_flags.py` |
| Headers and limits | Baseline security headers on every response class, HSTS on https, body-size and per-address limits, generic error answers, Indian calendar date | `test_security_headers.py` |

## Commands
```bash
python3 -m pytest -q                          # SQLite
./scripts/test_postgres.sh                    # three PostgreSQL passes (starts a local PostgreSQL 16)
python3 scripts/mutate_clock.py               # mutation score; exit 1 below 90%
python3 scripts/scan_secrets.py
python3 scripts/make_docs.py                  # regenerate docs/API_Reference.md, Data_Model.md, CLI_and_Config.md
```

## Last full results (2026-11-28)
SQLite: 873 passed, 20 skipped (skips are the PostgreSQL-only tests). PostgreSQL: 900, 885, 885 passed. Mutation: 30 of 30 killed on 2026-11-19, not re-run since (run `scripts/mutate_clock.py` after any change to the clock). The full suites take about 2 minutes on SQLite and 8 on PostgreSQL on a plugged-in laptop.

## Not covered by tests
Live WhatsApp, SMS and SMTP providers; Meta payload shapes and error codes (written from documentation); the Windows installer, DPAPI and Task Scheduler on a clean PC (`packaging/windows/SMOKE_TEST.md` is the checklist); Docker build locally; `render.yaml` and the Vercel build; real bank statements and PDF statements; load and soak tests; other Tally releases; Hindi and Kannada wording (a review task, not a test).
Expected values in `tests/core/test_clock.py` and the decision table come from the rules as understood by the developer; they become authoritative only when a reviewer signs the pack.

## Adding a test for a new rule
Put the rule in the decision table first, add boundary cases to `test_clock_boundaries.py`, add a mutant to `scripts/mutate_clock.py` for the line that implements it, and run the mutation script.

## PostgreSQL on your own machine

The control-plane-in-PostgreSQL mode opens many connections. A default local server (100 connections) can stop with "too many clients already"; start it with `-c max_connections=600`. That message means the server limit, not a fault in the code.

