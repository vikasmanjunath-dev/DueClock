# Security model

Technical controls only. Legal and privacy-law review is a separate task (tracker items F-048 and R-07).

## Assets and boundaries
- **Customer's books:** never written. The connector refuses any request that is not an export.
- **Customer data:** invoices, buyer names and mobile numbers, bank credits, evidence files. One database or schema per deployment; every query filtered by `tenant_id`.
- **Secrets:** API keys (stored as SHA-256 hashes, shown once), `DUECLOCK_TOKEN_SECRET`, database password, WhatsApp, SMS and SMTP credentials.
- **Public surface:** buyer pages (`/p/{token}`), the exposure scan, WhatsApp webhook, health. Everything under `/v1` needs a key; `/app` needs a session.

## Controls in the code
| Area | Control |
|---|---|
| API keys | Random, hashed; scopes `connector` (only `/v1/connector/*`), `read` (GET only), `full`; optional expiry; revoke; deactivated tenants cut off all keys. |
| Users and roles | Optional sign-in by email and password (scrypt, 10+ characters, unknown emails cost the same time); roles owner, manager, accountant, viewer enforced on every `/app` request; disabling a user ends their session at once; there is always one active owner; firm reminders can require a second person's approval (a requester cannot approve their own request). |
| Webhooks | HMAC-signed with a timestamp (replay window), https only, private, loopback and link-local destinations refused at registration and again at delivery. |
| API rate limit | 600 requests a minute per key by default, in memory per process. |
| Owner sessions | Signed cookie (HttpOnly, SameSite strict, Secure behind https), CSRF token on every state-changing form including multipart uploads, login rate limit. |
| Buyer links | Signed, expiring, revocable per invoice; strict Content-Security-Policy (only a hashed stylesheet, no scripts), `no-store`, `noindex`, no framing. |
| Database | Placeholders only (no string-built SQL); PostgreSQL schema isolation, row-level security enabled, access revoked for `anon` and `authenticated`; control database separate from customer data. |
| Webhooks | WhatsApp payload signature (HMAC with the app secret) and verify token checked. |
| Uploads | Fixed list of non-executable types, magic-byte check, 5 MB cap, 25 files per invoice, names sanitised, served as attachments with `nosniff`, deduplicated by SHA-256. |
| Audit | Hash-chained log per tenant (`audit-verify`, anchor); every key, consent, agreement, evidence and adjustment change is recorded. |
| Logs | `redact.py` removes API keys, bearer tokens, database passwords, Supabase and Meta tokens from messages and exceptions. |
| Secrets in code | `scripts/scan_secrets.py` fails on a committed secret (CI: `.github/workflows/secrets.yml`; not yet run on a hosted runner). |
| Production guard | `DUECLOCK_ENV=production` refuses to start without an https public URL, a strong token secret, a PostgreSQL control database, a password, a complete WhatsApp setup and a scheduler or cron secret. |
| Encryption at rest | `vault.py`: AES-256-GCM, a key per business derived (HKDF) from a master key ring (`DUECLOCK_MASTER_KEYS`, `vault-keygen`), tied to the business and field so a value cannot be moved elsewhere. Covers buyer and supplier phone and email, webhook secrets and evidence. `rekey` re-encrypts under the newest key; `vault-status` counts what is encrypted. Preflight warns when no key is set in production. |
| Privacy | `privacy.py`: consent ledger (grant, withdrawal, source, time), buyer page `/p/<token>/privacy`, request queue, export, erasure that anonymises while keeping accounting records, retention job (page views 365 days, delivered webhooks 30, dismissed data checks 365), `breach-report` and `contain-tenant` for incidents. |
| Advisers | An adviser account (made by the operator with `create-adviser`) signs in once and sees only the businesses that granted access, as manager, accountant or viewer, never owner. The role is read from the grant on every request, so removing access or disabling the adviser ends a session at once; every action is recorded under their email. |
| Attribution | Owner-screen actions are recorded under the signed-in person's email. The Team and Advisers pages are owner-only even to read. |
| Online acceptance | Buyer page `/p/<token>/terms`: fixed wording, name and tick required, rate-limited with the other buyer actions. Stores the wording hash and one-way HMAC fingerprints of network address and browser (never the address), so evidence does not hold personal data it does not need. |
| Metrics | `/v1/metrics` and `/v1/slo` need `DUECLOCK_METRICS_TOKEN` and are off (404) without it; labels hold route templates and status classes, never tokens, ids or names. |
| Compression | gzip only for buyer pages, the public scan and the API; never the owner screen, whose pages carry a CSRF token (BREACH). |
| Benchmarks | Opt-in per business; groups under 10 are withheld (their size too); only medians and quartiles are released; no names, ids or individual values. |
| Questions | Plain-language questions map to a fixed list of read-only queries over the signed-in business only; no generated SQL, no model. |
| Owner bot | A phone is bound to one business by a one-time code (15 minutes, hashed, only valid from the phone it was made for); other numbers get no reply; inbound payloads must carry the Meta signature; every change needs a YES read-back and is audited as the owner's WhatsApp; 60 messages an hour per number; contain-tenant unbinds the phone. |
| Buyer assistant | Replies are acted on only when they quote a reminder sent to that exact number (WhatsApp reply context + number match); everything else is ignored silently; payload signature required; 60 messages an hour per number. |
| Draft guard-rails | `policy.py` checks every drafted or edited notice: no threats, third-party pressure, false legal claims, deadline pressure; amounts, dates and sections must come from the invoice data; failing text cannot be downloaded. |
| Owner app (PWA) | The owner screen's CSP allows scripts only from its own origin (`script-src 'self'`), plus its manifest and icons; inline script stays forbidden. The service worker caches only a fixed offline page and icons, never a signed-in response, so nothing about buyers stays on a phone after sign-out. |
| Idempotency | Unique rows for reminder steps, evidence, adjustment sources, audit sequence numbers. |
| Certificates | Content hash plus HMAC signature; `verify` recomputes from the embedded inputs. |

## Known gaps
- Field encryption covers contact details, webhook secrets and evidence; buyer names, invoice amounts and the audit log are not encrypted by the application. Keys live in an environment variable, not a cloud key service. Backups made with `backup-create` are encrypted and a recovery drill exists (`backup-drill`); PostgreSQL customers are not in that archive and scheduled or off-site backups are not built.
- No virus scanning of uploads. Single sign-on is OpenID Connect only (no SAML), signs in existing users and advisers only, and has been tested against a mock provider, not a real one; actions on the owner screen are attributed to the signed-in user only for team, approval and settings changes, not yet for every edit.
- The HMAC certificate signature proves origin only to someone holding the server secret; offline verification proves integrity and recomputation, not issuer (asymmetric signing not built).
- WhatsApp, SMS and SMTP integrations have not been exercised against live providers.
- Rate limiting exists for owner login only; there is no general API rate limit or load test.
- A password and API keys were exposed in screenshots during development; they were rotated, but rotate the database password if not yet done.

## Reporting
Treat any broken audit chain, unexpected key use or evidence hash mismatch as an incident: revoke keys, preserve the database, check hosting access logs.

## Service worker and static assets
- The service worker caches a fixed offline page and icons only; signed-in responses are sent `no-store`.
- Static asset routes serve fixed bytes and take nothing from the request (B-060: a query value once replaced the script body). Any new static route must be a handler with no parameters.
