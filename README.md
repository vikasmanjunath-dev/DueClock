# DueClock

Statutory-clock receivables autopilot for micro and small manufacturers on TallyPrime (MSMED Act ss.15-16, Income Tax Act s.43B(h)). Start at [docs/README.md](docs/README.md); module notes in [README_CORE.md](README_CORE.md); feature status in `blueprint/20_Product_Roadmap_Tracker.xlsx`.

```bash
pip install -r requirements-dev.txt
python3 -m pytest -q
python3 -m dueclock.core.cli create-tenant "Customer" --data-dir ./data
python3 -m dueclock.core.cli serve --data-dir ./data --port 8100
```

Planning and state: [goals.md](goals.md), [blueprint.md](blueprint.md), [plan.md](plan.md), [tracker.md](tracker.md). After a deploy: `python3 scripts/verify_deployment.py https://YOUR-HOST`. Requirements are pinned to current, audited versions: use a virtualenv.
