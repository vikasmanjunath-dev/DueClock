# API reference

Generated from the running application by `scripts/make_docs.py`. Authentication: header `X-API-Key` (a tenant key; see `Security.md` for scopes). `connector` keys reach only `/v1/connector/*`; `read` keys may only GET.

## Public and health

| Method | Path | What | Body fields (* required) | Query |
|---|---|---|---|---|
| `GET` | `/exposure-scan` | Scan Form | - | - |
| `POST` | `/exposure-scan` | Scan Run | - | - |
| `GET` | `/exposure-scan/r/{sid}` | Scan Result | - | - |
| `GET` | `/exposure-scan/r/{sid}/csv` | Scan Csv | - | - |
| `POST` | `/exposure-scan/r/{sid}/delete` | Scan Delete | - | - |
| `POST` | `/exposure-scan/r/{sid}/unlock` | Scan Unlock | - | - |
| `GET` | `/p/{token}` | Buyer Page | - | `done` |
| `POST` | `/p/{token}/dispute` | Buyer Dispute | - | - |
| `POST` | `/p/{token}/dispute/file` | The buyer adds a photo or paper to a dispute they raised (F-025): few small files of safe types, only while the dispute is open, stored as evidence for the supplier. | - | - |
| `GET` | `/p/{token}/privacy` | Buyer Privacy | - | `done` |
| `POST` | `/p/{token}/privacy` | A buyer's data-protection request: access, correction, erasure, or stop reminders. 'Stop reminders' takes effect at once; the others wait for the owner (30 days). | - | - |
| `GET` | `/p/{token}/privacy/verify` | Buyer Privacy Verify | - | `rid`, `err` |
| `POST` | `/p/{token}/privacy/verify` | Buyer Privacy Verify Post | - | - |
| `POST` | `/p/{token}/promise` | Buyer Promise | - | - |
| `POST` | `/p/{token}/received` | The buyer confirms the day the goods arrived. Stored as the acceptance date (evidence); it changes the clock only if a reviewer rules Q1 'use_acceptance'. | - | - |
| `POST` | `/p/{token}/recon` | Buyer Recon | - | - |
| `GET` | `/p/{token}/statement` | Buyer Statement | - | `done` |
| `GET` | `/p/{token}/statement.csv` | Buyer Statement Csv | - | - |
| `GET` | `/p/{token}/terms` | Buyer Terms | - | `ok` |
| `POST` | `/p/{token}/terms` | Accept the open offer: needs a name and the tick; recorded with time and fingerprints and becomes the written agreement from today. | - | - |
| `POST` | `/p/{token}/terms/code` | Send a one-time code to the buyer's phone on file. The page never shows the number, only its last four digits. | - | - |
| `GET` | `/v1/health` | Health | - | - |
| `GET` | `/v1/ready` | Readiness for load balancers: is the control database reachable? (/v1/health only says the process is up.) | - | - |
| `POST` | `/v1/scan` | Api Scan | `format`, `text`, `rows`, `as_of`, `default_agreed_days` | - |

## Connector

| Method | Path | What | Body fields (* required) | Query |
|---|---|---|---|---|
| `GET` | `/v1/connector/ping` | Ping | - | - |
| `POST` | `/v1/connector/sync` | Sync | `connector_version`*, `tally_version`, `os`, `records`* | - |

## Invoices and buyers

| Method | Path | What | Body fields (* required) | Query |
|---|---|---|---|---|
| `GET` | `/app/clients/invoices.csv` | Every overdue invoice of every client the adviser may act for, worst first, in one sheet. Each client's own audit log records that its data was exported. | - | - |
| `GET` | `/app/invoices/{invoice_id}` | Invoice | - | - |
| `POST` | `/app/invoices/{invoice_id}/agreement` | Act Agreement | - | - |
| `POST` | `/app/invoices/{invoice_id}/dispute/resolve` | Act Resolve | - | - |
| `POST` | `/app/invoices/{invoice_id}/extractions/{extraction_id}/decide` | Act Extraction | - | - |
| `GET` | `/app/invoices/{invoice_id}/filing-pack` | Filing Pack Download | - | - |
| `POST` | `/app/invoices/{invoice_id}/link` | Act Link | - | - |
| `POST` | `/app/invoices/{invoice_id}/link/revoke` | Act Revoke | - | - |
| `POST` | `/app/invoices/{invoice_id}/optin` | Act Optin | - | - |
| `POST` | `/app/invoices/{invoice_id}/pause` | Act Pause | - | - |
| `POST` | `/app/invoices/{invoice_id}/terms` | Act Terms Offer | - | - |
| `POST` | `/app/invoices/{invoice_id}/terms/withdraw` | Act Terms Withdraw | - | - |
| `POST` | `/v1/buyers/contacts/import` | Match a CSV of buyer names with mobile numbers and emails to known buyers. Preview by default; apply only with ``apply: true``. Never opts anyone in to reminders. | `text`*, `apply`, `overwrite` | - |
| `PUT` | `/v1/buyers/{buyer_id}/agreement` | Set Agreement | `has_written_agreement`*, `agreed_days` | - |
| `PUT` | `/v1/buyers/{buyer_id}/contact` | Email address, preferred reminder channel and the channels the buyer agreed to (sms, email). WhatsApp consent is the existing opt-in. | `email`, `preferred_channel`, `consent_channels` | - |
| `GET` | `/v1/buyers/{buyer_id}/filing-pack` | Zip dossier of a buyer's overdue invoices for a practitioner (NOT the official application form): calculations, evidence, reminders, activity, readiness checklist, hashes. | - | - |
| `PUT` | `/v1/buyers/{buyer_id}/language` | Set Language | `language`* | - |
| `PUT` | `/v1/buyers/{buyer_id}/opt-in` | Opt In | `source`* | - |
| `DELETE` | `/v1/buyers/{buyer_id}/opt-in` | Opt Out | - | - |
| `GET` | `/v1/buyers/{buyer_id}/terms` | List Terms | - | - |
| `POST` | `/v1/buyers/{buyer_id}/terms` | Propose payment terms (1 to 45 days). The buyer accepts on their invoice link; acceptance becomes the written agreement from that day. | - | `days`, `note` |
| `GET` | `/v1/invoices` | All invoices, or ``limit`` of them (oldest first) with ``next_cursor`` to continue (T-122). The answer carries an ETag; send it back as If-None-Match and an unchanged answer is a 304 with no body (T-123). | - | `as_of`, `include_paid`, `limit`, `cursor` |
| `GET` | `/v1/invoices/{invoice_id}` | One invoice with its clock. The answer carries an ETag; send it back as If-None-Match and an unchanged answer is a 304 with no body (T-123). | - | `as_of` |
| `PUT` | `/v1/invoices/{invoice_id}/dispute` | Resolve Dispute | `resolved`, `outcome`, `note`, `reply` | - |
| `GET` | `/v1/invoices/{invoice_id}/events` | Events | - | - |
| `GET` | `/v1/invoices/{invoice_id}/explanation` | The clock result in plain sentences, each tied to its rule (F-038). | - | `as_of` |
| `GET` | `/v1/invoices/{invoice_id}/extractions` | Invoice Extractions | - | - |
| `POST` | `/v1/invoices/{invoice_id}/link` | Create Link | - | `ttl_days` |
| `GET` | `/v1/invoices/{invoice_id}/links` | List Links | - | - |
| `DELETE` | `/v1/invoices/{invoice_id}/links` | Revoke Links | - | - |
| `GET` | `/v1/invoices/{invoice_id}/notice` | Draft reminder, demand or legal-notice text for one invoice (reproducible; withheld when it fails the safety checks). Nothing is sent. | - | `kind`, `tone`, `deadline_days` |
| `POST` | `/v1/invoices/{invoice_id}/notice/check` | Run the safety checks over text a person edited: returns the violations (empty means it passes). | - | - |
| `POST` | `/v1/invoices/{invoice_id}/pause` | Pause Invoice | - | - |
| `POST` | `/v1/invoices/{invoice_id}/resume` | Resume Invoice | - | - |
| `PUT` | `/v1/supplier` | Put Supplier | `business_name`*, `gstin`, `udyam_number`, `category`, `activity`, `udyam_registration_date`, `upi_vpa`, `phone`, `email` | - |
| `GET` | `/v1/syncs` | Syncs | - | - |

## Evidence, adjustments, certificates

| Method | Path | What | Body fields (* required) | Query |
|---|---|---|---|---|
| `GET` | `/app/audit.csv` | Audit Csv | - | - |
| `POST` | `/app/evidence/{evidence_id}/delete` | Evidence Delete | - | - |
| `GET` | `/app/evidence/{evidence_id}/download` | Evidence Download | - | - |
| `POST` | `/app/invoices/{invoice_id}/adjustments` | Act Adjustment | - | - |
| `POST` | `/app/invoices/{invoice_id}/adjustments/{adjustment_id}/delete` | Act Adjustment Delete | - | - |
| `GET` | `/app/invoices/{invoice_id}/certificate` | Certificate | - | `fmt` |
| `POST` | `/app/invoices/{invoice_id}/evidence` | Upload Evidence | - | - |
| `GET` | `/app/invoices/{invoice_id}/evidence/bundle` | Evidence Bundle Download | - | - |
| `GET` | `/app/invoices/{invoice_id}/settlement` | Settlement View | - | - |
| `GET` | `/app/invoices/{invoice_id}/terms/{offer_id}/evidence` | Terms Evidence View | - | - |
| `GET` | `/v1/audit/export` | Every audit entry with its chain hashes (for auditors). Verify the chain with /v1/audit/verify. In CSV, text that a spreadsheet would read as a formula gets a leading quote: recompute hashes from the JSON form. | - | `format` |
| `GET` | `/v1/audit/verify` | Checks the tamper-evident audit chain. Save ``head`` (as SEQ:HASH) somewhere else and pass it back as ?anchor= to detect a cut-back log. | - | `anchor` |
| `DELETE` | `/v1/evidence/{evidence_id}` | Delete Evidence | - | - |
| `GET` | `/v1/evidence/{evidence_id}/download` | Download Evidence | - | - |
| `POST` | `/v1/impact` | What would change in my open invoices if these rates or rulings were adopted? Nothing is saved. | `rates`, `rulings`, `as_of` | - |
| `POST` | `/v1/invoices/{invoice_id}/adjustments` | Record a dated part payment, credit note, TDS deduction or advance. Interest then follows the balance day by day (adjustments.py). | `kind`*, `date`*, `amount`*, `note` | - |
| `GET` | `/v1/invoices/{invoice_id}/adjustments` | List Adjustments | - | - |
| `DELETE` | `/v1/invoices/{invoice_id}/adjustments/{adjustment_id}` | Delete Adjustment | - | - |
| `GET` | `/v1/invoices/{invoice_id}/certificate` | Signed, recomputable calculation certificate for one invoice (see certificate.py). | - | `as_of` |
| `POST` | `/v1/invoices/{invoice_id}/evidence` | Attach a file (base64 in JSON, up to 5 MB) to an invoice: proof of delivery, e-way bill, PO, agreement or correspondence. | `kind`*, `filename`*, `content_base64`*, `note` | - |
| `GET` | `/v1/invoices/{invoice_id}/evidence` | List Evidence | - | - |
| `GET` | `/v1/invoices/{invoice_id}/evidence/bundle` | Zip with every file, a hashed manifest, the calculation certificate and an index; verify offline with `python -m dueclock.core.evidence verify`. | - | - |
| `POST` | `/v1/invoices/{invoice_id}/evidence/{evidence_id}/read` | (Re)read a stored purchase order, agreement or delivery paper (text or a PDF with a text layer; no OCR). | - | - |
| `POST` | `/v1/invoices/{invoice_id}/settlement` | What-if: pay in full (optionally waiving interest or giving an early-payment discount) or make a part payment. Nothing is saved. | `as_of`, `pay_on`, `pay_amount`, `waive_interest_pct`, `early_discount_pct` | - |
| `GET` | `/v1/terms/{offer_id}/evidence` | Terms Evidence | - | - |

## Reconciliation

| Method | Path | What | Body fields (* required) | Query |
|---|---|---|---|---|
| `POST` | `/app/credits/import` | Act Import | - | - |
| `POST` | `/app/credits/import-pdf` | A bank statement PDF (with a text layer) uploaded from the payments page. Credits are read, debits ignored; rows it cannot classify are listed, not guessed. | - | - |
| `POST` | `/app/credits/{credit_id}/ignore` | Act Ignore | - | - |
| `POST` | `/app/credits/{credit_id}/manual` | Act Manual | - | - |
| `GET` | `/app/payments` | Payments | - | - |
| `GET` | `/v1/credits` | Newest first. Up to ``limit`` rows (default 200; it used to stop silently at 200); follow ``next_cursor`` for the rest. | - | `status`, `limit`, `cursor` |
| `POST` | `/v1/credits/import` | Import Credits | `format`, `text`, `content_base64`, `rows` | - |
| `GET` | `/v1/credits/{credit_id}` | Get Credit | - | - |
| `POST` | `/v1/credits/{credit_id}/ignore` | Ignore | - | - |
| `POST` | `/v1/credits/{credit_id}/manual` | Manual Match | `allocations`*, `in_tally` | - |
| `POST` | `/v1/credits/{credit_id}/suggest` | Resuggest | - | - |
| `GET` | `/v1/reconciliation/summary` | Recon Summary | - | - |

## Reminders and WhatsApp

| Method | Path | What | Body fields (* required) | Query |
|---|---|---|---|---|
| `POST` | `/app/settings/reminders` | Act Reminders | - | - |
| `GET` | `/v1/cron/reminders` | Serverless hosts (Vercel) call this on a schedule instead of running the in-process scheduler. Protected by DUECLOCK_CRON_SECRET | - | - |
| `GET` | `/v1/reminders/optimiser` | Does sending at each buyer's learned hour help? Compares the buyers who follow it with the buyers who keep the fixed schedule (see sendtime.py). | - | - |
| `PUT` | `/v1/reminders/optimiser` | Optimiser Switch | - | `on` |
| `POST` | `/v1/reminders/pause` | Pause All | - | - |
| `GET` | `/v1/reminders/preview` | Preview | - | - |
| `POST` | `/v1/reminders/resume` | Resume All | - | - |
| `POST` | `/v1/reminders/run` | Run Reminders | - | - |
| `GET` | `/v1/reminders/stats` | Reminder Stats | - | - |
| `GET` | `/v1/webhook-deliveries` | Webhook Deliveries | - | `status` |
| `POST` | `/v1/webhook-deliveries/run` | Deliver due events now (the scheduler does this hourly). | - | - |
| `POST` | `/v1/webhook-endpoints` | Register a URL to receive signed events. The secret is shown once; verify each call with X-DueClock-Signature. | `url`*, `events` | - |
| `GET` | `/v1/webhook-endpoints` | List Webhooks | - | - |
| `POST` | `/v1/webhook-endpoints/test` | Queue a webhook.test event to every endpoint subscribed to it (or to all events). | - | - |
| `DELETE` | `/v1/webhook-endpoints/{endpoint_id}` | Delete Webhook | - | - |
| `POST` | `/v1/webhooks/sms` | Sms Status | - | - |
| `GET` | `/v1/webhooks/whatsapp` | Wa Verify | - | - |
| `POST` | `/v1/webhooks/whatsapp` | Wa Status | - | - |

## Other

| Method | Path | What | Body fields (* required) | Query |
|---|---|---|---|---|
| `GET` | `/app` | Dashboard | - | - |
| `POST` | `/app/advisers/grant` | Advisers Grant | - | - |
| `POST` | `/app/advisers/{adviser_id}/revoke` | Advisers Revoke | - | - |
| `POST` | `/app/anomalies/{anomaly_id}/dismiss` | Anomaly Dismiss | - | - |
| `GET` | `/app/approvals` | Approvals View | - | - |
| `POST` | `/app/approvals/{approval_id}/decide` | Approvals Decide | - | - |
| `GET` | `/app/ask` | Ask View | - | - |
| `GET` | `/app/clients` | Clients View | - | - |
| `GET` | `/app/clients.csv` | Every client the adviser may act for, one row each, for a firm-wide spreadsheet. Only the numbers the console already shows. | - | - |
| `POST` | `/app/clients/bulk` | Pause or resume reminders for several clients at once. The only bulk action: it sends nothing and changes nothing but the reminder switch, and every client's | - | - |
| `POST` | `/app/clients/leave` | Clients Leave | - | - |
| `POST` | `/app/clients/{tenant_id}/open` | Clients Open | - | - |
| `GET` | `/app/collections.csv` | Collections Csv | - | - |
| `GET` | `/app/contacts` | Contacts View | - | - |
| `POST` | `/app/contacts` | Paste a CSV of buyer names, mobiles and emails: preview what would change, then apply. Consent to reminders is a separate step. | - | - |
| `GET` | `/app/export.zip` | Export Zip | - | - |
| `GET` | `/app/insights` | Insights | - | - |
| `GET` | `/app/insights.csv` | Insights Csv | - | - |
| `GET` | `/app/login` | Login Form | - | - |
| `POST` | `/app/login` | Login | - | - |
| `POST` | `/app/logout` | Logout | - | - |
| `POST` | `/app/matches/{match_id}/{verb}` | Act Match | - | - |
| `GET` | `/app/oidc/callback` | Oidc Callback | - | - |
| `GET` | `/app/oidc/start` | Oidc Start | - | - |
| `GET` | `/app/privacy` | Privacy View | - | - |
| `GET` | `/app/privacy/register.csv` | Privacy Register | - | - |
| `POST` | `/app/privacy/{request_id}/close` | Privacy Close | - | - |
| `POST` | `/app/privacy/{request_id}/erase` | Privacy Erase | - | - |
| `GET` | `/app/privacy/{request_id}/export` | Privacy Export | - | - |
| `GET` | `/app/receivables.csv` | Receivables Csv View | - | - |
| `GET` | `/app/report` | Report View | - | - |
| `GET` | `/app/settings` | Settings | - | - |
| `POST` | `/app/settings/approvals` | Approvals Switch | - | - |
| `POST` | `/app/settings/benchmarks` | Benchmarks Switch | - | - |
| `POST` | `/app/settings/bot/pair` | Bot Pair | - | - |
| `POST` | `/app/settings/bot/unpair` | Bot Unpair | - | - |
| `POST` | `/app/settings/business` | Save Business | - | - |
| `POST` | `/app/settings/digest` | Digest Switch | - | - |
| `POST` | `/app/settings/grievance` | Who a buyer should write to about their personal data (shown in the footer of every buyer page). Empty email returns to the default address. | - | - |
| `POST` | `/app/settings/pack` | Pack Choose | - | - |
| `GET` | `/app/start` | Start View | - | - |
| `GET` | `/app/treds` | Treds View | - | - |
| `GET` | `/app/treds.zip` | Treds Zip | - | - |
| `GET` | `/app/users` | Users View | - | - |
| `POST` | `/app/users` | Users Create | - | - |
| `POST` | `/app/users/{user_id}/digest` | Switch the daily digest on or off for one team member (it goes to their own sign-in email). | - | - |
| `POST` | `/app/users/{user_id}/update` | Users Update | - | - |
| `GET` | `/app/worklist` | Worklist Page View | - | - |
| `GET` | `/v1/analytics` | Ageing, DSO, buyer concentration, buyer league table and the year-end (Section 43B(h)) position of every open invoice. | - | `as_of` |
| `GET` | `/v1/anomalies` | Data-quality findings on what Tally sent (changed amounts, reversed payments, duplicates, back-dated entries). Prompts to look, not verdicts. | - | `status` |
| `POST` | `/v1/anomalies/{anomaly_id}/dismiss` | Dismiss Anomaly | - | - |
| `GET` | `/v1/ask` | Plain-language questions answered from fixed read-only intents over this business's invoices, with the invoices cited (see questions.py). | - | `q`, `prev` |
| `GET` | `/v1/benchmarks` | Your collection numbers against your industry's median and quartiles; shown only to businesses that share theirs, and only when 10 or more do. | - | - |
| `PUT` | `/v1/benchmarks/sharing` | Benchmarks Sharing | - | `enabled` |
| `GET` | `/v1/digest` | Today's digest as it would be emailed (subject, text, totals). | - | - |
| `PUT` | `/v1/digest` | Digest Switch | - | `enabled` |
| `GET` | `/v1/disputes/summary` | How many disputes were raised, how they ended, how long they took and what is still open: counts and days only. | - | - |
| `GET` | `/v1/export/all.zip` | One zip of CSVs with everything the business owns (invoices, buyers incl. contacts, adjustments, bank credits, buyer events, audit log). Needs the full company key. | - | - |
| `POST` | `/v1/extractions/{extraction_id}/decide` | apply=true puts the proposed credit days on the buyer as a written agreement (only say yes if the signed agreement exists); apply=false dismisses it. | - | `apply` |
| `GET` | `/v1/flags` | Which optional features are on for this customer, and why (own override, environment, staged rollout or default). | - | - |
| `PUT` | `/v1/flags/{name}` | Put Flag | - | `state` |
| `GET` | `/v1/forecast` | Expected collections for the next 13 weeks with a 10th-90th percentile range. | - | `as_of` |
| `GET` | `/v1/gstin/{gstin}` | Offline GSTIN check: pattern, state code, PAN and check character (F-041). Says nothing about registration status. | - | - |
| `POST` | `/v1/matches/{match_id}/confirm` | Confirm Match | - | - |
| `POST` | `/v1/matches/{match_id}/reject` | Reject Match | - | - |
| `POST` | `/v1/matches/{match_id}/unconfirm` | Unconfirm Match | - | - |
| `GET` | `/v1/migrations` | Migration Status | - | - |
| `GET` | `/v1/onboarding` | First-day checklist computed from real state: what is done, what is next. | - | - |
| `GET` | `/v1/packs` | Industry presets and the one chosen for this business. | - | - |
| `PUT` | `/v1/packs/{pack_id}` | Packs Choose | - | - |
| `GET` | `/v1/predictions` | When each open invoice is likely to be paid, from the buyer's own payment history (see predict.py). | - | `as_of` |
| `GET` | `/v1/receivables.csv` | Every open invoice as a spreadsheet-ready CSV. | - | - |
| `GET` | `/v1/report` | The board report as data: headline numbers, ageing, buyers, year-end position, top overdue invoices and the basis (rule set, rates, rulings). | - | `as_of` |
| `GET` | `/v1/tally/batches` | Tally Batches | - | - |
| `POST` | `/v1/tally/batches/{batch_id}/reverse` | Marks the batch reversed (its interest is proposed again next time) and returns the file that deletes exactly its vouchers. Import it only if the batch was imported. | - | - |
| `GET` | `/v1/tally/batches/{batch_id}/vouchers.xml` | Tally File | - | - |
| `POST` | `/v1/tally/interest-vouchers` | Record a batch and return its id; download the file from /v1/tally/batches/{id}/vouchers.xml. Needs confirm=true (the preview is the dry run). | `company`*, `debit_ledger`*, `credit_ledger`*, `as_of`, `confirm` | - |
| `GET` | `/v1/tally/interest-vouchers/preview` | Dry run: the interest vouchers that WOULD be proposed, nothing recorded and nothing written anywhere. | - | `as_of` |
| `GET` | `/v1/treds/eligibility` | Which open invoices look ready for a TReDS platform and why the rest are not. Not verified against any platform. | - | `min_amount` |
| `GET` | `/v1/treds/package.zip` | Treds Package | - | `min_amount` |
| `GET` | `/v1/worklist` | Who to chase today, in order, with the reason for each. | - | `limit` |

## Owner screen (browser, cookie session + CSRF; not for integrations)

| Method | Path |
|---|---|
| `GET` | `/app` |
| `GET` | `/app/approvals` |
| `GET` | `/app/ask` |
| `GET` | `/app/audit.csv` |
| `GET` | `/app/buyers` |
| `GET` | `/app/buyers/{buyer_id}` |
| `GET` | `/app/buyers/{buyer_id}/statement` |
| `GET` | `/app/buyers/{buyer_id}/statement.csv` |
| `GET` | `/app/clients` |
| `GET` | `/app/clients.csv` |
| `GET` | `/app/clients/invoices.csv` |
| `GET` | `/app/collections.csv` |
| `GET` | `/app/contacts` |
| `GET` | `/app/evidence/{evidence_id}/download` |
| `GET` | `/app/export.zip` |
| `GET` | `/app/icon-192.png` |
| `GET` | `/app/icon-512.png` |
| `GET` | `/app/insights` |
| `GET` | `/app/insights.csv` |
| `GET` | `/app/invoices/{invoice_id}` |
| `GET` | `/app/invoices/{invoice_id}/certificate` |
| `GET` | `/app/invoices/{invoice_id}/evidence/bundle` |
| `GET` | `/app/invoices/{invoice_id}/filing-pack` |
| `GET` | `/app/invoices/{invoice_id}/notice` |
| `GET` | `/app/invoices/{invoice_id}/settlement` |
| `GET` | `/app/invoices/{invoice_id}/terms/{offer_id}/evidence` |
| `GET` | `/app/login` |
| `GET` | `/app/manifest.webmanifest` |
| `GET` | `/app/offline` |
| `GET` | `/app/oidc/callback` |
| `GET` | `/app/oidc/start` |
| `GET` | `/app/payments` |
| `GET` | `/app/prefs` |
| `GET` | `/app/privacy` |
| `GET` | `/app/privacy/register.csv` |
| `GET` | `/app/privacy/{request_id}/export` |
| `GET` | `/app/pwa.js` |
| `GET` | `/app/receivables.csv` |
| `GET` | `/app/report` |
| `GET` | `/app/settings` |
| `GET` | `/app/start` |
| `GET` | `/app/sw.js` |
| `GET` | `/app/treds` |
| `GET` | `/app/treds.zip` |
| `GET` | `/app/users` |
| `GET` | `/app/worklist` |
| `POST` | `/app/advisers/grant` |
| `POST` | `/app/advisers/{adviser_id}/revoke` |
| `POST` | `/app/anomalies/{anomaly_id}/dismiss` |
| `POST` | `/app/approvals/{approval_id}/decide` |
| `POST` | `/app/buyers/{buyer_id}/consent` |
| `POST` | `/app/buyers/{buyer_id}/contact` |
| `POST` | `/app/buyers/{buyer_id}/followups` |
| `POST` | `/app/buyers/{buyer_id}/followups/{followup_id}/delete` |
| `POST` | `/app/clients/bulk` |
| `POST` | `/app/clients/leave` |
| `POST` | `/app/clients/{tenant_id}/open` |
| `POST` | `/app/contacts` |
| `POST` | `/app/credits/import` |
| `POST` | `/app/credits/import-pdf` |
| `POST` | `/app/credits/{credit_id}/ignore` |
| `POST` | `/app/credits/{credit_id}/manual` |
| `POST` | `/app/evidence/{evidence_id}/delete` |
| `POST` | `/app/invoices/{invoice_id}/adjustments` |
| `POST` | `/app/invoices/{invoice_id}/adjustments/{adjustment_id}/delete` |
| `POST` | `/app/invoices/{invoice_id}/agreement` |
| `POST` | `/app/invoices/{invoice_id}/dispute/resolve` |
| `POST` | `/app/invoices/{invoice_id}/evidence` |
| `POST` | `/app/invoices/{invoice_id}/extractions/{extraction_id}/decide` |
| `POST` | `/app/invoices/{invoice_id}/link` |
| `POST` | `/app/invoices/{invoice_id}/link/revoke` |
| `POST` | `/app/invoices/{invoice_id}/notice` |
| `POST` | `/app/invoices/{invoice_id}/optin` |
| `POST` | `/app/invoices/{invoice_id}/pause` |
| `POST` | `/app/invoices/{invoice_id}/terms` |
| `POST` | `/app/invoices/{invoice_id}/terms/withdraw` |
| `POST` | `/app/login` |
| `POST` | `/app/logout` |
| `POST` | `/app/matches/{match_id}/{verb}` |
| `POST` | `/app/privacy/{request_id}/close` |
| `POST` | `/app/privacy/{request_id}/erase` |
| `POST` | `/app/settings/approvals` |
| `POST` | `/app/settings/benchmarks` |
| `POST` | `/app/settings/bot/pair` |
| `POST` | `/app/settings/bot/unpair` |
| `POST` | `/app/settings/business` |
| `POST` | `/app/settings/digest` |
| `POST` | `/app/settings/grievance` |
| `POST` | `/app/settings/pack` |
| `POST` | `/app/settings/reminders` |
| `POST` | `/app/users` |
| `POST` | `/app/users/{user_id}/digest` |
| `POST` | `/app/users/{user_id}/update` |
