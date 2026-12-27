# Audit tasks

From a code audit on 2026-12-25. This list does not repeat T-076 to T-140 in [tracker.md](../tracker.md).

**84 of 87 done.**

## Security and correctness

- [x] A01 API audit CSV export neutralises formula text in actor and detail
- [x] A02 Owner-screen audit CSV neutralises formula text in actor
- [x] A03 `/v1` answers are sent `no-store`
- [x] A04 Owner CSV and zip downloads are sent `no-store`
- [x] A05 Buyer pages and the public scan are sent `no-store`
- [x] A06 Offline page has a content security policy
- [x] A07 A paused WhatsApp template is retried next day, not written off
- [x] A08 `HEAD /v1/health` answers
- [x] A09 `HEAD /v1/ready` answers
- [x] A10 `/favicon.ico` answers
- [x] A11 Wrong-method visits to owner and buyer pages show a page, not JSON
- [x] A12 Sweep test: hostile Tally text never reaches a page as markup
- [x] A13 Sweep test: hostile text never reaches a download as a formula

## Database

- [x] A14 Index every child lookup (tenant plus parent record)
- [x] A15 Index the remaining tenant tables
- [x] A16 Index the control tables by tenant
- [x] A17 Database check counts tables, not schema statements
- [x] A18 Test fails if a tenant table has no tenant index

## Accessibility

- [x] A19 Column headers on owner pages carry a scope
- [x] A20 Owner tables are named by their heading
- [x] A21 Buyer statement table is scoped and named
- [x] A22 Certificate page has a main landmark
- [x] A23 Certificate rows have row headers
- [x] A24 Business phone and email say what they hold
- [x] A25 Contact email and bot mobile say what they hold
- [x] A26 Other people's addresses are not autofilled

## Code health

Unused imports found by a syntax-tree check.

- [x] A27 Remove unused imports in `api.py`
- [x] A28 Remove unused imports in `preflight.py`
- [x] A29 Remove unused imports in `worklist.py`
- [x] A30 Remove unused imports in `owner_pages.py`
- [x] A31 Remove unused imports in `ingest.py`
- [x] A32 Remove unused imports in `webhooks.py`
- [x] A33 Remove unused imports in `scan_ui.py`
- [x] A34 Remove unused imports in `rulings.py`
- [x] A35 Remove unused imports in `review_pack.py`
- [x] A36 Remove unused imports in `report.py`
- [x] A37 Remove unused imports in `reminders.py`
- [x] A38 Remove unused imports in `predict.py`
- [x] A39 Remove unused imports in `policy.py`
- [x] A40 Remove unused imports in `contacts_import.py`
- [x] A41 Remove unused imports in `certificate.py`
- [x] A42 Remove unused imports in `benchmarks.py`
- [x] A43 Remove unused imports in `auditchain.py`
- [x] A44 Remove unused imports in `anomalies.py`
- [x] A45 Remove constants nothing reads (`a11y`; the `clock` names are documented aliases and stay)
- [x] A46 Log, rather than swallow, a failed lease release in the scheduler

## Untested code

Line coverage of `dueclock/core` was 94.5% before this batch and 96.0% partway through it (measured before the last tests were added).

- [x] A47 CLI: key create, list and revoke
- [x] A48 CLI: backup and verify
- [x] A49 CLI: clipboard failure falls back safely
- [x] A50 CLI: vault status and re-key
- [x] A51 CLI: containment and master key
- [x] A52 Server entry point (`main.py`)
- [x] A53 Bank import: PDF text branches
- [x] A54 Bank import: CSV error branches
- [x] A55 Rate feed errors
- [x] A56 Reminders: retry pass
- [x] A57 Reminders: delivery receipts
- [x] A58 Buyer terms: code-sending refusals
- [x] A59 Buyer pages: other refusals
- [x] A60 Owner screen: PDF import errors
- [x] A61 Owner screen: other error returns
- [x] A62 API: remaining error returns
- [x] A63 Reminder routes errors
- [x] A64 Bank routes errors
- [x] A65 Worker
- [x] A66 Other-channel send errors
- [x] A67 Evidence validation errors
- [x] A68 Daily digest branches
- [x] A69 Filing pack branches
- [x] A70 Review pack command
- [x] A71 Preflight warnings
- [x] A72 Scheduler branches
- [x] A73 Reconciliation branches
- [x] A74 Single sign-on errors
- [x] A75 Webhook delivery errors
- [x] A76 Backup errors
- [x] A77 Invoice extraction branches
- [x] A78 Tally parser errors
- [x] A79 Messaging errors
- [x] A80 Small branches: explain, coverage doctor, rule impact
- [x] A81 Database reconnect paths with a fake driver
- [ ] A82 PostgreSQL backup frames (needs a PostgreSQL server; not available here)

## Documents

- [ ] A83 Data model regeneration: not needed, it lists tables and columns only
- [x] A84 Changelog entry for this batch
- [x] A85 Bug entries B-039 to B-042
- [ ] A86 Route docstrings: deferred, the published schema can only be regenerated with the declared FastAPI version
- [x] A87 Full test run and repository checks

## Second batch (B-060 to B-072)
Done: sessions end on key rotation or password reset; adviser account switch; non-ASCII tokens; webhook target checks and DNS retry; both client libraries; five connector data faults and `requeue`; connector requirements in the dependency audit; damaged CSV uploads; erasure held across syncs; a duplicate method removed.

Open:
1. Full test run and repository checks over this batch.
2. Changelog entry for this batch.
3. Erasure: confirm the choice that new invoices for an erased buyer stay on the anonymised record; decide whether old bank narrations, payer VPAs and data-check details need scrubbing; buyers erased before this fix cannot be recognised.
4. Webhooks: delivery resolves the host again after the check (DNS rebinding).
5. Not yet audited: reminder timing and opt-out handling, full export and PostgreSQL backup table coverage, terms-code attempts, proxy client address, billing and owner bot.

## Third batch (2026-12-26)

### Audit: reminders, opt-out and timing

- [x] C01 Quiet hours and Indian-time boundaries on the reminder pass
- [x] C02 One message per buyer per day (G2) across steps, channels, retries and manual sends
- [x] C03 STOP / opt-out honoured on every send path (WhatsApp, SMS, email, fallback, retry, approval queue)
- [x] C04 Opt-out survives re-sync, contact CSV import and a renamed buyer
- [x] C05 Paid, disputed, paused or promised invoices are never reminded, including queued retries and approvals
- [x] C06 Approval given after the invoice was paid does not send

### Audit: exports, backups, erasure

- [x] C07 Full export covers every tenant table (drift test against the schema)
- [x] C08 PostgreSQL backup covers every table (run against the local server, A82)
- [x] C09 SQLite backup and restore round-trip compares every table row for row
- [x] C10 Export zip contains no keys, secrets or password hashes (T-182)
- [x] C11 Every table holding buyer text is covered by erasure (drift test)

### Audit: public and inbound surfaces

- [x] C12 Terms phone code: attempt limit, expiry, reuse, resend throttle
- [x] C13 Proxy client address: spoofed X-Forwarded-For with and without TRUST_PROXY
- [x] C14 Owner bot: unknown phone, unlinked phone, role limits, replayed message
- [x] C15 WhatsApp webhook: signature, replay, unknown message ids, oversized payload
- [x] C16 Exposure scan: email unlock attempts and 24 h expiry
- [x] C17 Privacy request phone code: attempts and enumeration
- [x] C18 Buyer link tokens: expiry, revocation after erasure or deactivate

### Money and dates

- [x] C19 Partial payments plus adjustments never produce negative outstanding
- [x] C20 Settlement and reconcile order independence (property test)
- [x] C21 Leap day, month end and financial-year boundaries through the whole report
- [x] C22 43B(h) year-end flag against payment dates on 31 March / 1 April

### Portability and storage (T-078, T-162)

- [x] C23 SQL audit SQLite vs PostgreSQL: LIKE case, ORDER BY with NULLs and Unicode
- [x] C24 Schema from the previous commit upgrades in place with data kept
- [x] C25 Concurrent sync of the same batch on PostgreSQL

### Performance (T-155..T-159, T-218, T-219)

- [x] C26 Re-sync of 5,000 unchanged records within 10 s
- [x] C27 Page timings at 20,000 invoices; fix the worst (worst 6.4 s at 20,000 on a loaded machine, inside the 10 s budget; nothing changed)
- [x] C28 /v1/invoices default page cap at 20,000 rows (no change: the unpaged answer is the documented default)
- [x] C29 Memory flat over 10,000 requests
- [x] C30 Metrics page size bounded

### Accessibility and pages (T-075, T-129..T-133)

- [x] C31 aria-invalid and message beside the failing field on owner forms
- [x] C32 Long Hindi/Kannada words at 320 px on buyer pages
- [x] C33 Focus-visible and reduced-motion rules asserted
- [x] C34 Heading order on every page
- [x] C35 Browser check of buyer and owner pages at 375 px

### Operations (T-110, T-120, T-83)

- [x] C36 Key-leak incident drill runs the runbook commands
- [x] C37 Optional JSON log lines (DUECLOCK_LOG_JSON=1)
- [x] C38 Stored UTC, shown IST at 18:30 and 23:30 UTC
- [x] C39 Env var defaults match between preflight and docs

### CI and code health

- [x] C40 pyflakes clean and gated in CI (T-168, T-169)
- [x] C41 Coverage floor gate (T-203)
- [x] C42 Changelog check (T-117)
- [x] C43 Remove duplicate tests between audit and sweep files (T-229): checked, no two tests have the same body; nothing removed
- [x] C44 Webhook event catalogue generated into docs with drift test (T-125)
- [x] C45 OpenAPI examples for the most used routes (T-124)

### Structure (only after the above)

- [ ] C46 Split store.py privacy/disputes slice (T-136): held until the uncommitted work is committed, so moves do not bury real changes
- [ ] C47 Split owner_ui.py by area (T-154): held, same reason
- [x] C48 One helper for amount parsing (T-207): owner forms use `form_amount`, bank files use `parse_amount` (different rules); the one page parsing its own now validates like the API (B-097)

### Closing

- [x] C49 Full SQLite and 3 PostgreSQL passes
- [x] C50 BUGS.md, CHANGELOG.md, tracker.md, generated docs updated

## Questions for the reviewer found during the third batch

- **Which year does Section 43B(h) exposure belong to?** The buyer page and `financial_year` use the year of the **due date**. A bill for goods accepted on 25 March and due on 9 April is shown under the following year, although the expense would normally be booked in the earlier one. Not changed: this is a ruling, next to Q3.

## Fourth batch (2026-12-26): areas the first three did not reach
- [x] D01 Re-importing the same bank statement creates no second credit
- [x] D02 One credit cannot be confirmed twice, also by simultaneous requests
- [x] D03 Unmatching a credit restores exactly what it covered
- [x] D04 A payment recorded by hand and then matched from the bank is not counted twice
- [x] D05 An invoice missing from a later Tally sync is noticed, not left open forever
- [x] D06 Tally sync with the same voucher twice in one batch
- [x] D07 Connector parses UTF-16, control characters and Indian number formats
- [x] D08 Connector offline queue: nothing lost or sent twice after a failed upload
- [x] D09 Webhook delivery: two workers never send the same row twice
- [x] D10 Sessions end when a user is disabled, a role changes or a password changes
- [x] D11 Evidence upload: file names cannot inject headers or paths
- [x] D12 Idempotency-Key: a failed first attempt can be retried
- [x] D13 Scheduler lease: two servers never run the same pass
- [x] D14 Interest engine properties: more days never means less interest, a payment never raises it
- [x] D15 Role checks: every owner POST refuses a viewer


## Fifth batch (2026-12-26): feature quality, found by using every screen

### What the walkthrough showed
- [x] E01 No consent: "Next reminder" must say it is waiting for consent, not "due now"
- [x] E02 One money format everywhere: ₹ with Indian grouping (Today page and interest chart say "Rs 920,000")
- [x] E03 Table headings and figures never break inside a word or number (Today: "Outstandi ng")
- [x] E04 Dates never break over two lines
- [x] E05 Interest chart "today" label stays inside the picture
- [x] E06 Today groups the consent task per buyer instead of repeating it per invoice
- [x] E07 A Buyers screen: who owes what, consent state, record or withdraw consent, mobile number on file (contacts are edited in Settings)
- [x] E08 Getting started: the reminders step text matches its state
- [x] E09 Expected-payment sentence reads naturally with little history

### Screens still to walk
- [x] E10 Buyer page in three languages, dispute, promise, goods-received, stop
- [x] E11 Payments with real credits: suggestions, confirm, undo, empty and error states
- [x] E12 Ask, Approvals, Privacy, Team, TReDS, notices, settlement, certificate, evidence
- [x] E13 Phone width for every screen above
- [x] E14 Keyboard only: sign in, find an invoice, record consent, confirm a match
- [x] E15 Light theme contrast on every screen

### Feature completeness
- [x] E16 Search finds by invoice number, buyer and amount; keeps the chosen filter
- [x] E17 Every destructive button asks first and says what it will do
- [x] E18 Every form keeps what was typed when it is refused
- [x] E19 Every empty list says what to do next
- [x] E20 Response times at 5,000 invoices for each owner screen

### Close
- [ ] E21 SQLite and three PostgreSQL passes, commit, push

### Added during the walkthrough
- [x] E22 Buyer tax note speaks of 31 March in the past tense once that date has gone
- [x] E23 "Add a person" defaults to the least powerful role, not owner
- [x] E24 Empty tables span their columns
## Sixth batch (2026-12-26): close the daily loop, then break it on purpose

Order: debug the core first (stateful tests), then build what the daily routine lacks, then walk it again.

### A. Debug: find what example tests cannot
- [x] F01 Stateful random test of the whole system (sync, payments, matches, disputes, promises, consent, reminder runs) with invariants: balance never negative; no message without consent; at most one per buyer per day; nothing to paid/disputed/paused; screens never 500
- [x] F02 Same actions sent twice and in the wrong order (double clicks, back button, stale forms)

### B. The daily follow-up, which has nowhere to be written down today
- [x] F03 A page per buyer: balances, open bills, consent, contacts, everything that happened
- [x] F04 Record a call, visit or message: outcome, note, optional promised date on chosen bills, "call again on"
- [x] F05 Today brings a buyer back on the "call again on" date and shows the last contact
- [x] F06 Edit one buyer's mobile and email; a changed number needs consent again
- [x] F07 New data is in the full export, privacy export and erasure

### C. What the buyer sees
- [x] F08 A closed dispute shows its outcome to the buyer, in their language (draft wording)
- [x] F09 The supplier's short reply to a dispute appears on the buyer's page

### D. Seeing progress
- [x] F10 Trend of outstanding and overdue over time, from the daily snapshots

### E. Trying DueClock before installing the connector
- [ ] F11 Upload open bills as a spreadsheet, only while no Tally sync has ever arrived. Held for the owner: a second way in risks the same bill appearing twice once Tally connects, and widens the product past TallyPrime users

### F. Walk and close
- [x] F12 Walk every new screen at desktop and phone width, keyboard only
- [ ] F13 Full suite, CI with three PostgreSQL passes, push

## Seventh batch (27 Dec)

- [x] G01 Deleting a mistaken note also withdraws the promised date it set
- [x] G02 Repeat guard only on the screens and WhatsApp; the API keeps its Idempotency-Key meaning
- [x] G03 Keyboard only: sign in, find an invoice, record consent, confirm a match
- [x] G04 Walk Ask, Approvals, Privacy, Team, TReDS, notices, settlement, certificate and evidence
- [x] G05 Buyer page and follow-ups under each role, and from another business's account
- [x] G06 Today with thousands of notes stays fast
- [x] G07 Hostile text in notes, replies, names and narrations on every screen and CSV
- [ ] G08 CI green on the last commit, three PostgreSQL passes included
- [x] G09 Statement of account to print or download from the buyer page, and tap to call
- [x] G10 One phone number is one person: daily limit and owner's stop (B-117)
- [x] G11 Indian bank statement layouts; money out never read as money in (B-118, B-119)
- [x] G12 Contacts import matches numbers and names as the sync does (B-120)
- [x] G13 Amounts and dates as banks and people write them (B-121)
- [x] G14 A stop follows the number to renamed or edited records (B-122)
- [x] G15 Owner guide covers the buyer page, one-number rule and bank layouts

## Eighth batch (27 Dec): look for faults where money, law or messages are decided

- [x] H01 Interest engine against a second, independently written calculation over thousands of random bills (already covered by test_xcheck_property)
- [x] H02 Due dates and reminder steps at the edges: midnight IST, leap days, financial year end, the 45-day cap (already covered by test_clock_boundaries and the Indian-date lint)
- [x] H03 Random Tally histories (renames, edits, balances going up and down, bills returning) keep money consistent (test_random_tally_histories found three faults, B-126 to B-128)
- [ ] H04 Bank statement PDFs in the layouts banks print
- [x] H05 Connector: server errors, retries, large ledgers, odd characters; it never writes to Tally (crash and outage tests added)
- [x] H06 Many requests at once: confirm, assign, sync and run reminders together (test_credit_races)
- [x] H07 Full export holds everything needed to read the books without DueClock (test_export_coverage; reminders now carry the number messaged)
- [x] H08 Matching never suggests more than is owed, and prefers the invoice named (test_suggestions_never_overspend)
- [x] H09 Every owner error message says what to do next (test_flash_wording)
- [ ] H10 Full suite, CI green including PostgreSQL, final report
- [x] H11 Bring the unmerged side-branch fixes and tests onto this branch (one was a script injection)

## Ninth batch (27 Dec): the open risks, each taken as far as code and research can

Wrong interest already saved
- [x] I01 Find saved payments inferred from Tally that exceed what Tally shows as paid, and remove the excess (preview first, audited)
- [x] I02 Find inferred payments that match a re-pricing of the bill, and list them for the owner to decide
- [x] I03 Show the owner which invoices are affected

Legal questions (a qualified person decides; this prepares the decision)
- [x] I04 For each open ruling: the question, the law's words with sources, both readings, what the code does now, the rupee effect on an example
- [x] I05 A form the reviewer fills in that the program accepts as it is

Hindi and Kannada
- [x] I06 Second reading of every buyer-facing string for meaning, politeness and placeholders
- [x] I07 A side-by-side sheet for a native speaker to approve line by line

Tally advances and overpayments
- [x] I08 Check the Dr/Cr assumption against Tally's published XML behaviour (main rule confirmed; advance-only reports and On Account receipts still need a real export)
- [x] I09 A command the owner runs on their own export that shows how each row was read

Public repository and the deployed site
- [x] I10 For every security entry in BUGS.md, whether `main` has the fault
- [x] I11 Fixes for those on a branch from `main`, ready to merge (merging deploys, so the owner decides; branch hotfix/main-security)

Close
- [ ] I12 Full suite, CI green, report of what still needs a person

## Tenth batch (27 Dec): audit by area, then fix

Audits (each fault must be reproduced before it counts)
- [x] J01 Money and dates: the same invoice gives the same figures on every screen, export and certificate
- [x] J02 Sign-in, roles, advisers, tenant separation, links, webhooks, uploads, workflows
- [x] J03 Consent, reminders, STOP, erasure and retention
- [x] J04 Connector, sync, bank import and SDKs with untidy real-world input
- [x] J05 Every owner and buyer screen, used as an accountant and a buyer would

Fixes
- [x] J06 Fix each confirmed fault with a test that fails without it
- [x] J07 Carry to the hotfix branch any of them that `main` also has and that matter for security, consent or money
- [x] J08 The hotfix deploys only after its tests pass

Close
- [ ] J09 Full suite on SQLite and PostgreSQL, CI green on both pull requests
- [ ] J10 Report what was fixed and what still needs a person

Not done in this batch
- Connector changes are untried on a real TallyPrime, and for a Windows user without admin rights


## Eleventh batch (27 Dec): what the tenth left open

- [x] K01 Every owner form keeps what was typed after a rejected entry
- [x] K02 `main`: a receipt already in Tally is not deducted again by a bank match
- [x] K03 `main`: a stop survives a renamed ledger or a moved number (B-122)
- [x] K04 Windows parts of the connector run in CI on a real Windows machine
- [ ] K05 Full suite on SQLite and PostgreSQL, CI green on both pull requests
- [ ] K06 Report what only a person or real equipment can check (TallyPrime, bank PDFs, reviewers, live providers)
