# Working on DueClock

## Setup and tests

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python3 -m pytest -q
```

A change that touches the database must also pass on PostgreSQL; see [docs/Testing.md](docs/Testing.md).

## Checks before a commit

| Check | Command |
|---|---|
| Secrets | `python3 scripts/scan_secrets.py` |
| Generated docs are current | `python3 scripts/make_docs.py` |
| Planning files | `python3 scripts/check_os_files.py` |

## Conventions

- A bug fix carries a test that fails without it, and a line in `BUGS.md` with the next B number.
- A new module is listed in `docs/Architecture.md`; a new audit action in `docs/Operations_Runbook.md`. Tests enforce both.
- Commit messages say what was wrong, what a user would have seen, what changed and how it was checked.
- Stage files by name. Never commit real names, numbers, GSTINs or keys; fixtures use made-up data.
- The connector never writes to Tally. Reminders need opt-in. Nothing changes without a person.

## Sign-offs

Statutory rulings, rates and wording are approved by named people, not by code or an AI drafter. See [docs/Reviewer_Guide.md](docs/Reviewer_Guide.md).
