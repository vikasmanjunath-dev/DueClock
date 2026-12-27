# Wireframe set

Source of truth: [screens.json](screens.json). Derived: [SITEMAP.md](SITEMAP.md), [FLOWS.md](FLOWS.md).

```bash
python3 scripts/wf_check.py docs/wireframes/screens.json
```

Gates G1 to G12 pass (2026-12-25). `specs/` and `html/` are generated from `screens.json` by `scripts/build_wireframes.py`; they are outlines, not drawings of the built pages.
The states column lists what each screen type **requires**; it has not been verified screen by screen. No users have tested these flows.

## Files
- [DISCOVERY.md](DISCOVERY.md)
- [SITEMAP.md](SITEMAP.md)
- [FLOWS.md](FLOWS.md)
- [COMPONENTS.md](COMPONENTS.md)
- [STATE_MATRIX.md](STATE_MATRIX.md)
- [ANNOTATIONS.md](ANNOTATIONS.md)
- [DECISIONS.md](DECISIONS.md)
- [CHANGELOG.md](CHANGELOG.md)
- [CHECK_LOG.md](CHECK_LOG.md)
- [HANDOFF.md](HANDOFF.md)
