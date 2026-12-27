# Data model

Generated from `dueclock/core/store.py`. Money is stored as integer paise. Every tenant table carries `tenant_id` and every query filters on it (tests compare identical data across tenants). On PostgreSQL the tables sit in a non-public schema with row-level security enabled and no access for `anon`/`authenticated`.

## Customer database (one per tenant, or one shared schema)

### `suppliers`
`tenant_id`, `business_name`, `gstin`, `udyam_number`, `category`, `activity`, `udyam_registration_date`, `upi_vpa`, `phone`, `email`, `updated_at`

### `buyers`
`id`, `tenant_id`, `name`, `name_key`, `gstin`, `pan`, `mobile`, `email`, `has_written_agreement`, `opt_in_at`, `created_at`  
Constraints: `UNIQUE (tenant_id, name_key, gstin)`

### `invoices`
`id`, `tenant_id`, `tally_guid`, `invoice_number`, `invoice_date`, `delivery_date`, `acceptance_date`, `buyer_id`, `amount_paise`, `outstanding_paise`, `agreed_credit_days`, `status`, `promised_date`, `paused`, `created_at`, `updated_at`  
Constraints: `UNIQUE (tenant_id, tally_guid)`

### `sync_runs`
`id`, `tenant_id`, `connector_version`, `tally_version`, `os`, `started_at`, `finished_at`, `status`, `records_received`, `inserted`, `updated`, `unchanged`, `errors`, `error_detail`

### `reminder_events`
`id`, `tenant_id`, `invoice_id`, `step`, `channel`, `status`, `sent_at`, `detail`

### `buyer_links`
`id`, `tenant_id`, `invoice_id`, `created_at`, `expires_at`, `revoked`, `view_count`, `last_viewed_at`

### `buyer_events`
`id`, `tenant_id`, `invoice_id`, `link_id`, `kind`, `payload`, `at`

### `tenant_settings`
`tenant_id`, `k`, `v`  
Constraints: `PRIMARY KEY (tenant_id, k)`

### `bank_credits`
`id`, `tenant_id`, `txn_date`, `amount_paise`, `utr`, `narration`, `payer_name`, `payer_vpa`, `source`, `status`, `matched_paise`, `dedupe_key`, `imported_at`  
Constraints: `UNIQUE (tenant_id, dedupe_key)`

### `matches`
`id`, `tenant_id`, `credit_id`, `status`, `score`, `method`, `reasons`, `allocations`, `created_at`, `confirmed_at`, `confirmed_by`

### `payer_aliases`
`tenant_id`, `alias_key`, `buyer_id`  
Constraints: `PRIMARY KEY (tenant_id, alias_key)`

### `consent_ledger`
`id`, `tenant_id`, `buyer_id`, `purpose`, `channel`, `action`, `source`, `actor`, `at`

### `privacy_requests`
`id`, `tenant_id`, `buyer_id`, `kind`, `note`, `status`, `created_at`, `due_at`, `handled_by`, `handled_at`, `outcome`

### `terms_offers`
`id`, `tenant_id`, `buyer_id`, `days`, `note`, `text`, `text_sha256`, `status`, `offered_by`, `offered_at`, `accepted_at`, `accepted_name`, `ip_hash`, `ua_hash`, `consent_text`

### `extractions`
`id`, `tenant_id`, `invoice_id`, `evidence_id`, `doc_type`, `body`, `status`, `created_at`, `decided_by`, `decided_at`  
Constraints: `UNIQUE (tenant_id, evidence_id)`

### `snapshots`
`tenant_id`, `day`, `outstanding_paise`, `overdue_paise`, `overdue_count`, `interest_paise`  
Constraints: `PRIMARY KEY (tenant_id, day)`

### `followups`
`id`, `tenant_id`, `buyer_id`, `kind`, `outcome`, `note`, `promised_date`, `next_date`, `invoice_numbers`, `actor`, `at`

### `terms_otps`
`id`, `tenant_id`, `offer_id`, `code_hash`, `last4`, `sent_at`, `expires_at`, `attempts`, `used`

### `tally_batches`
`id`, `tenant_id`, `kind`, `as_of`, `company`, `dr_ledger`, `cr_ledger`, `created_by`, `created_at`, `reversed_at`, `reversed_by`

### `tally_batch_rows`
`batch_id`, `tenant_id`, `invoice_id`, `invoice_number`, `buyer`, `remote_id`, `amount_paise`, `voucher_date`  
Constraints: `PRIMARY KEY (batch_id, invoice_id)`

### `webhook_endpoints`
`id`, `tenant_id`, `url`, `secret`, `events`, `active`, `created_at`, `consecutive_dead`

### `webhook_outbox`
`id`, `tenant_id`, `endpoint_id`, `event_id`, `event_type`, `payload`, `status`, `attempts`, `next_attempt_at`, `last_error`, `created_at`, `delivered_at`

### `approvals`
`id`, `tenant_id`, `kind`, `subject_id`, `summary`, `requested_by`, `requested_at`, `status`, `decided_by`, `decided_at`  
Constraints: `UNIQUE (tenant_id, kind, subject_id)`

### `anomalies`
`id`, `tenant_id`, `invoice_id`, `kind`, `detail`, `ref`, `status`, `detected_at`, `dismissed_at`, `dismissed_by`  
Constraints: `UNIQUE (tenant_id, ref)`

### `adjustments`
`id`, `tenant_id`, `invoice_id`, `kind`, `event_date`, `paise`, `source`, `source_ref`, `approximate`, `note`, `created_at`  
Constraints: `UNIQUE (tenant_id, invoice_id, source_ref)`

### `evidence`
`id`, `tenant_id`, `invoice_id`, `kind`, `filename`, `content_type`, `sha256`, `size`, `note`, `uploaded_by`, `uploaded_at`, `data`  
Constraints: `UNIQUE (tenant_id, invoice_id, sha256)`

### `stopped_numbers`
`tenant_id`, `number_hash`, `stopped_at`  
Constraints: `PRIMARY KEY (tenant_id, number_hash)`

### `audit_log`
`id`, `tenant_id`, `actor`, `action`, `detail`, `at`

### Columns added by migrations

- `invoices`: `unposted_paise`, `receipts_json`
- `privacy_requests`: `verified_last4`, `verified_at`
- `terms_offers`: `verified_last4`, `verified_at`
- `buyers`: `agreed_days`, `agreement_from`, `language`, `opt_in_source`, `opted_out_at`, `email`, `preferred_channel`, `consent_channels`
- `reminder_events`: `provider_message_id`, `error`, `template`, `language`, `attempts`, `next_attempt_at`, `created_at`, `delivered_at`, `read_at`, `recipient`
- `audit_log`: `seq`, `prev_hash`, `entry_hash`

## Control database (API keys, tenant list, scans)

### `owner_bot`
`key`, `tenant_id`, `expires_at`

### `leases`
`name`, `holder`, `expires_at`

### `idempotency`
`scope`, `ikey`, `req_hash`, `status`, `body`, `content_type`, `created_at`  
Constraints: `PRIMARY KEY (scope, ikey)`

### `message_index`
`message_id`, `tenant_id`

### `scans`
`id`, `created_at`, `expires_at`, `unlocked`, `ip_hash`, `result`

### `scan_leads`
`id`, `email`, `consent_at`, `scan_id`, `ip_hash`

### `users`
`id`, `tenant_id`, `email`, `name`, `role`, `pw_hash`, `active`, `created_at`, `last_login`

### `advisers`
`id`, `email`, `name`, `pw_hash`, `active`, `created_at`, `last_login`

### `adviser_grants`
`adviser_id`, `tenant_id`, `role`, `granted_by`, `granted_at`, `revoked_at`  
Constraints: `PRIMARY KEY (adviser_id, tenant_id)`

### `tenants`
`id`, `name`, `key_hash`, `db_url`, `active`, `created_at`

### `api_keys`
`id`, `tenant_id`, `key_hash`, `label`, `scope`, `created_at`, `expires_at`, `revoked_at`
