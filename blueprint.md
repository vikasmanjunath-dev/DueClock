# blueprint.md — HOW
Detail not repeated here: routes `docs/API_Reference.md`, tables `docs/Data_Model.md`, env/CLI `docs/CLI_and_Config.md`, rules `docs/Rules_Index.md` + `docs/Statutory_Rules.md`, security notes `docs/Security.md`, tests `docs/Testing.md`, UI tokens `docs/Design_System.md` (generated or maintained; drift tests exist). Tags [F]/[A]/[R].

## 1 Overview, scope
Python 3.12 FastAPI app (`dueclock/core`), Windows connector (`dueclock/connector`), SDKs (`sdk/`). Boundary: reads Tally, computes statute, messages buyers (opt-in), matches bank credits, never writes to Tally (G1).

## 2 Architecture (C4)
```mermaid
flowchart LR
  Tally[(TallyPrime :9000)] -->|XML read-only| Conn[Connector Win PC]
  Conn -->|HTTPS sync, scoped key| Core[Core FastAPI]
  Owner((U1/U2 browser)) -->|cookie+CSRF| Core
  Buyer((U3 browser)) -->|signed link| Core
  Core --> DB[(SQLite/PostgreSQL tenant DB)]
  Core --> Ctl[(Control DB)]
  Core -->|opt-in only| WA[WhatsApp/SMS/SMTP]
  Worker[Scheduler worker] --> DB
  Worker --> Ctl
  Core -->|signed webhooks| Ext[Partner endpoints]
```
L2 components → `docs/Architecture.md` (engine = pure functions; store = only DB access; reminders claim-first). Trust boundaries: TB1 connector↔core (key), TB2 browser↔core (session/link), TB3 core↔providers (secrets), TB4 tenant↔tenant (D-004).

## 3 Stack
| Choice | Why | Rejected |
|---|---|---|
| FastAPI+pydantic, server-rendered HTML | small, typed, CSP-friendly, no inline JS | SPA (CSP/a11y cost) |
| SQLite dev / PostgreSQL 16 prod behind one `Database` wrapper | 3 test modes cover both | ORM (hides tenant filter) |
| Rules in pure Python, cross-checked against exact Decimal | reproducible, mutation-testable | LLM calculation (D-001) |
| httpx, cryptography (AES-GCM, RSA verify), pypdf, segno | maintained libraries | home-made crypto |
| pytest+Hypothesis, `scripts/test_postgres.sh` | property tests + DB matrix | mocks only |

## 4 Data
Tables: `docs/Data_Model.md` (tenant tables carry `tenant_id`; PG RLS). Lifecycle: invoices upserted by Tally GUID; events/evidence/audit append-only; retention `privacy.run_retention` (views 365 d, sent webhooks 30 d). Migrations additive and ledgered (`migrations.py`), self-heal columns re-add test. Erasure: D-007.

## 5 Interfaces
`/v1` REST (versioned path), `X-API-Key` scoped keys, `Idempotency-Key` on writes (24 h), HMAC webhooks with SSRF guard. Error model: 4xx `{detail}`; unexpected 500 `{detail:"internal error", reference}` (logged once, B-019). Body caps: /p/ 3 MB, /app/ 12 MB (B-010), /v1/ 25 MB (undeclared size refused except provider callbacks, T-059). Limits: per key, per link 5/h, per address on /p/ POST 60/10 min, login per address.

## 6 Key flows
```mermaid
sequenceDiagram
  participant C as Connector
  participant K as Core
  participant S as Store
  participant P as Provider
  C->>K: POST /v1/connector/sync (changed bills only)
  K->>S: upsert by GUID (idempotent)
  Note over K,S: scheduler pass, lease holder only
  K->>S: INSERT step claim UNIQUE(invoice,step)
  alt claim won
    K->>P: send (timeout 15-20 s)
    alt provider fails
      K->>S: mark failed, fallback channel next pass
    end
  else claim lost (second server)
    K-->>K: skip, no double send
  end
```
Worst path 1: provider or webhook receiver hangs → timeout, failed event, fallback; per-endpoint skip + 90 s budget (B-011). Worst path 2: two servers or two people act at once → conditional-UPDATE claims (B-015, B-016).

## 7 NFRs (numbers)
| NFR | Target | Measured now [F] |
|---|---|---|
| Availability | ≥99.5% per 30 d (KR3.1) | no host yet |
| RPO / RTO | ≤24 h / ≤30 min (KR3.2) | data step measured locally: 100 customers × 2,000 invoices (87 MB) backup 1.8 s, restore 0.3 s (`scripts/restore_timing.py`); full RTO on a host still unmeasured (T-016) |
| Owner page p95 | ≤1.0 s; insights/report ≤2.5 s at 5,000 invoices (G5) | 0.4 s; 1.9–2.0 s |
| Scheduler pass | 1,000 tenants ≤10 min, ≤2 s each | 23 s, p95 0.12 s (mock sender) |
| Interest precision | ≤0.01 Rs vs exact Decimal | within 0.01 (`test_money_precision.py`) |
| Accessibility | automated WCAG checks 0 findings; human audit done | automated 0; human audit not done |
| Logs | no secret/PII | redaction tested |
Cost ceiling: not planned here (owner).

## 8 Security & privacy
| STRIDE | Threat | Control (test) |
|---|---|---|
| S | stolen/forged key or link | scoped keys with expiry, owner session idle 2 h (`DUECLOCK_SESSION_IDLE_MINUTES`) and 12 h absolute (T-069), HMAC links, SameSite=Strict+CSRF, OTP for terms (`test_users_roles`, `test_oidc`) |
| T | altered records | hash-chained audit, signed certificates, evidence hashes (`test_auditchain`) |
| R | "I never agreed" | terms text hash, phone-code evidence, IP/UA hashes |
| I | PII leak | AES-GCM per-tenant fields, log redaction (B-013), k-anon benchmarks (D-008), erasure sweep (B-020) |
| D | floods, oversize | body caps, rate limits, budgets, connection limits (keep-alive 5 s, 500 connections, 16 KB headers; T-064), fuzz tests |
| E | role bypass | `rbac.allowed` on every route (`test_authorization_sweep.py`), adviser bulk guard-rails |
Secrets: env only; scanner in CI (`secrets.yml`), which read no files before d237a12 (B-034). Git history checked with the same rules 2026-12-25: only test placeholders [F]. NUL characters are dropped from text parameters at the store (B-035). PII map: `docs/Security.md`.

## 9 AI components
None in the decision path (D-001). Template drafting with word-list safety checks (`policy.py`); no model, so no eval harness. If a model is ever added: eval set + human review gate + new ADR.

## 10 Infra & delivery
Envs: dev (SQLite), prod (PostgreSQL, `DUECLOCK_ENV=production` preflight blocks unsafe config). Deploy files: `Dockerfile`, `fly.toml`, `render.yaml`, `vercel.json`; host = D-010. CI: `tests.yml` (T-004), `audit.yml` (T-003), `secrets.yml`; `fly-deploy.yml` runs on push to `main` and deploys only after `tests.yml` passes (D-013); no repo secrets and no branch protection, last 3 deploy runs failed [F 2026-12-23]. Dependencies are version ranges, no lock file: CI and local can resolve differently. Flags `flags.py`. Rollback: image redeploy; migrations additive (expand/contract).

## 11 Observability
`/v1/metrics` (token), `/v1/slo`, generated `deploy/alerts.yml` (availability, p95, scheduler stale, reminder errors, backup stale, restore drill). Multi-process view `DUECLOCK_METRICS_MULTIPROC=1`. Logs redacted; every 500 carries a reference.

## 12 Test strategy
Layers/targets: `docs/Testing.md`. Coverage 85% of `dueclock` on SQLite [F 2026-12-23]; target ≥85% per core module, gaps listed with a reason (PG-only code runs in the CI postgres job). Release gate (KR4.2): SQLite + 3 PG passes green, `scan_secrets` clean, docs drift test, mutation 30/30 after clock changes. Not coverable without outside: live providers, installer on clean PC, real bank statements.

## 13 Repo layout
`dueclock/core` app (request models `schemas.py`, public buyer routes `buyer_routes.py`, bank matching `bank_routes.py`, consent/reminders/webhooks `reminder_routes.py`, owner screen `owner_ui.py`, the rest `api.py`) · `dueclock/connector` agent · `sdk/` · `tests/{core,connector,fixtures}` · `scripts/` (make_docs, mutate_clock, test_postgres, scan_secrets, export_tracker_md, check_os_files) · `docs/` · `deploy/` · `packaging/windows` · `blueprint/` (xlsx roadmap, reviewer pack). Conventions: store is the only SQL; engine pure; every new route is covered automatically by the authz sweep and fuzz tests.

## 14 ADR log
| ID | Decision | Consequence / reversibility | Revisit |
|---|---|---|---|
| D-001 | Rules engine, no LLM for numbers or legal text | reproducible, reviewable; slower to add rules; permanent for calc | never for calc |
| D-002 | Connector read-only, durable queue | trust; no write-back features; reversible with opt-in design | owner demand |
| D-003 | Claim-first idempotency (UNIQUE rows, conditional UPDATE) | no double sends or payments; needs a unique key per action | new action types |
| D-004 | Tenant filter in store + PG RLS; 3 DB modes tested | isolation provable; costs test time | scale |
| D-005 | Server-rendered owner UI, SameSite=Strict cookie, CSRF, no inline JS | a11y and security; less dynamic UI | native app need |
| D-006 | "Today" = IST calendar (`ist_today`, `ist_date`) | removes 5.5 h/day off-by-one; India-only | non-India users |
| D-007 | Erasure anonymises; keeps books, evidence files, accepted agreements | limitation-period proof; privacy trade-off; policy reversible | Q-002 |
| D-008 | Benchmarks k=10, count bands of 5, monthly freeze, hold unless ≥2 members moved | blocks single join/leave differencing; staler data | real data |
| D-009 | Scheduler in-process default, optional worker, lease | simple start, scalable later | >1,000 tenants |
| D-010 | Host Fly.io app + managed PostgreSQL [A] (matrix below) | uses existing `fly.toml`; reversible | K2 |
| D-011 | Upgrade to Starlette 1.x / FastAPI 0.16x; lifespan wrapper in `scheduler.attach` (P-12) | clears advisories; docs regenerated per FastAPI version | after suites green |
| D-012 | One SDK + header detection for CSV exports; no per-vendor connectors until a real export exists | low cost; lower coverage | a real second export |
| D-013 | Accepted 2026-12-23: deploy job `needs` the test jobs. Weighted /100 (blocks red deploy 50, effort 20, owner control 30) [A]: gated job 90, branch protection 78, manual-only dispatch 70 | a red commit cannot reach the host; deploy waits for the suites; reversible | deploy wait >15 min, or a second host |
| D-014 | Accepted 2026-12-23: M3 exit = CI green on HEAD + T-059; other T-058..T-070 are stretch. Options: all gate M3 (delays exit by new scope) / split / move all to M6 (loses the body-cap fix) | M4 is owner-gated, so stretch work costs no pilot time; reversible | pilot starts, or a stretch task finds a P0 |

D-010 scoring (weight × score/5; scores are judgement [A]):
| Criterion | W | Fly.io | Render | Vercel | VPS |
|---|---|---|---|---|---|
| Always-on scheduler | 30 | 5 | 5 | 2 | 5 |
| Managed PostgreSQL nearby | 20 | 4 | 4 | 3 | 2 |
| India-region latency | 15 | 5 | 3 | 4 | 4 |
| Low ops burden | 20 | 3 | 4 | 5 | 1 |
| Deploy file already in repo | 15 | 5 | 5 | 4 | 1 |
| **Total /500** | | **440** | 430 | 340 | 285 |

## Risk register (P×I, 1–5)
| ID | Risk | P | I | Score | Mitigation | Owner | Trigger |
|---|---|---|---|---|---|---|---|
| R-001 | Statutory reading wrong | 4 | 5 | 20 | reviewer pack, flags stay visible, K3 | owner+reviewer | any ruling change |
| R-002 | Tally releases differ | 4 | 4 | 16 | fixture matrix F-003, diagnostics, K1 | dev | parse failure in pilot |
| R-003 | No always-on host → missed reminders | 4 | 4 | 16 | D-010, F-005, stale alerts | owner | scheduler_stale alert |
| R-004 | WhatsApp template rejected | 3 | 4 | 12 | SMS/email fallback | owner | provider rejection |
| R-005 | Framework advisories | 4 | 3 | 12 | body caps; upgraded (T-001); weekly audit (T-003) | dev | pip-audit finding |
| R-006 | Benchmark re-identification | 2 | 5 | 10 | D-008, opt-in | dev | any group <k published |
| R-007 | Write-back breaks read-only promise | 1 | 5 | 5 | not built; G1 test | dev | feature request |
| R-008 | Unreviewed Hindi/Kannada shown | 3 | 4 | 12 | production gate `language_review` | owner | prod flag change |
| R-009 | Test wall-time blocks releases | 3 | 2 | 6 | T-005 slow marker if needed | dev | suite >15 min plugged in |
| R-010 | Single developer; owner-dependent externals | 4 | 3 | 12 | blockers visible, parallel lanes | owner | externals idle >2 weeks |
| R-011 | Large books slow insights | 2 | 2 | 4 | T-008 adaptive runs | dev | >20,000 invoices |
| R-012 | Upgrade regressions (Starlette 1.x) | 3 | 3 | 9 | isolated venv, full suites, D-011 | dev | any suite failure |

## Assumptions (falsify first)
| ID | Assumption | Falsify by |
|---|---|---|
| A-001 | Target PCs run TallyPrime with the local XML port enabled | pilot sync (KR2.3) |
| A-002 | Buyers reachable on WhatsApp/UPI | provider delivery logs (KR5.1) |
| A-003 | Reviewer available by 2027-02 | date passes without rulings (K3 path) |
| A-004 | ≈25 productive dev hours/week | tracker velocity after 2 weeks |
| A-005 | Managed PostgreSQL 16 available near India | D-010 spike (T-016) |
| A-006 | India-only, IST | any non-IST user |
| A-007 | ≤5,000 open invoices per business | pilot data |
| A-008 | ≥3 pilot businesses recruitable by owner | 2027-04-30 (K4) |
| A-009 | UPI deep link works without a payment gateway | real-phone test (T-017) |

## Open questions
Q-001 SMS provider and any registration it needs — owner. Q-002 Should accepted agreements and buyer-sent files be erasable after the limitation period (D-007)? — owner+reviewer. Q-003 Pilot businesses and dates — owner. Q-004 (resolved 2026-11-30: PR #1 opened).

## Glossary
MSMED Act ss.15–16: credit-period and interest limits; s.43B(h): income-tax year-end rule; ruling: reviewer decision parameter; claim: unique DB row taken before an action; lease: single-scheduler lock; IST: Indian calendar day.
