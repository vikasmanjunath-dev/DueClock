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
