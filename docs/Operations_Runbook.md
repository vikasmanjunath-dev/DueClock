# Operations runbook

For whoever runs the server. Deploy steps per host are in `deploy/README_DEPLOY.md`; this page covers running it.

## Configuration
Every variable the code reads is listed in `CLI_and_Config.md`. The ones you actually set:

| Group | Variables |
|---|---|
| Core | `DUECLOCK_ENV=production`, `DUECLOCK_PUBLIC_URL` (public https address), `DUECLOCK_TOKEN_SECRET` (same on every server, never changed: it signs buyer links, owner sessions and calculation certificates), `DUECLOCK_TRUST_PROXY=1` behind the host's proxy |
| Databases | `DUECLOCK_CONTROL_DB_URL` (PostgreSQL, own `?schema=`), `DUECLOCK_TENANT_DB_URL` (customer data), `PGPASSWORD` |
| Reminders | `DUECLOCK_SCHEDULER=1`, `DUECLOCK_SCHEDULER_MINUTES`; or `DUECLOCK_CRON_SECRET` / `CRON_SECRET` for `GET /v1/cron/reminders` |
| WhatsApp | `DUECLOCK_WA_MODE=cloud`, `DUECLOCK_WA_PHONE_NUMBER_ID`, `DUECLOCK_WA_TOKEN`, `DUECLOCK_WA_APP_SECRET`, `DUECLOCK_WA_VERIFY_TOKEN` |
| SMS / email | `DUECLOCK_SMS_URL`, `DUECLOCK_SMS_AUTH`, `DUECLOCK_SMS_SENDER`, `DUECLOCK_SMS_TEMPLATE_IDS` (JSON step to DLT template id); `DUECLOCK_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `_FROM`, `_STARTTLS` |
| Delivery receipts | `DUECLOCK_SMS_WEBHOOK_SECRET` (HMAC key for `POST /v1/webhooks/sms`, header `X-Signature`, body `{"id": ..., "status": "delivered" or "failed"}`); WhatsApp uses `DUECLOCK_WA_APP_SECRET` on `/v1/webhooks/whatsapp` |
| Public pages | `DUECLOCK_PRIVACY_URL`, `DUECLOCK_TERMS_URL` (addresses of your published texts; the defaults `/privacy` and `/terms` only say nothing is published yet), `DUECLOCK_OPERATOR_NAME`, `DUECLOCK_OPERATOR_ADDRESS`, `DUECLOCK_SUPPORT_EMAIL`. Set all five before going live |
| Integrations | `DUECLOCK_API_RATE_PER_MIN` (default 600, 0 = off), `DUECLOCK_WEBHOOKS_ALLOW_HTTP=1` (testing only) |
| Reviewed content | `DUECLOCK_RULINGS_FILE` (reviewer rulings), `DUECLOCK_RATES_FILE` (confirmed rate table), `DUECLOCK_LANG_REVIEWS_FILE` (language sign-offs), `DUECLOCK_ALLOW_UNREVIEWED_LANGS=1` (override, not for production) |

`python -m dueclock.core.cli preflight --probe` lists FAIL and WARN items without printing secrets. In production the server refuses to start on a FAIL.

## Routine tasks
| When | Task | How |
|---|---|---|
| New customer | Create tenant | `create-tenant "Name" --db-url postgresql://...?schema=dueclock --copy-key` (the key is shown once; `--copy-key` keeps it out of the terminal). With a PostgreSQL control database a tenant database URL is required. |
| New connector PC | Give it its own narrow key | `create-key <tenant id> --label "Factory PC" --scope connector --days 365` |
| Key leaked or PC lost | Revoke or rotate | `revoke-key <key id>`; `rotate-key <tenant id>` replaces the original tenant key |
| Integration partner | Sandbox | `create-sandbox "Name" --copy-key` (fictional data, never sends) |
| Customer leaves | Deactivate | `deactivate-tenant <tenant id>` |
| Weekly | Check RBI Bank Rate | `python -m dueclock.core.rate_feed check` (exit 0 same, 2 differs, 3 unreliable). If it differs, find the RBI notice, then `confirm` (see `Reviewer_Guide.md`). The engine warns `RATE_TABLE_STALE` after 60 days without a check. |
| Weekly | Verify audit chains | `audit-verify <tenant id> --anchor SEQ:HASH`; save the printed anchor outside the database each time |
| Each release | Scan for secrets, run tests | `python scripts/scan_secrets.py`; `pytest`; `scripts/test_postgres.sh` (three PostgreSQL passes); `python scripts/mutate_clock.py` after any change to the clock |
| After editing code that affects docs | Regenerate generated docs | `python scripts/make_docs.py` |

## Health and probes
`GET /v1/health` (process up, says whether the rate table is confirmed), `GET /v1/ready` (databases reachable). Point the uptime monitor at `/v1/ready`.

## Backups and recovery
SQLite deployments: see "Backups and recovery drill" below (scheduled, encrypted, drilled weekly). PostgreSQL deployments: `pg-backup-create`, `pg-backup-verify`, `pg-backup-restore`, or the database host's own backups (Supabase daily backups or PITR on a paid tier). Keep `DUECLOCK_TOKEN_SECRET`, the master keys and the rulings, rates and language files in a safe place. Restore drill on PostgreSQL: restore into a scratch schema, run `db-check`, run `audit-verify` for each tenant, open an invoice and compare its certificate. Evidence files are stored inside the customer database, so they are covered by the same backup.

## Incident notes
- **Reminders not sending:** owner Settings shows whether a WhatsApp sender is configured and a preview of what would send; check `GET /v1/ready`; WhatsApp token expiry shows as `auth_failed` and the run stops (retried hourly).
- **Circuit open:** three consecutive provider failures stop a run; fix the provider, the next run continues.
- **Duplicate-send worry:** a step is claimed by a unique database row before the provider is called; an unknown outcome (timeout after send) is marked `unknown` and never auto-resent.
- **Audit chain broken:** `audit-verify` names the first bad entry; treat as a security incident (who had database write access), do not repair rows.
- **Suspected key leak:** revoke, rotate, then search logs; logs are redacted but check the provider side.

## Keys, privacy and advisers
- Make a master key: `python -m dueclock.core.cli vault-keygen`, put the line in `DUECLOCK_MASTER_KEYS` (newest key first). To rotate: add a new key at the front, deploy, run `rekey` per business, then remove the old key only when `vault-status` shows nothing under it. Losing every key makes encrypted fields unreadable; keep a sealed copy.
- Adviser accounts: `create-adviser EMAIL --label "Full name"` (password is asked for). The business owner grants access.
- `retention-run` deletes old page views, delivered webhooks and dismissed data checks (also runs with the scheduler). `migrate-status` shows applied and pending migrations; flags are listed at `/v1/flags`.
- Incident: `breach-report [TENANT]` lists what may have been touched; `contain-tenant TENANT` rotates the key, revokes extra keys, disables users and adviser grants, and removes webhook endpoints. Whether and whom to notify is for the customer and their counsel.

## Monitoring
- Set `DUECLOCK_METRICS_TOKEN`, then scrape `/v1/metrics` with `Authorization: Bearer <token>` (404 when unset). Labels are route templates and status classes only. `/v1/slo` lists the alerts firing now. By default each worker has its own counters: scrape each, or set `DUECLOCK_METRICS_MULTIPROC=1` so every process (web and `dueclock.core.worker`) writes a snapshot into `<data dir>/metrics/` and any one scrape returns the combined view (counters summed, worst gauge kept; a process silent for 3 minutes stops counting for gauges, its counters stay for a day).
- `deploy/alerts.yml` holds the same alerts as Prometheus rules (HighErrorRate over 1% 5xx, SlowRequests p95 over 1 s, SchedulerStalled over 3 intervals, ReminderRunsFailing over 20%, WebhookBacklog: check the receiver and `dueclock_webhook_pending`; ReminderSendsFailing: check provider status and credentials; RefusedAmountSpike over 50 refused amounts in an hour; a spike means a broken export, a wrong bank-CSV column or probing: check `dueclock_refused_amounts_total` by `source`; FailedSigninSpike over 20 unrecognised access keys in an hour: someone may be guessing, block the address at the proxy). It is generated: change the numbers in `dueclock/core/metrics.py` and run `python3 scripts/make_docs.py`.
- `dueclock-core synthetic-check https://your-host` checks health, readiness, the public scan, sign-in and a refused buyer link; exit 1 on any failure. Run it every few minutes from somewhere outside the host.
- Not done: traces, a dashboard, and alert delivery (email or pager): wire the alerts to whatever the host provides.

## Backups and recovery drill
`DUECLOCK_MASTER_KEYS` must be set (a backup is never written unencrypted). `dueclock-core backup-create OUT.dcbk` seals the control database, every SQLite customer database (consistent online copy) and the token secret in one file; `backup-verify FILE` decrypts and checks every hash; `backup-restore FILE --data-dir EMPTY_FOLDER` unpacks into an empty folder only; `backup-drill` does create, restore and a check of each restored customer (opens, audit chain verifies, invoice count matches) and exits 1 on any failure. Run the drill monthly and after every key rotation. Keep the master key somewhere other than with the backup, and copy the file off the server yourself: scheduling and off-site copies are not built. Customers on PostgreSQL are listed as "not included": back them up with the database host or `pg_dump`, encrypted.
Scheduled backups: set `DUECLOCK_BACKUP_DIR` (and `DUECLOCK_MASTER_KEYS`) with the scheduler on. A pass writes `dueclock-<UTC time>.dcbk` when the newest is older than `DUECLOCK_BACKUP_HOURS` (default 24), decrypts it again to prove it reads back, keeps the newest `DUECLOCK_BACKUP_KEEP` (default 7), and copies it to `DUECLOCK_BACKUP_COPY_DIR` if set (a mounted network or removable drive; cloud upload is not built). If no backup succeeds within twice the interval the `BackupStale` alert fires. Every `DUECLOCK_BACKUP_DRILL_DAYS` (default 7, 0 = off) the newest backup is restored to a scratch folder and each customer's data opened and its audit chain checked; a failure raises `RestoreDrillFailing`. The online-terms phone code is sent by SMS if an SMS sender is set, else as a WhatsApp template named `dueclock_code` (body: the code) that must be approved by the provider.

## Single sign-on (OpenID Connect)
Set `DUECLOCK_OIDC_ISSUER`, `DUECLOCK_OIDC_CLIENT_ID`, `DUECLOCK_OIDC_CLIENT_SECRET` (optional `DUECLOCK_OIDC_NAME` for the button, `DUECLOCK_OIDC_ENFORCE=1` to stop email-and-password sign-in; the company access key still works as break-glass). Register `<public base URL>/app/oidc/callback` as the redirect URI at the provider. People must already be added as users or advisers: the email in the provider's verified ID token must match; nothing is created automatically. Provider must be https and sign ID tokens with RS256. Tested against a mock provider only, not yet a real Google, Entra or Okta tenant.

Alerts: set `DUECLOCK_ALERT_EMAIL` (plus the email sender settings) to be emailed when an SLO alert starts firing, at most every 6 hours per alert.

## Several servers
With `DUECLOCK_SCHEDULER=1` on more than one server sharing a control database, one holds a lease (`leases` table, renewed every interval, lapses after two intervals if the holder dies) and runs the reminders; the others report `skipped` and take over when it lapses. `DUECLOCK_SCHEDULER_WORKERS` (default 4) sets how many customers are processed at once. API clients should send an `Idempotency-Key` header on writes: a retry returns the first answer (`Idempotent-Replay: true`); the same key with a different request gets 422, one still running gets 409; kept 24 hours.
Load test: `python3 scripts/load_test.py 1000 5 --workers 4` (SQLite per customer, mock sender; exit 1 if a pass exceeds 10 minutes or one customer exceeds 2 s). Last result: 23 s, p95 0.12 s per customer. It does not include provider send time.

## Capacity
No load test has been run. The code is built for many small tenants (one database or one schema each) but 1,000-tenant behaviour is untested (tracker item F-051).

**Separate scheduler worker:** `python -m dueclock.core.worker` runs reminders, digests, webhooks, backups and the restore rehearsal without a web server; stop it with SIGTERM. It writes `worker_heartbeat.json` (time and counts only) after each pass; `python -m dueclock.core.worker --check` exits 1 if that is older than two intervals plus two minutes. Several workers are safe: one holds the lease.

**Restore timing:** `python3 scripts/restore_timing.py 100 2000` builds that many customers, then times backup, verify and restore. Measured 2026-11-29 on a laptop: 87 MB of data, backup 1.8 s, restore 0.3 s, so the data step is seconds even for 1,000 customers; plan the 30-minute budget around provisioning a host, restoring the master key and DNS.

**PostgreSQL backup:** `python3 -m dueclock.core.cli pg-backup-create OUT.dcpg --db-url URL` streams `pg_dump` into AES-256-GCM sealed frames (needs the PostgreSQL client tools and `DUECLOCK_MASTER_KEYS`); `pg-backup-verify FILE` decrypts and checks every frame and the trailer; `pg-backup-restore FILE --db-url EMPTY_DATABASE_URL` restores only into an empty database or schema. With `?schema=` in the URL only that schema is dumped. Keep the master key apart from the backup. Run the verify step after every backup and rehearse a restore into a scratch database regularly.

**After every deploy:** `python3 scripts/verify_deployment.py https://YOUR-HOST --api-key dc_... --metrics-token ...` (read-only) prints PASS/WARN/FAIL for https, health, readiness, security headers, closed metrics and API, the audit chain and any alert firing; exit 1 on a failure.

## Closing a customer: export, back up, deactivate
Do these in order; nothing is deleted at any step.
1. **Export their data** for them: the owner opens `/app/export.zip` (or you call `GET /v1/export/all.zip` with their full key). It is a zip of spreadsheets (one per kind of record; `README.txt` inside lists them) and the evidence files. Hand it over securely; it contains buyer phone numbers.
2. **Take a backup** of their data: `python3 -m dueclock.core.cli backup-create --data-dir ./data` (or `pg-backup-create` on PostgreSQL), then `backup-verify` on the file. Keep it for the retention period you agreed with them.
3. **Deactivate**: `python3 -m dueclock.core.cli deactivate-tenant TENANT_ID`. Their API key stops working at once; reminders stop; their data is kept.
4. **Erasure later** (only on a written request, or after the limitation period): follow the privacy-request flow in the owner guide; export first, because erasure cannot be undone.

## Audit actions

What each name in the audit log (`/v1/audit/export`) means. A test fails when the code records an action that is not listed here.

| Area | Actions |
|---|---|
| Money entries | `adjustment.add`, `adjustment.delete`, `adjustment.repair` (operator removed a payment wrongly inferred from Tally) (credit note, tax deducted, advance or payment on an invoice); `supplier.set` (the business's own details) |
| Bank matching | `credits.import`, `credits.import_pdf`, `credit.ignore`, `match.confirm`, `match.manual`, `match.reject`, `match.unconfirm` |
| Tally write-back | `tally.batch`, `tally.reverse`; `ewaybill.checked` |
| Buyers | `contacts.import`, `buyer.contact`, `buyer.mobile`, `buyer.opt_in`, `buyer.opt_out`, `buyer.consent_reset` (the number changed, so the old consent no longer applies), `buyer.agreement`, `followup.add`, `followup.delete` |
| Reminders | `reminders.pause`, `reminders.resume`, `invoice.pause`, `invoice.resume`, `approval.approve`, `anomaly.dismiss` |
| Buyer page and notices | `link.create`, `link.revoke`, `notice.render`, `notice.export`, `dispute.resolve`, `evidence.add`, `evidence.delete`, `document.` + status of a read document, `document.read` |
| Payment terms | `terms.offer`, `terms.code_sent`, `terms.accept`, `terms.withdraw`; `treds.package` |
| Exports and webhooks | `collections.export`, `data.export`, `webhook.create`, `webhook.delete` |
| Privacy | `privacy.request.` + kind, `privacy.code_sent`, `privacy.verified`, `privacy.erase`, `privacy.register_export`, `privacy.retention` |
| Users and advisers | `user.create`, `user.update`, `user.digest`, `adviser.grant`, `adviser.revoke`, `adviser.open`, `adviser.bulk`, `adviser.export` |
| Assistant and chat bot | `assistant.reply`, `bot.pair_code`, `bot.paired`, `bot.unpair` |
| Settings and summaries | `settings.approval_firm_steps`, `settings.benchmark_share`, `settings.digest`, `settings.grievance`, `settings.industry_pack`, `settings.optimise_send_time`, `settings.reminders_paused`, `settings.weekly`, `digest.sent`, `digest.sent_person`, `weekly.sent` |
| Operator | `flag.set`, `incident.contain`, `vault.rekey` |

## Payments wrongly read from Tally by an earlier build

Run `python -m dueclock.core.cli repair-tally-payments <tenant id>` to list bills whose payments read from Tally exceed what Tally shows as paid. Nothing changes. Back up, then run it again with `--apply`: receipts that Tally took back are removed and audited. Bills that were re-priced appear under data checks for the owner to decide.

## A webhook endpoint switched itself off
After 20 deliveries in a row end as `dead`, the endpoint is deactivated and receives nothing more.
1. `GET /v1/webhook-deliveries?status=dead` shows `last_error`: `HTTP 4xx/5xx` is the receiver's answer; `ConnectError` or a timeout means it was not reachable; an address message means the host now resolves somewhere that is refused.
2. Fix the receiver, then `DELETE /v1/webhook-endpoints/{id}` and register the URL again (this issues a new secret).
3. `POST /v1/webhook-endpoints/test` then `POST /v1/webhook-deliveries/run` to confirm.

Events that already ended as `dead` are not sent again: the receiver should read the current state through the API.
