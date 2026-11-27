# PLAN

Branch: `build/autonomous-loop`. Source of truth for features is `scripts/make_roadmap_tracker.py` (run `python3 scripts/export_tracker_md.py` to refresh TRACKER.md and the xlsx).

## Current milestone
Close every buildable gap in the roadmap without outside access; keep SQLite and PostgreSQL suites green (`python3 -m pytest tests -q -p no:cacheprovider`, `bash scripts/test_postgres.sh`).

## Next tasks (in order)
1. Audit pass: error handling and input limits on public buyer routes (file upload, forms, rate limits).
2. Audit pass: accessibility checks over the new pages (disputes card, grievance form, bulk clients form, team digest buttons).
3. F-040: second connector preset (Busy / Marg style CSV headers) with the conformance suite; mark header names unverified.
4. F-056: keyboard walk-through test for every owner form (reachable, labelled, one submit).
5. F-025: owner-visible buyer-file notification (worklist item when a buyer adds a file to a dispute).

## Open risks
- Everything external stays unverified: real WhatsApp/SMS/OIDC providers, real TallyPrime XML, real e-way bill PDFs, native Hindi/Kannada review, lawyer sign-off.
- Test runtime is growing (SQLite ~2 min, PostgreSQL ~10 min): split slow tests if it passes 15 min.

## Blocked (needs outside input)
F-005 always-on host; F-009 Windows installer (clean PC); F-020 bank feed (licensed partner); F-055 more languages (human review); F-058, F-062 (network and buyer-side need real users).
