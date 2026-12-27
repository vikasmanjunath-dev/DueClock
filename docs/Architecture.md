# Architecture

DueClock tells a micro or small manufacturer, using TallyPrime, which customers owe them money, what the law says is due and what interest has built up, and nudges the customer to pay. It never writes to the customer's books.

## Parts

| Part | Where | What it does |
|---|---|---|
| Tally connector | `dueclock/connector/` | Runs on the customer's Windows PC. Reads outstanding bills from TallyPrime over its local HTTP/XML port (read-only by construction), keeps a durable queue, uploads changes to the cloud over HTTPS with an API key. |
| Cloud core | `dueclock/core/` | FastAPI application: ingest, statutory clock, reconciliation, reminders, buyer pages, owner screen, free exposure scan. |
| Statutory engine | `clock.py`, `rules.py`, `rulings.py`, `adjustments.py`, `rates.py` | Pure functions, no I/O. Due date, interest, coverage, review flags, a rule trace on every result. |
| Matching | `matching.py`, `bank_import.py`, `reconcile.py`, `upi.py` | Turns bank credits into suggested invoice payments; a person confirms. |
| Reminders | `reminders.py`, `cadence_plan.py`, `messaging.py`, `channels.py`, `templates.py`, `i18n.py` | Five-step cadence, opt-in only, quiet hours, one message per step, WhatsApp with SMS and email fallback. |
| Trust layer | `certificate.py`, `evidence.py`, `auditchain.py`, `coverage_doctor.py`, `impact.py`, `settlement.py` | Recomputable calculation certificates, evidence bundles, tamper-evident audit log, explanations, what-if tools. |
| Insight | `webhooks.py`, `sandbox.py`, `rbac.py`, `passwords.py`, `sendtime.py`, `analytics.py`, `promises.py`, `filing_pack.py`, `predict.py`, `forecast.py`, `onboarding.py`, `worklist.py`, `anomalies.py`, `charts.py`, `report.py` | Ageing, DSO, buyer league, year-end position; ranked daily worklist (rules, not prediction); Tally data-quality checks; inline SVG charts; board report. |
| Storage | `store.py` | SQLite or PostgreSQL behind one small wrapper; control database (API keys, tenants, scans) kept apart from customer data. |

## Data flow

1. The connector asks Tally for Bills Receivable, hashes each bill, and sends only changes (`POST /v1/connector/sync`). Bills that vanish are reported settled unless too many vanish at once (the run is held for confirmation).
2. The core validates and upserts invoices idempotently. A drop in a bill's balance that no bank match explains is recorded as an approximate payment on the day it was seen.
3. Evaluating an invoice builds the facts (invoice, supplier, adjustments), picks the rule set by supply date, applies reviewer rulings, and returns a result with flags and a trace.
4. Bank statements are imported as credits; the matcher scores suggestions (invoice number, payment reference `DCxxxxxx`, amount, TDS tolerance, payer name); confirming one records a dated payment and stops reminders at once, before Tally shows it.
5. The reminder engine runs on a schedule (in-process or by cron route). For each due step it claims `(invoice, step)` in the database first, then sends on the best usable channel; a permanent failure falls back to the next channel on the same claimed step.
6. The buyer opens a signed, expiring link: invoice, amount, UPI pay button and QR, promise-to-pay and dispute forms, in English, Hindi or Kannada (Hindi and Kannada only after review sign-off in production).

## Design rules

- **Read-only on the customer's books.** Every Tally request passes `assert_read_only`; import, alter, delete and `ACTION` attributes are refused before any socket opens.
- **Rules engine, not a language model.** Numbers come from deterministic code with a trace. Anything legally undecided is a review flag and, where a reviewer can decide it, a ruling parameter (`rulings.py`).
- **Open questions stay visible.** Undecided rulings keep today's behaviour and its flag; a decided ruling changes the engine and clears the flag; each result carries `ruling_ref` and `ruleset_id`.
- **Idempotent everywhere.** Sync upserts by Tally GUID; reminder steps are unique per invoice; evidence is unique per file hash; the audit log is a hash chain.
- **Tenant isolation in code.** Every repository method filters on `tenant_id`; tests run identical data for two tenants. PostgreSQL adds row-level security and removes access for `anon` and `authenticated`.

## Deployment shapes

One process serves everything (`python -m dueclock.core.cli serve`, or the `Dockerfile`). The reminder scheduler runs in-process (`DUECLOCK_SCHEDULER=1`) or is triggered by `GET /v1/cron/reminders` with a secret. Databases: SQLite files (development, small pilots) or PostgreSQL (`?schema=` in the URL; shared schema for all tenants or one per tenant; control plane in its own schema). See `Operations_Runbook.md`.

## What is not built or not verified

- Hosting that stays up without a card; the Windows installer on a clean PC; live WhatsApp, SMS and SMTP providers; real bank statements beyond synthetic tests; Hindi and Kannada review; every Tally release other than TallyPrime 7.2 (Educational, in a VM).
- The status of every feature is in `blueprint/20_Product_Roadmap_Tracker.xlsx`.

## Module map (`dueclock/core`)
One line per module, from its own description; `tests/core/test_architecture_doc.py` fails when a module is missing.

- `__init__.py` DueClock core
- `a11y.py` Automated accessibility checks for the pages DueClock serves (F-056)
- `adjustments.py` Part payments, credit notes, TDS and advances inside the interest calculation (F-017).
- `alerting.py` Alert delivery (F-049)
- `analytics.py` Receivables analytics (F-032) and the year-end planner (F-033).
- `anomalies.py` Data-quality checks on what Tally sends (F-034).
- `api.py` FastAPI router for the core product (/v1).
- `auditchain.py` Tamper-evident audit log (F-013)
- `backup.py` Encrypted backups and a disaster-recovery drill (F-050).
- `bank_import.py` Bank statement import
- `bank_routes.py` Bank credits and matching
- `benchmarks.py` Sector benchmarks (F-061)
- `breach.py` Breach response aid (F-048)
- `buyer_assistant.py` Inbound WhatsApp assistant for buyers (F-024).
- `buyer_page.py` Buyer page
- `buyer_routes.py` Public buyer pages (capability links, no login)
- `cadence_plan.py` Reminder planner
- `certificate.py` Signed calculation certificate (F-014)
- `channels.py` Reminder channels beyond WhatsApp (F-021)
- `charts.py` Inline SVG charts (no scripts, no external files, so the strict Content-Security-Policy stays intact).
- `cli.py` Command line
- `clock.py` Statutory-clock engine
- `contacts_import.py` Bulk contact details for buyers
- `coverage_doctor.py` Coverage doctor (F-066)
- `csvsafe.py` One spreadsheet formula guard for every CSV the product writes
- `digest.py` Daily digest and receivables sheet (F-045).
- `disputes.py` Dispute lifecycle (F-025)
- `envcfg.py` Numeric settings from the environment.
- `evaluation.py` Evaluate one stored invoice row with the clock engine (shared by the API and the reminder engine).
- `evidence.py` Evidence vault logic (F-011)
- `ewaybill.py` Delivery-date proof from an e-way bill or e-invoice file (F-012)
- `explain.py` Plain-language explanation of a clock result (F-038).
- `export_all.py` Everything a business owns, in one zip of spreadsheets (T-061)
- `extract.py` Reads fields out of an uploaded purchase order, delivery challan, agreement or proof of delivery (F-036).
- `filing_pack.py` Filing pack (F-059)
- `flags.py` Feature flags and staged rollout (F-052).
- `forecast.py` 13-week cash forecast (F-031)
- `gstin.py` GSTIN checks (F-041), offline
- `http_extras.py` Small response behaviours kept out of api.py
- `i18n.py` Buyer-page and WhatsApp-template text in English, Hindi and Kannada.
- `impact.py` Change-impact report (F-015)
- `ingest.py` Idempotent connector sync
- `language_review.py` Review ledger for Hindi and Kannada text (F-010).
- `limits.py` Sane bounds for money typed or synced into the product.
- `main.py` ASGI entry point
- `matching.py` Payment matching
- `messaging.py` Message senders
- `names.py` One key for one buyer (T-082): the same name typed on two systems must match.
- `metrics.py` Metrics, SLOs and alert rules (F-049).
- `migrations.py` Versioned database migrations (F-052).
- `notices.py` Notice generator (F-060)
- `oidc.py` Single sign-on with OpenID Connect (F-046).
- `onboarding.py` First-day checklist (F-008)
- `owner_bot.py` WhatsApp owner bot (F-054)
- `owner_pages.py` Owner screen pages
- `owner_ui.py` Owner screen routes (/app)
- `packs.py` Industry presets (F-063)
- `paging.py` Cursor paging for list endpoints (T-122).
- `passwords.py` Password hashing for owner-screen users (F-046)
- `pdfwrite.py` A small deterministic PDF writer for printed notices (F-060)
- `pgbackup.py` Encrypted PostgreSQL backups that stream (F-050)
- `pinned.py` Deliver to the address that was checked (T-163).
- `policy.py` Guard-rails for anything DueClock drafts or a person edits before it goes to a buyer (F-035).
- `polish.py` Last pass over a finished page, so every screen gets the same dates, confirmations and table labels.
- `predict.py` Payment-delay model (F-029)
- `preflight.py` Deployment preflight
- `privacy.py` Personal-data handling for buyers (F-048)
- `promises.py` Promise reliability (F-023)
- `pwa.py` Installable owner app (F-053)
- `questions.py` Plain-language questions about receivables (F-037).
- `rate_feed.py` RBI Bank Rate checker and confirmation workflow (F-002).
- `rates.py` Dated RBI bank-rate table.
- `rbac.py` Roles for the owner screen (F-046).
- `reconcile.py` Reconciliation service
- `redact.py` Keeps secrets and personal data out of logs (F-007, F-048)
- `reminder_routes.py` Consent, pause and reminders (/v1), plus the SMS and WhatsApp delivery-receipt webhooks and the buyer and owner WhatsApp assistants that share their h
- `reminders.py` Reminder engine
- `report.py` Board report (F-057)
- `reqid.py` Request id (T-119)
- `review_pack.py` Reviewer test pack
- `rule_index.py` Rules as code, indexed (F-065).
- `rules.py` Effective-dated statutory parameters (F-015).
- `rulings.py` Reviewer rulings that drive the statutory engine (F-001).
- `sandbox.py` Sandbox tenant (F-044)
- `scan.py` Year-end exposure scan (buyer side)
- `scan_ui.py` Public exposure-scan pages (/exposure-scan) and the API-key JSON scan (POST /v1/scan).
- `scheduler.py` Optional in-process reminder scheduler (DUECLOCK_SCHEDULER=1), so no host-specific cron job is needed.
- `schemas.py` Request bodies of the /v1 API (pydantic models), shared by api.py and the route modules split out of it.
- `sendtime.py` Send-time optimiser (F-022)
- `settlement.py` Settlement and what-if calculator (F-016)
- `site_info.py` Who runs this installation, shown on public pages.
- `store.py` Storage
- `synthetic.py` Synthetic checks (F-049)
- `tally_parse.py` Tally XML and export parsing.
- `tally_repair.py`: find and remove payments an earlier build inferred wrongly from Tally balances.
- `tally_vouchers.py` Tally voucher files for the accountant to import by hand (F-042).
- `templates.py` WhatsApp template registry.
- `theme.py` The one source of UI colour, spacing, radius and target-size tokens, shared by the owner and buyer pages.
- `jsonlog.py` Optional JSON log lines (T-120)
- `buyer_record.py` One page per buyer: balances, contact, consent, follow-up notes, history
- `buyers_screen.py` The Buyers screen: balances and consent per buyer
- `money.py` One way to write rupees, with Indian grouping
- `clientip.py` The visitor's address behind a host's proxy (B-091)
- `tokens.py` Signed, expiring link tokens for the buyer page.
- `treds.py` TReDS invoice package (F-043)
- `upi.py` UPI pay link, QR code and payment reference (F-018).
- `validate.py` Validation of the seller's own business profile (what the statutory clock depends on).
- `vault.py` Field-level encryption for personal data and secrets (F-050).
- `webhooks.py` Outbound webhooks (F-044)
- `worker.py` Stand-alone scheduler worker (F-051)
- `worklist.py` Daily collection worklist (F-030)
