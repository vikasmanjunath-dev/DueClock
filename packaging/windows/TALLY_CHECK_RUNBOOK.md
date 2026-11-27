# Real TallyPrime check: runbook (about 20 minutes on a PC that has TallyPrime)

Purpose: find out which of our read-only Tally requests the customer's TallyPrime accepts, and whether our parser reads the reply. Until this is done once on a real Tally, the request and reply shapes are unverified assumptions.

## Rehearse first on any computer (no Tally needed)
```
python3 -m dueclock.connector.demo_tally --port 9000        # window 1: a pretend Tally with fictional bills
python3 -m dueclock.connector tally-check                    # window 2: expect PASS
```
Variants to rehearse failures: `--utf16`, `--amount-style dr`, `--amount-style negative`, `--plain-only` (first request refused, fallback used). This only proves our own code; it says nothing about the real product.

## On the real PC
1. **Prepare Tally.** Open TallyPrime with the customer's company loaded, one that has outstanding customer bills. Enable its HTTP/XML server on port 9000 (TallyPrime: Help > Settings > Connectivity; [Tally's own guide](https://help.tallysolutions.com/xml-integration/)). Menu names vary by release: follow Tally's guide if they differ.
2. **Install the connector** (installer, or the exe from `dist\dueclock-connector`). Setup runs `tally-check` once; you can run it again any time.
3. **Run the check** (read-only; it never writes to Tally):
   ```
   dueclock-connector tally-check --save-profile
   ```
   Add `--company "Exact Company Name"` if several companies are loaded.
4. **Read the verdict.**
   - `PASS`: the variant that worked is saved in the config; nothing more to do for the request. Go to step 6.
   - `PARTIAL`: warnings only (for example several companies loaded, duplicate bills, company list not available). Read each line; none blocks syncing.
   - `FAIL`: see the table below.
5. **Send back** the folder named in the last line (`...\DueClock\tally-check\<time>\`). It holds `tally_check_report.json` and REDACTED replies (names, invoice numbers and free text replaced by placeholders; dates, amounts and structure kept). Check one file in a text editor before sending if you like.
6. **Compare with Tally by eye** (the check cannot do this): pick 3 bills in Tally's Bills Receivable screen; their date, reference, party, pending amount and due date must equal the DueClock invoice list after `dueclock-connector run-once`.
7. **Keep the capture as a permanent test** (on the development machine, in the repository folder):
   ```
   python -m dueclock.connector tally-fixture <path to bills_*.xml> --name prime-<version>
   ```
   It re-redacts, refuses captures the parser cannot fully read, and saves `tests/fixtures/tally/real_prime-<version>.xml`; `pytest tests/connector/test_tally_check.py` then replays it forever.

## FAIL and what to do
| Finding | Meaning | Action |
|---|---|---|
| `TALLY_UNREACHABLE` | nothing answered on the port | Tally not running, server not enabled, or another port; fix and rerun |
| `BILLS_REQUEST_FAILED` | no request variant returned readable XML | send the folder; a new variant or a hand-written request file (`tally_bills_template_path`, `{company}` placeholder, read-only exports only) is needed |
| `PARSER_SHAPE_UNKNOWN` | Tally answered; our parser does not know the shape (tags are listed) | send the folder; the parser is extended from the capture |
| `ZERO_BILLS` | valid reply, no bills | company has no open receivables, or the report needs different settings |
| `PARSE_ERRORS` | some rows unreadable | send the folder |

## What a pass still does NOT prove
- Other Tally versions or configurations (repeat on each new customer's first install; the check takes one minute).
- That credit days are agreements: DueClock infers them from Tally's due date. The owner confirms written agreements in the app.
- Multi-company behaviour beyond the company you named.

## Verified once (2026-11-18): TallyPrime Rel 7.2, Educational Mode, Windows 11 ARM VM, fictional data
- `Bills Receivable` as a Data export with EXPLODEFLAG works: flat reply, `BILLFIXED` (BILLDATE `1-Apr-26`, BILLREF, BILLPARTY), then `BILLCL` (pending, negative for receivables), `BILLDUE`, `BILLOVERDUE`. All 3 test bills parsed; fixture `tests/fixtures/tally/real_prime-7.2.xml`.
- `List of Companies` is NOT a report in 7.2, and a bare Collection export of `Company` returns only a schema (`TXT-1` placeholders). A TDL collection (`DueClockCompanies`, variant `tdl`) is now tried first and returns `<COLLECTION><COMPANY NAME=..><NAME>`.
- With no credit period set in Tally, `BILLDUE` equals the bill date, so the connector reports 0 agreed days and the clock uses the statutory 15 days.
- Not verified: other releases, GST/inventory invoices, credit periods set in Tally, multi-company, TallyPrime on a real PC (this was a VM with an emulated x64 build).

### Credit periods (TallyPrime 7.2, 2026-11-19, fictional data)
- `BILLDUE` carries the bill's credit period: bill date + 45 days gave `15-Jun-26`; the connector reads that as 45 agreed days (`tests/fixtures/tally/real_prime-7.2-credit.xml`: 2 bills with 45 days, 8 with none).
- Bills with no credit period have `BILLDUE` = bill date (0 agreed days; the statutory 15 days then applies).
- The reply also has `BILLVCHDATE`, `BILLVCHTYPE`, `BILLVCHNUMBER`, `BILLVCHAMOUNT` (the originating voucher); not used yet.
- Test-setup note: Tally honoured a credit period in an XML import only as `<BILLCREDITPERIOD JD="<due date as Excel serial>">45 Days</BILLCREDITPERIOD>`; plain text, a `P=` attribute alone, and a ledger default period were ignored by the import (that is an import quirk, not proof of how the screen behaves). A ledger default credit period entered through Tally's screens is still untested.
- Tally terms are NOT a written agreement: the owner screen now shows "Tally shows N-day terms" and prefills the agreement form, but the statutory clock stays at 15 days until the owner records the agreement.
