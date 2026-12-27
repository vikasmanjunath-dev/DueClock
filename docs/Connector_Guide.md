# Tally connector guide

## What it does
Runs on the Windows PC that has TallyPrime. Asks Tally for Bills Receivable (HTTP/XML on port 9000), hashes each bill, sends only changes to the server, keeps a durable local queue (survives restarts, backs off, never loses data), and holds a run if too many bills vanish at once (`--confirm-vanished` to release). **Read-only:** requests that could write are refused before any network call.

## Install and set up
1. Enable Tally's server: TallyPrime Help > Settings > Connectivity > Client/Server configuration, set TallyPrime acts as **Server**, port 9000, restart Tally. Open the company.
2. Install with the installer (`packaging/windows/`; unsigned for pilots) or run from source: `pip install -r requirements-connector.txt`, then `python -m dueclock.connector setup`.
3. Setup stores the server URL and API key (key protected with Windows DPAPI), runs `tally-check`, and installs an hourly Task Scheduler job (`run-once`).
Use a narrow key for the PC: `create-key <tenant> --scope connector`.

## Commands
`setup`, `probe` (is Tally reachable), `diagnose` (Tally, companies, key, queue, last runs), `run-once [--dry-run] [--confirm-vanished]`, `requeue`, `serve` (nightly loop), `import-export bills.csv` (fallback when live sync fails), `tally-check [--save-profile] [--company NAME]`, `tally-fixture <capture> --name <label>` (turn a capture into a permanent test), `install-task`, `remove-task`, `status`, `doctor`, `version`.

## tally-check
Tries each request variant against the real Tally, reports PASS, PARTIAL (warnings) or FAIL with a redacted capture folder (names, invoice numbers and free text replaced; dates, amounts and structure kept) and saves the working variants in the connector config. Full runbook: `packaging/windows/TALLY_CHECK_RUNBOOK.md`. Smoke test for installer builds: `packaging/windows/SMOKE_TEST.md`.

## What is verified on real Tally
Only TallyPrime Rel 7.2 in Educational Mode (Windows 11 ARM VM, fictional data):
- Bills Receivable (Data export with `EXPLODEFLAG`) returns a flat stream: `BILLFIXED` (`BILLDATE` like `1-Apr-26`, `BILLREF`, `BILLPARTY`), `BILLCL` (pending, negative for receivables), `BILLDUE`, `BILLOVERDUE`, plus the originating voucher fields.
- A bill's credit period appears as `BILLDUE` minus the bill date; no period means due on the bill date (0 days, so the statutory 15 days applies).
- `List of Companies` is not a report; the company list needs a TDL collection (`DueClockCompanies`).
Fixtures: `tests/fixtures/tally/real_prime-7.2.xml`, `real_prime-7.2-credit.xml`.
**Not verified:** other releases (Tally.ERP 9, TallyPrime 3 to 6), GST or inventory invoices, multi-company, credit periods set through Tally's screens, a clean-PC install of the installer.

## Troubleshooting
| Symptom | Likely cause |
|---|---|
| `TALLY_UNREACHABLE` | Tally closed, server not enabled, or another port |
| `ZERO_BILLS` | no open receivables, or the report needs different settings |
| `BILLS_REQUEST_FAILED` / `PARSER_SHAPE_UNKNOWN` | send the capture folder; a new variant or a custom request file (`tally_bills_template_path`) is needed |
| 401 from the server | key revoked or expired; uploads stop without losing data |
| Run `held` | many bills vanished, or a bill could not be read while others were missing; check Tally, then `--confirm-vanished` |
| Batches `dead` in `status` | the server refused the data or kept failing; fix the cause, then `requeue` |

**Detecting columns:** `python sdk/python/dueclock_connector.py check export.csv` (no mapping file) matches the headers of an export from another accounting tool to the contract (invoice number, date, party, amount, balance or amount received) and prints what it used and what it left. It never guesses beyond the wording rules; a missing required column is named with the headers it saw. The header wording is typical and unverified against each tool.

## Check how advances and receipts are read (do this once, before sending reminders)

1. Run `dueclock-connector tally-check`. The `SIGNS_READ` line says how many balances were read as owed to you and how many were left out. Compare the total with Outstandings > Receivables in Tally.
2. Receipts entered **On Account** are not set against a bill, so the bill may still show as due. Allocate them to bills (Agst Ref) in Tally.
3. To test on your own setup, make a test company with: an unpaid sale; an advance with no invoice; a sale paid more than in full; a sale paid On Account; a sale with a credit note. Only the unpaid sale, and the net of the credit note, should show in DueClock.

