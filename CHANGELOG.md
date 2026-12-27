# Changelog

## Unreleased: audit fixes

- Owner forms keep what was typed when an entry is rejected.
- Payments typed in by hand now stop reminders at once; a receipt is no longer deducted twice.
- Sign-in, replay-cache, request-size and sign-out gaps closed; consent and erasure tightened.
- Connector and bank import no longer mark bills paid or drop uploads by mistake.
- The bank rate of 6.25% from 4 December 2026 is in the table (effective date still to be confirmed against the RBI circular).
- Insights lists bills paid late after the financial year had ended.
- Saved payments wrongly inferred from Tally can be reviewed and removed (`repair-tally-payments`).
- `tally-check` shows how balance signs were read. Hindi and Kannada errors of meaning corrected, awaiting a native speaker.
- Server access logs work again with secrets removed.
- Payments: what needs a decision comes first; no invoice is pre-chosen; a credit is no longer offered the same bill twice. Ask answers in plain sentences and understands "who is late". Collections search finds amounts.
- The buyer's page shows how a dispute ended and any message the supplier wrote for them (Hindi and Kannada lines await review).
- Insights shows what is owed and what is late over the last six months.
- A payment date is estimated only once there are five paid invoices to base it on.
- From a buyer's page: print or download a statement of what they owe, and tap to call them.
- Clearer certificate and notices; long reason lists and invoice numbers no longer break badly.
- Fixed: bank statements from HDFC and ICICI are now read, and withdrawals are never imported as money received. If you imported a statement with a single Amount column before this change, check Payments for entries that were really withdrawals.
- Fixed: two ledgers sharing a phone number get one reminder a day between them, and a stop covers both.
- A page per buyer: balances, open bills, contact and consent, history, and a place to write down calls and the date a buyer named. Changing a number asks for consent again.
- Fixed: messages after a bank-matched payment quoted the full amount.
- New Buyers screen: what each buyer owes, whether they agreed to reminders, and recording or withdrawing that agreement.
- One money format everywhere (₹ with Indian grouping). The next-reminder column says why nothing is going out. Today lists one consent task per buyer.
- Wide tables stack on phones on every screen. New people and advisers start as viewers. The buyer's tax note no longer speaks of a passed 31 March as if it were ahead.
- Fixed: `rotate-key` with a wrong tenant id issued a key and left the old one working. Wrong ids now stop every command that takes one.
- Fixed: permanent mail rejections were retried instead of falling back to another channel.
- Fixed: a paused WhatsApp template wrote reminders off; they are now retried daily.
- Audit CSV exports neutralise spreadsheet formulas. Private responses are sent `no-store`. The offline page has a content security policy.
- Database indexes for every tenant table. `HEAD` works on the health routes; `/favicon.ico` answers; a wrong-method visit shows a page.
- Data tables are named and their headers scoped; contact inputs say what they hold.

## Unreleased: interface

- An error about one field now marks and focuses that field. Shorter sentences on Insights, invoice, TReDS and scan pages.
- Wording rules, component catalogue, and per-screen wireframe specs.
- Fixed: the button on the data-contact form said "Save number"; it now says "Save contact".
- Navigation has four main links plus More; one filled button per task area; invoice page split into one card per task.
- Search and sort on Collections, search on long Payments lists; typed input survives a form error.
- Fixed: Collections showed "Heads-up: due now" for long-overdue bills; reminder codes, rule flag codes and UTC times appeared on screen.
- New setting `DUECLOCK_PRIVACY_URL`; `robots.txt`; clearer 500 page.
- Dark theme, shared design tokens, 44 px controls, clearer invoice headline, one money and date format on owner pages. See docs/Design_System.md.
- Confirm step on destructive buttons, readable dates everywhere, stacked invoice list on phones, section links on Insights, "not found" page, repeat submits blocked.
- Wireframe set in docs/wireframes/.
- Roles see only the links and forms they can use. Collections shows its date, explains each figure, pages past 200 rows and downloads as CSV.
- Erasing personal details needs ERASE typed. A warning appears before the idle sign-out. Sign-in says how to recover access.
- `/privacy` and `/terms` answer (with "not published yet"); new settings `DUECLOCK_TERMS_URL`, `DUECLOCK_OPERATOR_NAME`, `DUECLOCK_OPERATOR_ADDRESS`, `DUECLOCK_SUPPORT_EMAIL`.

## 2026-11-19 (engineering session)
- **Verified:** tally-check PASS on real TallyPrime 7.2 (VM); credit periods read from `BILLDUE`; company list needs a TDL collection.
- **Engine:** reviewer rulings (`rulings.py`, pack Q1 to Q11), effective-dated rule sets, interest with part payments, credit notes, TDS and advances.
- **Engine tools:** signed recomputable certificates, change-impact report, settlement what-if, coverage doctor, independent cross-check and mutation tests, rate checker and confirmation workflow.
- **Trust:** tamper-evident audit chain, evidence vault with offline-verifiable bundles, key scopes with expiry and revoke, log redaction, secret scanner, language review gate.
- **Collections:** UPI link with QR and payment reference, bank-statement matching upgrades (benchmarked), SMS and email channels with fallback.
- **Docs and tracking:** `docs/`, `blueprint/20_Product_Roadmap_Tracker.xlsx` (66 features), generated API and data-model references.
- Tests: SQLite 559 passed; PostgreSQL 595, 580, 580.

- **Later 19 Nov:** buyer statement page and goods-received confirmation, owner Insights (ageing, DSO, concentration, league, year-end position), adjustments in interest, multi-channel reminders, settlement what-if.

- **Then:** daily worklist, Tally data checks, interest-clock chart and printable receivables report.

- **Then:** payment-delay model and 13-week cash forecast (statistical, calibrated on synthetic data), first-day checklist.

- **Then:** owner form for adjustments, delivery receipts with channel fallback, promise reliability, filing pack for a practitioner.

- **Then:** users and roles with approvals for firm reminders, outbound signed webhooks, API rate limit, Python and JavaScript SDKs, sandbox tenant, send-time optimiser with a holdout measurement.

- **Then:** field-level encryption with per-tenant keys and rotation (F-050), consent ledger, buyer privacy requests, erasure, retention and breach report (F-048), versioned migrations and feature flags (F-052), accountant console with per-client roles (F-047).
- Owner-screen actions are now recorded under the signed-in person's email; the users and advisers pages are owner-only even to read. Tests: SQLite 657 passed; PostgreSQL 693, 678, 678.

- **Then:** buyers can accept payment terms online with recorded evidence, counting from the acceptance date (F-027); every calculation explained in plain sentences (F-038); GSTIN checksum validation (F-041); daily digest email and receivables CSV (F-045)
- Rules index with tests that keep docs and code in step (F-065). Tests: SQLite 669 passed; PostgreSQL 705, 690, 690.

- **Then:** metrics, SLO alerts and synthetic checks (F-049); connector SDK with a CSV mapper and conformance suite (F-040); industry presets (F-063); accessibility checks, scalable text, focus styles and compressed public pages (F-056).
- The QR code now has a text name and buyer key-value tables use header cells. Tests: SQLite 698 passed; PostgreSQL 734, 719, 719.

- **2026-11-20:** scheduler leader lease, parallel customers and Idempotency-Key on writes, with a 1,000-customer load test (23 s per pass, laptop, SQLite, mock sender) (F-051); plain-language questions with cited invoices, checked on 50+ questions (F-037)
- Anonymous sector benchmarks with a 10-business minimum (F-061). Tests: SQLite 714 passed; PostgreSQL 750, 735, 735.

- **2026-11-22:** WhatsApp owner bot with pairing code, questions, worklist, digest, pause, payments and approvals by chat with read-back (F-054); e-way bill and e-invoice JSON read as delivery-date evidence with mismatch data checks (F-012). Owner-screen sign-in unchanged.
- Free-form WhatsApp replies (`send_session_text`) added to the sender. Tests: SQLite 725 passed; PostgreSQL 761, 746, 746.

- **Then:** buyers can reply to a WhatsApp reminder to ask status, get the pay link, promise a date, dispute, say they paid, ask for a person or stop (F-024)
- Draft reminder, demand and legal-notice text with safety checks on every draft and edit, marked DRAFT until a reviewer's approval file matches (F-060, F-035). Tests: SQLite 766 passed; PostgreSQL 802, 787, 787.

- **Then:** TReDS eligibility check and export package (F-043); installable owner app with manifest, icons and offline page (F-053); larger-text switch (F-056). The owner screen's content security policy now allows scripts from our own origin only (needed for the service worker)
- Inline scripts stay forbidden. Tests: SQLite 773 passed; PostgreSQL 809, 794, 794.

- **Then:** encrypted backups with verify, restore and a disaster-recovery drill (F-050); alert emails for SLO breaches (F-049); firm-wide client list for advisers as CSV (F-047). Tests: SQLite 781 passed; PostgreSQL 812, 797, 797 (the SQLite-archive backup tests are skipped there).

## Earlier (to 2026-11-18)
Windows packaging, bank-rate history and stale warning, reviewer pack, shared PostgreSQL database and control plane, Supabase connection, Fly.io deploy, Hindi and Kannada buyer pages, supplier profile form, demo Tally and tally-check.

- **2026-11-23:** scheduled encrypted backups with read-back verification, retention, optional second copy and a `BackupStale` alert (F-050); OpenID Connect single sign-on with PKCE and RS256 checks, optional enforcement (F-046); larger-text link on every buyer page (F-055).
- Tests: SQLite 791 passed.
- **2026-11-23 (later):** Tally voucher files for the accountant to import by hand: dry-run preview, confirmed batches, balanced Journal XML, reversal file; off unless `DUECLOCK_TALLY_EXPORT=1`; connector still read-only (F-042, unverified against a real Tally).
- Every name recorded in columns and ledgers is now the signed-in person (F-046).
- **2026-11-23 (later still):** reading of purchase orders, challans and agreements from text files and text-layer PDFs with a review queue and checks against Tally (F-036; no OCR, API only, developer-written samples only).
- Tests after this batch: SQLite 805 passed, 20 skipped; PostgreSQL 833, 818, 818 passed.
- **2026-11-23 (evening):** one-time phone code before an online terms acceptance counts as verified (F-027); weekly restore rehearsal with `RestoreDrillFailing` alert (F-050); rule IDs on every explanation step (F-065); all overdue invoices of all of an adviser's clients in one CSV (F-047)
- Same-GSTIN and same-PAN buyer data checks (F-041).
- **2026-11-23 (night):** opt-in Monday weekly report from daily snapshots (F-045); notices download as PDF with letterhead and draft warning from a dependency-free writer (F-060).
- **2026-11-23 (late):** how a dispute ended is recorded, and how long one has been open shows on the invoice, in the worklist and in the digest (F-025); privacy requests due within 3 days appear in the digest (F-048).
- Tests after the 2026-11-23 evening batches: SQLite 821 passed, 20 skipped; PostgreSQL 848, 833, 833 passed.

## 2026-11-23 (later)
- **Disputes (F-025):** the buyer's page shows when and why they raised a dispute and when the supplier closed it; the buyer can add up to 3 small files (PDF, photo, text) to an open dispute, stored in the evidence vault as "BUYER".
- Insights has a Disputes card and `/v1/disputes/summary` gives raised, closed, median days, outcomes and reasons.
- **Tally check (P-10):** `--save-profile` with no config now says to run setup first.
- Tests: SQLite 826 passed, 20 skipped; PostgreSQL 853, 838, 838 passed.
- **Worker (F-051):** `python -m dueclock.core.worker` runs the scheduled passes in their own process (`--once`, `--check` for a container health check, heartbeat file in the data directory).
- **Notice tone checks (F-035):** shaming words, guilt or hardship pressure, shouting, repeated exclamation marks and vague threats in reminders are withheld like the other safety failures.
- Tests: SQLite 829 passed, 20 skipped; PostgreSQL 856, 841, 841 passed.

## 2026-11-24
- **Grievance contact (F-048):** the owner sets a name and email in Settings; buyers see it in the footer of their invoice page (default address otherwise).
- **Per-person digest (F-045):** the owner turns the daily digest on for chosen team members on the Team page; it goes to each one's own email once a day after 8.
- Tests: SQLite 831 passed, 20 skipped; PostgreSQL 858, 843, 843 passed.
- **Buyer assistant (F-024):** replies in Hindi or Kannada when the buyer's language is offered; native-script keywords for stop, call me, already paid, goods not received, wrong amount, pay link and status. Wording is an unreviewed draft.
- **Metrics (F-049):** `DUECLOCK_METRICS_MULTIPROC=1` combines web workers and the scheduler worker in `/v1/metrics` and `/v1/slo`.
- Tests: SQLite 834 passed, 20 skipped; PostgreSQL 861, 846, 846 passed.
- **Benchmarks (F-061):** business counts shown in bands of 5; monthly frozen releases with hold-unless-two-members-moved rule (production default; `DUECLOCK_BENCH_RELEASE=live` turns it off).
- **Privacy (F-048):** `/app/privacy/register.csv` grievance register with deadlines and in-time answers.
- Tests: SQLite 838 passed, 20 skipped; PostgreSQL 865, 850, 850 passed.
- **Ask (F-037):** short follow-up questions (`prev` parameter / hidden field) are rewritten into full questions and shown as "Read as".
- **Adviser console (F-047):** bulk pause or resume of reminders for ticked clients, manager grant required, confirmation, 25 at most, audited per client.
- Tests: SQLite 840 passed, 20 skipped; PostgreSQL 867, 852, 852 passed.
- **E-way bill (F-012):** printed or PDF e-way bills and .txt copies are read by their labels and run through the same delivery-date checks as the JSON file.
- **Industry presets (F-063):** seven more (engineering, packaging and printing, chemicals and plastics, electrical and electronics, furniture and wood, leather and footwear, agro processing).
- Tests: SQLite 842 passed, 20 skipped; PostgreSQL 869, 854, 854 passed.

## 2026-11-28
- **Safety:** request bodies are capped on public and owner routes (3 MB and 12 MB; undeclared sizes refused).
- **Connector SDK (F-040):** `detect_columns` and `auto_mapper` find the columns of other tools' CSV exports; CLI works without a mapping file.
- **Accessibility (F-056):** automated keyboard checks (submit button on every form, nothing removed from focus).
- **Disputes (F-025):** the worklist says when the buyer added files.

## 2026-11-29
- **Dependencies (P-12):** pins moved to fastapi 0.165 / starlette 1.10 / cryptography 50 / pypdf 7.2 / httpx 0.29 (pip-audit: no known vulnerabilities in `requirements-server.txt`). Starlette 1.x removed `add_event_handler`: the scheduler now wires through the app lifespan (B-022).
- Install with `python3 -m pip install -r requirements-dev.txt` (a venv is advised). Verified in an isolated venv: SQLite 883, PostgreSQL 909/894/894.
- **Planning files:** `goals.md`, `blueprint.md`, `plan.md`, `tracker.md` (state), `scripts/check_os_files.py` gate; feature table now `docs/Feature_Status.md`.

## 2026-11-30 to 2026-12-23
- **Owner features:** buyer contacts from a CSV (`/app/contacts`, `POST /v1/buyers/contacts/import`), PDF bank statements (text layer; `format: pdf` and an upload on Payments), phone-code confirmation of privacy requests, Hindi/Hinglish phrasings in Ask.
- **Resilience:** PostgreSQL reconnects after a dropped connection; customers share a few connections per database (`DUECLOCK_DB_CONNECTIONS_PER_URL`, `DUECLOCK_MAX_OPEN_DBS`); idle SQLite files are closed; statement timeout (`DUECLOCK_DB_STATEMENT_TIMEOUT_MS`)
- SQLite waits 30 s for a lock (`DUECLOCK_SQLITE_BUSY_SECONDS`).
- **Backups:** streaming encrypted PostgreSQL backups (`pg-backup-create`, `pg-backup-verify`, `pg-backup-restore`); `scripts/restore_timing.py`; `scripts/verify_deployment.py` for after a deploy.
- **Correctness:** the app's "today" is the Indian date; terms agreement dates use the Indian day; claim-first decisions for approvals, bank matches and document readings; erasure also clears buyers' notes on files and unaccepted proposals.
- **Safety:** security headers on every response, HSTS on https, body-size and per-address limits, log redaction of personal data and link tokens, a generic error page with a reference, inline styles that the content security policy dropped are classes.
- **Quality:** fuzz, authorization, erasure, money-precision, migration, docs-drift and time-zone checks; CI workflows (`tests.yml`, `audit.yml`, `secrets.yml`); `api.py` split into `schemas.py`, `buyer_routes.py`, `bank_routes.py`, `reminder_routes.py`.
- **Planning:** `goals.md`, `blueprint.md`, `plan.md`, `tracker.md`; bugs B-001 to B-033 in `BUGS.md`.

## 2026-12-26
- **Reminders:** one message per buyer per day now holds for receipts, promise confirmations and retries; paused and promised invoices are left alone.
- **STOP:** works without quoting a reminder and covers every record with that phone number; the owner sees when consent was withdrawn.
- **Data export:** now includes reminders, matches, consent, agreements, privacy requests, business details and the evidence files.
- **Erasure:** also clears the name from approval summaries and Tally export rows.
- **Behind a proxy:** sign-in and form limits now count the visitor's real address (`DUECLOCK_CLIENT_IP_HEADER` if the proxy uses its own header).
- **Phone codes and WhatsApp:** the five-try limit holds for simultaneous guesses; inbound messages are never ignored for everyone; a payment confirmed by WhatsApp is re-checked against the balance.
- **Buyer links:** "Stop reminders" on the page covers every record with that number; erasure revokes the buyer's links.
- **Forms and phones:** refused owner forms mark the failing field; long numbers no longer push pages sideways.
- **Operators:** optional JSON log lines (`DUECLOCK_LOG_JSON=1`); a generated list of webhook events (`docs/Webhook_Events.md`); CI now holds coverage at 90% or more.
- **Restore:** a PostgreSQL backup of a `?schema=` deployment can be restored (it failed before).
- **Times:** screens and the buyer page show the Indian date and time, also between midnight and 05:30.
- **Settlement what-if:** a far-future date or absurd amount gets a message instead of an error page.
- **Bank matching:** an invoice can be listed once per allocation, and two people cannot spend the same credit at once.
- **Interest:** a payment typed by hand and later seen on the statement or in Tally is counted once.
- **Tally:** advances and overpayments are no longer read as money the buyer owes; the connector sends changes strictly in the order it read them.
- **Webhooks:** two delivery passes running together send each event once.
- Fixed: a crafted link to a static file could run a script on the site (this branch only; never deployed from `main`).
- Fixed: a buyer could get a second reminder in one day after a number was changed on a ledger, or when two reminder runs overlapped.
- Every action in the audit log is now explained in the operations runbook.
- Fixed: re-pricing a bill in Tally is no longer read as a payment, and a receipt deleted in Tally is no longer counted. Interest on such bills was wrong before.
