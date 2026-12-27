# Check log

2026-12-25, `python3 scripts/wf_check.py docs/wireframes/screens.json --html docs/wireframes/html --specs docs/wireframes/specs`: G1 to G12 PASS. 26 screens, 10 flows.

2026-12-24, same command: G1 to G9 PASS, G10 to G12 SKIPPED. 26 screens, 10 flows, 0 TODO(content).

2026-12-23, `python3 scripts/wf_check.py docs/wireframes/screens.json`: G1 to G9 PASS; G10 (greyscale lock), G11 (cross-links) and G12 (spec coverage) SKIPPED by the checker. 24 screens, 10 flows, 0 TODO.
