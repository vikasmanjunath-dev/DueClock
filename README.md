# DueClock

Receivables autopilot for micro and small manufacturers who keep their books in TallyPrime. It works out when each invoice falls due under the MSMED Act 2006 (ss.15-16), what interest has accrued, and which unpaid bills affect the buyer's income-tax deduction (s.43B(h)), then helps the owner follow up.

It is a calculation and follow-up aid, not legal or tax advice.

## What it does

| Part | What you get |
|---|---|
| Clock | Due date, days overdue, compound interest with monthly rests at three times the RBI bank rate, and an explanation of each step |
| Tally connector | Reads open bills from TallyPrime. It never writes to Tally |
| Owner screen | What needs a decision today, ageing, buyer positions, year-end position, data checks |
| Reminders | Only to buyers who opted in, at most one message a day to a number, stopped by a STOP reply |
| Buyer page | A private link showing the bill and its working, in English, Hindi or Kannada, with ways to pay, dispute or give a date |
| Bank matching | Imports statements and suggests matches for the owner to confirm |
| Records | Tamper-evident audit log, signed calculation certificates, evidence files, full export and erasure |

## Rules the software keeps

1. The connector never writes to Tally.
2. No reminder without opt-in, and no more than one message to a number per day.
3. Nothing changes by itself: a person confirms matches, payments and rulings.

## Run it

Use a virtual environment; versions are pinned.

```bash
pip install -r requirements-dev.txt
python3 -m pytest -q
python3 -m dueclock.core.cli create-tenant "Customer" --data-dir ./data
python3 -m dueclock.core.cli serve --data-dir ./data --port 8100
```

Then open `http://127.0.0.1:8100/app`. After a deploy, check it with `python3 scripts/verify_deployment.py https://YOUR-HOST`.

The files directly under `dueclock/` (and `run_server.py`) are an early prototype with a fixed interest rate. The product is in `dueclock/core`, `dueclock/connector` and `sdk`.

## Before real use

These need a person, and are **not done**:

- A CA or lawyer has not ruled on the open statutory questions: [docs/Reviewer_Brief.md](docs/Reviewer_Brief.md).
- A native speaker has not approved the Hindi and Kannada wording: [docs/Translation_Approval.md](docs/Translation_Approval.md).
- Advances, overpayments and On Account receipts have not been checked against a real company's Tally export: [docs/Connector_Guide.md](docs/Connector_Guide.md).
- Bank rate rows marked unconfirmed have not been checked against RBI circulars.
- Live messaging providers and a clean-PC Windows install have not been verified.

## Documentation

Start at [docs/README.md](docs/README.md). Reporting a security problem: [SECURITY.md](SECURITY.md). Working on the code: [CONTRIBUTING.md](CONTRIBUTING.md). Planning and history: [goals.md](goals.md), [plan.md](plan.md), [tracker.md](tracker.md), [CHANGELOG.md](CHANGELOG.md), [BUGS.md](BUGS.md).
