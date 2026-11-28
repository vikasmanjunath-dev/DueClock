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
6. DONE: webhook/scheduler error handling (B-011).
7. DONE: performance measured; insights/report ~2 s at 5,000 invoices (forecast). Revisit adaptive forecast runs if books exceed 20,000.
8. DONE: csvsafe.cell.
9. DONE: baseline security headers (B-012).
10. DONE: docs drift test.
11. DONE: log redaction (B-013).
12. DONE: public POST limiter (B-014).
13. DONE: backup reviewed, covered.
14. DONE: migration self-heal test.
15. DONE: hostile-input fuzz of public, owner and API routes.
16. DONE: concurrency (B-015, B-016); terms acceptance already atomic.
17. DONE: time zones (B-017, B-018).
18. DONE: error handler (B-019); empty-business page sweep.
19. DONE: money precision tests.
20. DONE: dependency review: BLOCKED item P-12 (upgrade fastapi/starlette pins; needs permission to download packages; pip-audit not installed).
21. DONE: docs drift (Testing.md).
22. DONE: authorization sweep.
23. TODO (needs a plugged-in machine, ~4 min, works on a copy): mutation run of the clock after this session's changes (scripts/mutate_clock.py, ~4 min; temporarily edits clock.py: run alone, on a plugged-in machine).
24. DONE: erasure sweep (B-020). Open question for the owner/reviewer: should accepted agreements and buyer-sent evidence files also be erasable after the limitation period? (kept today)

## Open risks
- Everything external stays unverified: real WhatsApp/SMS/OIDC providers, real TallyPrime XML, real e-way bill PDFs, native Hindi/Kannada review, lawyer sign-off.
- Test runtime is growing (SQLite ~2 min, PostgreSQL ~10 min): split slow tests if it passes 15 min.

## Blocked (needs outside input)
P-12 framework upgrade: QUESTION for the owner: may I install newer fastapi/starlette (and pip-audit) from PyPI to test the upgrade? Until then body limits are the mitigation.
F-005 always-on host; F-009 Windows installer (clean PC); F-020 bank feed (licensed partner); F-055 more languages (human review); F-058, F-062 (network and buyer-side need real users).
