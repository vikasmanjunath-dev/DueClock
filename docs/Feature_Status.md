# Feature status

Generated 2026-11-30 by scripts/export_tracker_md.py from scripts/make_roadmap_tracker.py. Do not edit by hand.

## Features

| ID | Phase | Priority | Status | Feature | Limits and notes |
|---|---|---|---|---|---|
| F-001 | P0 | P0 | IN_PROGRESS | Reviewer ruling intake | All 8 review flags resolve to a stored ruling; every changed expectation is traceable to a pack row. |
| F-002 | P0 | P0 | IN_PROGRESS | Dated RBI bank-rate feed | Rows verified against RBI notifications from 2006 to date; RATE_TABLE_UNCONFIRMED cleared. |
| F-003 | P0 | P0 | IN_PROGRESS | Real-Tally matrix | 5+ real fixtures replay green. Done: TallyPrime 7.2 Educational (VM). |
| F-004 | P0 | P0 | DONE | Read credit periods from Tally | Real TallyPrime 7.2 fixture: a 45-day bill yields agreed_credit_days=45 (BILLDUE minus bill date). Owner screen prefills the agreement with Tally terms and says |
| F-005 | P0 | P0 | BLOCKED | Always-on host, backups, restore drill | Server up 30 days; one restore from backup rehearsed and timed. |
| F-006 | P0 | P0 | DONE | Independent interest cross-check | 3,000 random cases agree per run (hypothesis); a planted pro-rata mutant is caught. |
| F-007 | P0 | P0 | DONE | Secret hygiene | Built 2026-11-19: scoped keys (connector/read/full) with expiry and revoke, log redaction, secret scanner and CI workflow; all tested. CI workflow not yet run o |
| F-008 | P0 | P1 | IN_PROGRESS | Day-1 onboarding wizard | Built 2026-11-19: onboarding.py checklist computed from real state (GET /v1/onboarding, /app/start, dashboard banner). Buyer mobiles and emails can now be loade |
| F-009 | P0 | P0 | TODO | Windows installer build, sign, smoke test, auto-update | Clean-PC install, run, update and uninstall pass; SMOKE_TEST.md all green. |
| F-010 | P0 | P0 | IN_PROGRESS | Language and tax-text review workflow | Built 2026-11-19: review ledger tied to a hash of the exact text, production gate for buyer pages and WhatsApp, reviewer sheet export. Needs native and tax sign |
| F-011 | P1 | P1 | DONE | Evidence vault | Built 2026-11-19: upload (API base64 or owner screen), 5 MB and type limits with magic-byte check, dedupe by hash, audit entries, zip bundle with hashed manifes |
| F-012 | P1 | P1 | IN_PROGRESS | Delivery-date proof from e-way bill / e-invoice | Not built: official GSP or portal fetch (needs an account); checking against a real portal export or a real printed e-way bill (field names follow the published NIC schema, label wording is from memory of the printed form); scanned bills (no OCR); transporter  |
| F-013 | P1 | P1 | DONE | Tamper-evident audit log | Built 2026-11-19: hash-chained audit entries per tenant, verify via API (/v1/audit/verify) and CLI audit-verify, saved anchor detects a cut-back tail. Anchors a |
| F-014 | P1 | P1 | DONE | Signed calculation certificate | Built 2026-11-19: certificate JSON + printable page with the exact rate rows and rulings; verify recomputes offline; edits, forged signatures and engine changes |
| F-015 | P1 | P1 | DONE | Rule versioning and time travel | Built 2026-11-19: rules.py (effective-dated rule sets chosen by supply date), ruleset_id on every result, impact.py and POST /v1/impact diff a proposed rate tab |
| F-016 | P1 | P1 | DONE | What-if and settlement calculator | Built 2026-11-19: settlement.py, POST /v1/invoices/{id}/settlement and an owner What-if page: full settlement with interest waiver and early-payment discount, p |
| F-017 | P1 | P1 | IN_PROGRESS | Part payments, credit notes, advances, TDS | Built 2026-11-19: owner-screen form to add, replace and remove adjustments with real dates (guessed Tally dates flagged); dated adjustments (bank matches exact, |
| F-018 | P1 | P1 | DONE | Per-invoice UPI payment link and QR | Built 2026-11-19: upi.py: payment link with reference (DCxxxxxx) in the note and transaction reference, inline QR (decodes back to the link), and the matcher re |
| F-019 | P1 | P1 | IN_PROGRESS | Bank statement auto-match | Benchmark met on synthetic credits (99% top-1, 0 wrong auto-confirms over 5 seeds). PDF statements with a text layer added 2026-11-30 (running-balance direction |
| F-020 | P1 | P2 | TODO | Account Aggregator bank feed | Sandbox feed reconciles a test account. |
| F-021 | P1 | P1 | IN_PROGRESS | Multi-channel cadence | Built 2026-11-19: SMS and email senders, per-buyer preferred channel and channel consent, fallback to the next channel after a permanent failure, one message pe |
| F-022 | P1 | P2 | IN_PROGRESS | Send-time and tone optimiser | Built 2026-11-19: read-time capture from WhatsApp receipts, learned preferred hour per buyer, 50/50 holdout by buyer and a report comparing the two groups. Whet |
| F-023 | P1 | P1 | IN_PROGRESS | Promise-to-pay engine | Built 2026-11-19: promise reliability per buyer (kept or broken after a 2-day grace, softened toward a neutral 60% start) feeds the cash forecast, the worklist  |
| F-024 | P1 | P1 | IN_PROGRESS | Inbound WhatsApp assistant for buyers | Not built: native review of that wording; voice notes and images; free-text understanding beyond the intents; tested on live WhatsApp. |
| F-025 | P1 | P1 | IN_PROGRESS | Dispute workflow | Not built: the buyer seeing the outcome the supplier chose; a back-and-forth message thread; Hindi and Kannada lines are unreviewed drafts. |
| F-026 | P1 | P1 | DONE | Statement of account | Built 2026-11-19: /p/{token}/statement (open and recently paid invoices of that buyer, total, CSV with formula-injection guard, reconciliation note to the owner |
| F-027 | P1 | P1 | IN_PROGRESS | E-acceptance of credit terms | Not built: wording reviewed by a lawyer; a live test of the code delivery; Hindi and Kannada versions; signing by a named authorised person. |
| F-028 | P1 | P1 | DONE | Goods-received acknowledgement | Built 2026-11-19: buyer confirms the receipt date on the invoice page; stored as acceptance date and shown in History; changes the clock only if ruling Q1 is us |
| F-029 | P2 | P2 | IN_PROGRESS | Payment-delay prediction | Built 2026-11-19: predict.py (conditioned, portfolio-shrunk empirical delay distribution), GET /v1/predictions, expected-payment line on the invoice page, workl |
| F-030 | P2 | P2 | IN_PROGRESS | Daily collection worklist | Built 2026-11-19 with rules (not prediction): ranked list with a reason per item, on the dashboard, a Today page and GET /v1/worklist. Still needed: an owner ju |
| F-031 | P2 | P2 | IN_PROGRESS | 13-week cash forecast | Built 2026-11-19: forecast.py (seeded simulation, weekly expected and 10-90% range, promise handling), GET /v1/forecast, Insights table; calibrated on synthetic |
| F-032 | P2 | P2 | DONE | DSO, ageing, concentration analytics | Built 2026-11-19: ageing, DSO, concentration, buyer league (API /v1/analytics, owner Insights page, CSV). No time-series trend or drill-down yet. |
| F-033 | P2 | P2 | DONE | Section 43B(h) year-end planner | Built 2026-11-19: year-end position per invoice and buyer (past limit, crosses by 31 March, within) with countdown, on the Insights page and API. Buyer-side pay |
| F-034 | P2 | P2 | DONE | Tally anomaly detection | Built 2026-11-19: changed amount, reversed payment, changed date/number/buyer, future-dated, late entry, duplicate suspects and reused numbers; deduplicated fin |
| F-035 | P2 | P3 | IN_PROGRESS | Guard-railed message drafting | Not built: a language-model drafter; languages other than English; checks for subtle tone problems a person would see (these are word lists, not understanding). |
| F-036 | P2 | P3 | IN_PROGRESS | Document extraction | Built 2026-11-23 (API and invoice screen), text only, no OCR and no model: purchase orders, challans, agreements and proof-of-delivery papers uploaded as text f |
| F-037 | P2 | P3 | IN_PROGRESS | Natural-language questions | Not built: free-form questions beyond the intent list, follow-ups that combine filters, Kannada phrasing, voice. |
| F-038 | P2 | P2 | IN_PROGRESS | Plain-language explanation of every calculation | Not built: review of the wording by an accountant (acceptance asks for 15 reviewed lines); translations. |
| F-039 | P3 | P2 | TODO | More accounting connectors | 3 connectors pass the conformance suite. |
| F-040 | P3 | P2 | IN_PROGRESS | Connector SDK and conformance suite | Not built: a second real connector verified against a real export; a connector marketplace; the stated one-day goal is untested with an outside developer. |
| F-041 | P3 | P2 | IN_PROGRESS | GST portal checks | Not built: GST portal status lookups (active, cancelled, registration date), PAN check against the buyer. |
| F-042 | P3 | P3 | IN_PROGRESS | Opt-in Tally write-back | Built 2026-11-23, API only and off unless DUECLOCK_TALLY_EXPORT=1: dry-run list of interest vouchers (new interest only, never repeated), a batch recorded and a |
| F-043 | P3 | P3 | IN_PROGRESS | TReDS invoice package | Built 2026-11-22: eligibility check for open invoices (undisputed, not due within 7 days, tenor within 120 days, valid buyer and own GSTIN, Udyam number, proof  |
| F-044 | P3 | P2 | IN_PROGRESS | Public API v2, webhooks, SDKs, sandbox | Built 2026-11-19: signed outbound webhooks with retries and SSRF guards, per-key rate limit, Python and JavaScript SDKs, sandbox tenant, OpenAPI export, Integra |
| F-045 | P3 | P3 | IN_PROGRESS | Digests and sheets | Not built: Google Sheets sync, WhatsApp digest. Weekly Monday report added 2026-11-23 (opt-in, compares today's totals with the daily snapshot a week earlier; says so when there is no history). |
| F-046 | P3 | P2 | IN_PROGRESS | RBAC, multi-user, maker-checker, SSO | Not built: live test against a real provider (Google, Entra, Okta); SAML; automatic account creation from the provider; the notice templates the approvals were meant for (F-060). |
| F-047 | P3 | P2 | IN_PROGRESS | Accountant console | Not built: other bulk actions (deliberately: nothing that sends messages or changes money records in bulk). |
| F-048 | P3 | P2 | IN_PROGRESS | DPDP Act compliance engine | Not built: lawyer-reviewed notice wording; confirmation by any channel other than the phone on file; escalation steps beyond the overdue flag. Grievance register CSV added 2026-11-24 (every request with deadline, days to close, answered in time, days late now; |
| F-049 | P3 | P2 | IN_PROGRESS | Observability | Not built: distributed traces; a hosted dashboard and paging service (needs an account); SMS or pager delivery; cleanup of snapshot files from long-dead processes beyond a day (they stop counting after a day). |
| F-050 | P3 | P2 | IN_PROGRESS | Encryption and key management | Not built: cloud key service (KMS); PostgreSQL customers in the archive (use the host's backups or pg_dump); upload to cloud storage. |
| F-051 | P3 | P2 | IN_PROGRESS | Scale-out jobs and scheduler | Not built: a job queue for work other than the scheduled passes; connections to PostgreSQL are now bounded (shared set per database, 2026-11-30); load test on PostgreSQL with real hosting; WhatsApp provider rate limits; the 1,000-customer test has not run agai |
| F-052 | P3 | P2 | IN_PROGRESS | Migrations and feature flags | Not built: canary routing, migration under load test. |
| F-053 | P4 | P2 | IN_PROGRESS | Owner PWA | Not built: offline read (could be opt-in), push notifications, voice note to promise or dispute; installability and 3G behaviour not measured on a real phone or with Lighthouse. |
| F-054 | P4 | P3 | IN_PROGRESS | WhatsApp owner bot | Not built: voice notes in Hindi or Kannada; tested against live WhatsApp (no live account); WhatsApp's own message templates for owner-initiated alerts outside the 24-hour window; marking an invoice paid beyond a recorded payment. |
| F-055 | P4 | P3 | TODO | More languages | Each language reviewed and snapshot-tested. |
| F-056 | P4 | P3 | IN_PROGRESS | Accessibility and low bandwidth | Not built: a human audit with a screen reader; voice readout; a manual keyboard walk-through; larger text on buyer pages is built (F-055). |
| F-057 | P4 | P3 | DONE | Interest clock visual and board report | Built 2026-11-19: interest-clock chart on the invoice page (inline SVG) and a printable Receivables report (/app/report, GET /v1/report) with the basis block. S |
| F-058 | P5 | P3 | TODO | Verified-invoice network | k-anonymity test; no buyer identifiable. |
| F-059 | P5 | P3 | IN_PROGRESS | Filing pack for the facilitation council | Built 2026-11-19: filing pack zip per buyer (GET /v1/buyers/{id}/filing-pack, owner link): invoices, certificates, evidence, reminder and buyer-activity logs, r |
| F-060 | P5 | P3 | IN_PROGRESS | Reviewed notice generator | Not built: lawyer sign-off (the acceptance test); Hindi and Kannada; sending the notice; delivery proof of service. |
| F-061 | P5 | P3 | IN_PROGRESS | Benchmarks | Not built: any real data (no customers yet, so no benchmark exists today); protection against several colluding joiners (a statistical guarantee such as differential privacy); a legal review of the sharing consent wording. |
| F-062 | P5 | P3 | TODO | Buyer-side mode | Buyer sees every payable with deadline and exposure. |
| F-063 | P5 | P3 | IN_PROGRESS | Industry packs | Not built: seasonality in the forecast, sector payment benchmarks (need real customers), more sectors. |
| F-064 | P1 | P1 | DONE | Mutation tests and decision tables | Built 2026-11-19: scripts/mutate_clock.py 24 mutants, 100% killed; reviewer-readable decision table (tests/core/decision_table_due_days.csv) drives 46 generated |
| F-065 | P1 | P2 | IN_PROGRESS | Rules-as-code documentation | Not built: reviewer sign-off per rule. |
| F-066 | P1 | P1 | DONE | Coverage doctor | Built 2026-11-19: coverage_doctor explains each reason with a fix; shown on the owner invoice page and in the API (coverage_doctor). |

## Pending items (owner or engineering)

| ID | Item | Detail | Owner | Status |
|---|---|---|---|---|
| P-01 | Customer-PC real Tally check | Run RUN_TALLY_CHECK.bat on a customer PC. | Owner | Open |
| P-02 | Native and CA review | Hindi and Kannada text; tax and MSMED sentences; sign the reviewer pack. | Owner | Open |
| P-03 | WhatsApp go-live | Meta credentials, webhook, template approvals. | Owner | Open |
| P-04 | Always-on host | Pick a no-card host and deploy; see F-005. | Owner | Blocked |
| P-05 | Windows installer test | Build, install and smoke on a real PC; see F-009. | Owner | Open |
| P-06 | Rotate exposed database password | If not done. | Owner | Open |
| P-07 | Set live customer's supplier profile | In Settings. | Owner | Open |
| P-08 | Clean local data and old app | Remove data/tenants/3d793795566e4639.db; optional fly apps destroy dueclock. | Owner | Open |
| P-09 | Delete Windows test VM | 64 GB in UTM, blank-password account tester. | Owner | Open |
| P-10 | save-profile message | Say 'run setup first' when no config exists. Done 2026-11-23: tally-check --save-profile with no config prints 'Nothing saved ... Run setup first'. | Engineering | Done |
| P-12 | Upgrade web framework pins | fastapi is pinned below 0.116, which keeps Starlette below 0.42; advisories (from memory, verify with pip-audit) say Starlette before 0.40 has a multipart parsing DoS and before 0.47.2/0.49.1 has upload and Range-header DoS issues. Installed: fastapi 0.115.0, starlette 0.38.6. Needs permission to download newer packages, then the full suites. Mitigation already in: body size limits on /p/ and /app/. | Engineering | Blocked: needs a package download |
| P-11 | Credit period in Tally import test | Find the import field so the VM test covers credit days; see F-004. | Engineering | Open |
| P-12 | Bank-rate history | Verify all rows; see F-002. | Engineering | In progress |
