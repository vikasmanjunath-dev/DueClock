# LOG (append-only)

Format: date | what | test result | commit
2026-11-23 | OIDC sign-in, scheduled backups, Tally interest vouchers, document reading, buyer text size (F-046, F-050, F-042, F-036, F-055) | SQLite 805; PG 833/818/818 | baseline
2026-11-23 | Rule IDs in explanations, restore rehearsal, OTP for terms, adviser overdue CSV, GSTIN/PAN overlap checks, weekly report, PDF notices, dispute outcomes and timers (F-065, F-050, F-027, F-047, F-041, F-045, F-060, F-025) | SQLite 821; PG 848/833/833 | baseline
2026-11-23 | Buyer dispute status and files, dispute statistics, tally-check message (F-025, P-10) | SQLite 826; PG 853/838/838 | baseline
2026-11-24 | Scheduler worker, notice tone checks (F-051, F-035) | SQLite 829; PG 856/841/841 | baseline
2026-11-24 | Grievance contact, per-person digest (F-048, F-045) | SQLite 831; PG 858/843/843 | baseline
2026-11-24 | Combined metrics, Hindi/Kannada assistant replies (F-049, F-024) | SQLite 834; PG 861/846/846 | baseline
2026-11-24 | Benchmark differencing protection, privacy register (F-061, F-048) | SQLite 838; PG 865/850/850 | baseline
2026-11-24 | Ask follow-ups, adviser bulk pause (F-037, F-047) | SQLite 840; PG 867/852/852 | baseline
2026-11-24 | E-way bill PDF/text, seven industry presets (F-012, F-063) | SQLite 842; PG 869/854/854 | baseline
2026-11-28 | Loop files created (TRACKER, PLAN, LOG, BUGS), branch build/autonomous-loop, secret scan clean | n/a | see git log
2026-11-28 | Audit 1: public body-size limits (B-010) | SQLite 844 passed; PG 871/858/858 | next commit
2026-11-28 | Audit 2: accessibility checks over pages added since the first pass (disputed buyer page in 3 languages, insights, settings, team, privacy, ask, invoice, adviser clients with bulk form) | all pass, no defects found | next commit
2026-11-28 | F-040 column detection in SDK; F-056 keyboard checks in a11y.py; F-025 worklist mentions buyer files | SQLite 851 passed/20 skipped; PG 878/863/863 | committed
2026-11-28 | Refactor: six copies of the CSV formula guard replaced by csvsafe.cell (now also guards tab/CR starts) | SQLite 852 passed; PG with next batch | committed
2026-11-28 | Audit 3: scheduler/webhook error handling (B-011 fixed); provider clients all have timeouts, OIDC clients closed | SQLite 854 passed; PG 881/866/866 | committed
2026-11-28 | Audit 4: performance at 5,000 invoices: /app 0.4 s, worklist 0.24 s, invoices 0.21 s, ask 0.15 s, insights 1.9 s, report 2.0 s (forecast simulation dominates); linear growth, no change made | measured | n/a
2026-11-28 | Audit 5: security headers on every response class (B-012); cookies already HttpOnly, SameSite=Strict, Secure on https | SQLite 857 passed; PG 884/869/869 | committed
2026-11-28 | Audit 6: docs drift guard: test regenerates openapi/API/Data/CLI docs and alerts.yml and compares with committed files | SQLite 857 passed; PG 884/869/869 | committed
2026-11-28 | Audit 7: log redaction of personal data and link tokens (B-013); Audit 8: per-address limit on public POSTs (B-014); login limiter already per address | SQLite 859 passed; PG 886/871/871 | committed
2026-11-28 | Audit 9: backup/restore reviewed: existing tests already cover wrong key, damage, planted entries, drill; no change | n/a | n/a
2026-11-28 | Audit 10: migrations: every self-heal column dropped and re-added on an old database; Audit 11: fuzz of public forms (300), owner forms (250) and API write routes (400) with hostile input: no server errors found | SQLite 863 passed; PG 890/875/875 | committed
2026-11-28 | Audit 12: concurrency: approvals race reproduced and fixed (B-015); match confirm/unconfirm/reject and document decisions made claim-first (B-016) | SQLite 865 passed; PG 892/877/877 | committed
2026-11-28 | Audit 13: time zones: default today and terms agreement date moved to the Indian calendar (B-017, B-018) | SQLite 868 passed; PG 898/883/883 | committed
2026-11-28 | Audit 14: money precision (float interest vs exact Decimal, monotonic, 10,000-invoice sum) passes, no change; Audit 15: generic error handler with reference (B-019); empty-business sweep of every owner page passes | SQLite 873 passed; PG 900/885/885 (all three passes confirmed after the commit) | committed
2026-11-28 | Audit 16: dependencies: installed fastapi 0.115.0/starlette 0.38.6 are inside ranges with known advisories (from memory); upgrade blocked on permission to download (tracker P-12) | n/a | committed
2026-11-28 | Audit 17: docs drift: docs/Testing.md updated (counts, new test families); no other stale counts found in README/docs | n/a | committed
2026-11-28 | Audit 18: authorization sweep: every owner GET/POST route (60+) checked for four roles against rbac.allowed; no route bypasses the gate | 4 passed; full run with next batch | committed
2026-11-28 | Audit 19: erasure completeness sweep over every table (B-020 fixed; evidence files and accepted agreements kept by policy and now documented) | SQLite 879 passed; PG running at commit (result logged below when done) | committed
2026-11-28 | PG result for the previous commit: pass 1 full suite 905 passed + 1 failed (test helper called .decode on a memoryview, a test bug not a product bug); fixed; the erasure, authorization and privacy tests then passed in all three PG modes (16 each). Passes 2-3 of the full suite were stopped; a full three-pass PG run is due with the next batch | fix committed
2026-11-28 | Audit 20: docs commands: every `python -m` module and connector subcommand named in the guides exists (test added) | 2 passed | committed
2026-11-28 | Full PG run after the memoryview fix: pass 1 906 passed, 0 failed; passes 2-3 still running in the background at commit time (result to be appended)
2026-11-28 | Full PG run completed: 906 / 891 / 893 passed, 0 failed (pass 3 included the docs-commands test added mid-run) | confirmed | committed
2026-11-29 | Adopted 4-file planning OS (goals.md, blueprint.md, plan.md, tracker.md) + scripts/check_os_files.py gate (also a test); TRACKER.md/PLAN.md retired; feature table now docs/Feature_Status.md | check OK: 38 tasks, 14 KR, 12 R, 12 D | committed
2026-11-29 | P-12 approved; isolated venv upgrade (fastapi 0.165, starlette 1.10, cryptography 50.0.2, pypdf 7.2, httpx 0.29): first full run 880 passed + 1 expected docs-drift failure; Starlette 1.x removed add_event_handler -> lifespan wrapper in scheduler.attach (B-022); pins updated; pip-audit on requirements-server.txt: no known vulnerabilities | full re-run on upgraded stack in progress
2026-11-29 | T-003/T-004 CI workflows (audit.yml weekly pip-audit; tests.yml SQLite + 3 PG passes + secret scan + planning-file gate) parse as YAML; commands mirror scripts/test_postgres.sh | validated locally only (not run on GitHub)
2026-11-29 | T-005: measured `--durations`: slowest test 5.7 s, suite 106 s plugged in; no slow marker needed; earlier 30+ min runs were battery sleep, not the suite | evidence
2026-11-29 | T-010 retention of dead webhook rows >90 d; T-009 gauges dueclock_webhook_pending / dueclock_reminders_failed_24h + alerts WebhookBacklog, ReminderSendsFailing (alerts.yml regenerated); T-007 scripts/perf_check.py; T-008 adaptive forecast runs: insights 1.86 -> 0.75 s, report 2.03 -> 0.91 s at 5,000 invoices (G5 target 1.0 s met); forecast total moves <2% vs 400 runs
2026-11-29 | T-011 VERIFIED in the built-in browser at 375x812 against a live local server (new stack): buyer page en/hi/kn: scrollWidth == viewport (375), 0 overflowing elements, 16 keyboard-reachable controls, 0 unlabeled inputs; screenshot checked (amount, due date, tax note, UPI button readable)
2026-11-29 | batch T-003..T-005, T-007..T-011 verified on upgraded stack: SQLite 887 passed/20 skipped; PG 914/899/899; the docs-drift test now compares openapi.json only with the FastAPI release that wrote it (docs/openapi.version), so older installs do not fail | committed
2026-11-29 | T-006 mutation run on upgraded stack: score 100% (30/30 killed, 0 not applied) | evidence | committed
2026-11-29 | Audit: suite run with -W default on upgraded stack: only finding = unclosed upload files (B-023) fixed; SQLite run below | see next line
2026-11-29 | after B-023 fix: SQLite 887 passed (venv); PG unaffected (no DB code touched) | committed
2026-11-29 | T-040 restore timing: 20x1000 -> 11.9 MB data, 3.0 MB archive, backup 0.3 s; 100x2000 -> 86.9 MB, 27.5 MB archive, backup 1.8 s, verify 0.2 s, restore 0.3 s (local SQLite, new stack). Data step is not the RTO risk; provisioning/DNS/steps are (T-016) | committed
2026-11-29 | F-048 privacy requests: phone-code confirmation (privacy_requests.verified_last4/verified_at; /p/{token}/privacy/verify; owner page badge); F-049 stale metric snapshot cleanup | SQLite 891 passed; PG pass 1 918 passed (passes 2-3 running at commit; result to be appended) | committed
2026-11-29 | F-037 Ask: Hindi/Hinglish/Devanagari phrasings -> existing intents (questions.py _hinglish) | targeted 5 passed; full SQLite run in progress at commit; PG 918/903/903 confirmed for the previous commit | committed
2026-11-29 | PG for commit 8bf9cc6 (privacy code, metrics cleanup): 918 / 903 / 903 passed, 0 failed
2026-11-29 | T-044 contacts import (contacts_import.py, store.list_buyer_contacts/set_buyer_contact_fields, API + /app/contacts) | targeted 24 passed (authz sweep over the new routes, fuzz, a11y, docs drift, planning gate); full SQLite + PG running at commit, results appended below | committed
2026-11-29 | Full results for commit e750b02 (contacts import) and the Ask/privacy/metrics commits before it: SQLite 896 passed/20 skipped; PostgreSQL 923 / 908 / 908 passed, 0 failed
2026-11-30 | Pushed build/autonomous-loop; PR #1 opened against main; CI on GitHub: 1 passing, 4 pending at open time
2026-11-30 | T-045 PDF bank statement import (bank_import.parse_pdf_text/parse_pdf, API format=pdf, /app/credits/import-pdf) | targeted 16 passed; full runs green (below) | committed
2026-11-30 | T-045 full results: SQLite 898 passed/20 skipped; PG 925 / 910 / 910 passed | committed and pushed to PR #1
2026-11-30 | T-046 PG reconnect (store.Database._lost/_reconnect; execute, query, insert_unique): new PG-only test passes in 3 modes, fails on old code | full runs below | committed
2026-11-30 | T-046 results: SQLite 898 passed/21 skipped; PG 926 / 911 / 910 passed + 1 failure in pass 3 (test_ready_endpoint expected 503 after closing the control connection; with auto-reconnect the database is reachable, so the test now simulates a real outage and checks recovery); fixed test passes in all three PG modes | committed
2026-11-30 | T-047 bounded PG connections (ControlPlane._database_for, Database.close_idle) + docs regenerated (2 new env vars) | SQLite 899 passed/21 skipped; PG 927 / 912 / 912 passed (note: test_postgres.sh stops after a failing pass, so a failure in pass 1 hides passes 2-3) | committed and pushed
2026-11-30 | T-048 SQLite idle eviction (Database.close_idle for sqlite, lazy reopen) | SQLite 900 passed/21 skipped; PG 927 / 912 / 912 passed (new test skipped on PG modes) | committed and pushed
2026-11-30 | T-049 PG statement_timeout via SET LOCAL (store._prefix) | covered by the same full runs | committed and pushed
2026-11-30 | T-050 pgbackup.py + CLI pg-backup-*; docs regenerated | targeted: 3 tests x 3 PG modes pass; full run below | committed and pushed
2026-11-30 | STATUS (T-039..T-050): done 12 tasks (upload handle leak, restore timing, privacy code, Ask Hinglish, contacts import, PDF statements, PG reconnect, bounded connections, SQLite eviction, statement timeout, PG streaming backup, metrics cleanup); in progress none; blocked T-013..T-019 (owner/reviewer/partner); bugs open 0 (B-001..B-027 fixed); next: owner inputs, CI read, T-036 after hosting
2026-11-30 | CI at 31a0abe failed on docs drift (B-028: file-system dependent ordering in make_docs.py); fixed with sorted walk, docs regenerated; later heads 377f46e/e4fbf65 had the same cause | drift test passes locally | committed and pushed
2026-11-30 | CI at 2985637: pg restore failed on SET transaction_timeout from newer client tools (B-029); fixed with error classification + serverless unit test; PG backup tests pass in 3 modes locally (4 tests) | committed and pushed
2026-11-30 | CI at e3054d5: postgres job failed one SQLite contention test (database is locked): busy timeout 5 s -> 30 s (B-030); docs regenerated (new env var) | contention test 6/6 pass locally; full runs: SQLite 902 passed/25 skipped; PG 932 / 917 / 917 passed | committed and pushed
2026-11-30 | T-051 full SQLite suite under TZ=UTC / America/Los_Angeles / Pacific/Kiritimati: 902 passed each; T-052 connector _safe_console (B-031): connector tests 95 passed | committed and pushed
2026-11-30 | T-053 api.py slice 1 -> buyer_routes.py (mechanical move, imports pruned) | SQLite 903 passed/25 skipped; PG 933 / 918 / 918 passed | committed and pushed
2026-11-30 | T-054 api.py slice 2 (schemas.py, bank_routes.py, reminder_routes.py; tool kept in scratch) | SQLite 903 passed/25 skipped; PG 933 / 918 / 918 passed | committed and pushed
2026-12-23 | Session resumed (date jump 3 weeks): PR #1 open, mergeable, all GitHub checks green; recreated test venv from requirements-dev (fastapi 0.168, starlette 1.11, cryptography 51): SQLite 903 passed/25 skipped; pip-audit: no known vulnerabilities; T-055 verify_deployment.py added (2 tests) | committed and pushed
2026-12-23 | T-056 B-032 inline styles -> classes in owner_pages/buyer_page/scan_ui/pwa, a11y rule; browser verified at 375 px on 6 owner pages | 165 related tests passed locally (machine slow: 14 min); full suites run by GitHub CI on push | committed and pushed
2026-12-23 | CI at 1d5ac06: sqlite job failed 2 tests (B-033), fixed; full SQLite 906 passed/25 skipped locally (18 min: machine shared with other heavy jobs, load average 130) | committed and pushed
2026-12-23 | T-057 browser: buyer page at 375 px: promise form submitted via the page, notice 'Thank you. We have noted the date…', promise date shown, 0 style attributes, no overflow; owner pages' service-worker registration logs 'unknown error fetching the script' only inside the embedded preview browser (/app/sw.js itself returns 200 application/javascript with Service-Worker-Allowed) | evidence
2026-12-23 | T-066 CHANGELOG and README refreshed | docs only | committed and pushed
2026-12-23 | T-059 /v1 body cap 25 MB (411 for undeclared size except /v1/webhooks/, 413 over the cap): 2 new tests, test_disputes.py 13 passed | tracker rows to be flipped after the planning session commits its edits to tracker.md | committed and pushed
2026-12-23 | T-060 envcfg.number/problems: 11 numeric settings validated, bad value -> default + one warning, preflight BAD_NUMBER (fail); 192 related tests passed | committed and pushed
