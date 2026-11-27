# PLAN

Branch: `build/autonomous-loop`. Source of truth for features is `scripts/make_roadmap_tracker.py` (run `python3 scripts/export_tracker_md.py` to refresh TRACKER.md and the xlsx).

## Current milestone
Close every buildable gap in the roadmap without outside access; keep SQLite and PostgreSQL suites green (`python3 -m pytest tests -q -p no:cacheprovider`, `bash scripts/test_postgres.sh`).

## Next tasks (in order)
1. DONE: audit of input limits on public routes (B-010).
2. DONE: accessibility audit of new pages (no defects).
3. DONE: F-040 column detection.
4. DONE: F-056 keyboard checks.
5. DONE: F-025 worklist note.
6. Audit: error handling in scheduler and webhooks (a failing tenant, a hung endpoint, timeouts).
7. Audit: performance of dashboard and worklist on 5,000 invoices (query counts).
8. Audit: refactor duplicated CSV cell neutralising helpers into one function.

## Open risks
- Everything external stays unverified: real WhatsApp/SMS/OIDC providers, real TallyPrime XML, real e-way bill PDFs, native Hindi/Kannada review, lawyer sign-off.
- Test runtime is growing (SQLite ~2 min, PostgreSQL ~10 min): split slow tests if it passes 15 min.

## Blocked (needs outside input)
F-005 always-on host; F-009 Windows installer (clean PC); F-020 bank feed (licensed partner); F-055 more languages (human review); F-058, F-062 (network and buyer-side need real users).
