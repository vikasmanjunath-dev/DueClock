"""Storage: one database per customer, an API-key control plane, and a tenant-scoped repository.

Design (architecture decision D-22/D-23): each customer gets its own database. The same code runs on
SQLite files (pilots) or PostgreSQL (``postgresql://`` URL). Every table also carries ``tenant_id`` and every
query filters on it, so the move to one shared database with row-level security needs no data-model change.

Amounts are stored as integer paise. Dates are ISO text. Ids are text (uuid hex).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
from collections import OrderedDict
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
from .names import buyer_key, legacy_key
from .envcfg import number
from . import auditchain
from .vault import Vault
from .tokens import load_secret
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

TENANT_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS suppliers (
        tenant_id TEXT PRIMARY KEY, business_name TEXT, gstin TEXT, udyam_number TEXT, category TEXT,
        activity TEXT, udyam_registration_date TEXT, upi_vpa TEXT, phone TEXT, email TEXT, updated_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS buyers (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, name TEXT NOT NULL, name_key TEXT NOT NULL, gstin TEXT,
        pan TEXT, mobile TEXT, email TEXT, has_written_agreement INTEGER NOT NULL DEFAULT 0,
        opt_in_at TEXT, created_at TEXT, UNIQUE (tenant_id, name_key, gstin))""",
    """CREATE TABLE IF NOT EXISTS invoices (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, tally_guid TEXT NOT NULL, invoice_number TEXT NOT NULL,
        invoice_date TEXT NOT NULL, delivery_date TEXT, acceptance_date TEXT, buyer_id TEXT NOT NULL,
        amount_paise INTEGER NOT NULL, outstanding_paise INTEGER NOT NULL, agreed_credit_days INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL, promised_date TEXT, paused INTEGER NOT NULL DEFAULT 0, created_at TEXT, updated_at TEXT,
        UNIQUE (tenant_id, tally_guid))""",
    """CREATE TABLE IF NOT EXISTS sync_runs (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, connector_version TEXT, tally_version TEXT, os TEXT,
        started_at TEXT, finished_at TEXT, status TEXT, records_received INTEGER, inserted INTEGER, updated INTEGER,
        unchanged INTEGER, errors INTEGER, error_detail TEXT)""",
    """CREATE TABLE IF NOT EXISTS reminder_events (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, invoice_id TEXT NOT NULL, step TEXT NOT NULL, channel TEXT,
        status TEXT, sent_at TEXT, detail TEXT)""",
    # The idempotency key of the whole reminder system: one row per invoice and step, enforced by the database, not by the caller.
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_reminder_invoice_step ON reminder_events (invoice_id, step)",
    """CREATE TABLE IF NOT EXISTS buyer_links (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, invoice_id TEXT NOT NULL, created_at TEXT, expires_at TEXT NOT NULL,
        revoked INTEGER NOT NULL DEFAULT 0, view_count INTEGER NOT NULL DEFAULT 0, last_viewed_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS buyer_events (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, invoice_id TEXT NOT NULL, link_id TEXT, kind TEXT NOT NULL, payload TEXT, at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS tenant_settings (tenant_id TEXT NOT NULL, k TEXT NOT NULL, v TEXT, PRIMARY KEY (tenant_id, k))""",
    """CREATE TABLE IF NOT EXISTS bank_credits (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, txn_date TEXT NOT NULL, amount_paise INTEGER NOT NULL, utr TEXT, narration TEXT,
        payer_name TEXT, payer_vpa TEXT, source TEXT, status TEXT NOT NULL DEFAULT 'unmatched', matched_paise INTEGER NOT NULL DEFAULT 0,
        dedupe_key TEXT NOT NULL, imported_at TEXT, UNIQUE (tenant_id, dedupe_key))""",
    """CREATE TABLE IF NOT EXISTS matches (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, credit_id TEXT NOT NULL, status TEXT NOT NULL, score REAL, method TEXT, reasons TEXT,
        allocations TEXT NOT NULL, created_at TEXT, confirmed_at TEXT, confirmed_by TEXT)""",
    """CREATE TABLE IF NOT EXISTS payer_aliases (tenant_id TEXT NOT NULL, alias_key TEXT NOT NULL, buyer_id TEXT NOT NULL, PRIMARY KEY (tenant_id, alias_key))""",
    """CREATE TABLE IF NOT EXISTS consent_ledger (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, buyer_id TEXT NOT NULL, purpose TEXT NOT NULL, channel TEXT NOT NULL, action TEXT NOT NULL,
        source TEXT, actor TEXT, at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS privacy_requests (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, buyer_id TEXT NOT NULL, kind TEXT NOT NULL, note TEXT, status TEXT NOT NULL DEFAULT 'open',
        created_at TEXT NOT NULL, due_at TEXT NOT NULL, handled_by TEXT, handled_at TEXT, outcome TEXT)""",
    """CREATE TABLE IF NOT EXISTS terms_offers (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, buyer_id TEXT NOT NULL, days INTEGER NOT NULL, note TEXT, text TEXT NOT NULL, text_sha256 TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'offered', offered_by TEXT, offered_at TEXT NOT NULL, accepted_at TEXT, accepted_name TEXT, ip_hash TEXT, ua_hash TEXT, consent_text TEXT)""",
    """CREATE TABLE IF NOT EXISTS extractions (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, invoice_id TEXT NOT NULL, evidence_id TEXT NOT NULL, doc_type TEXT NOT NULL, body TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'review', created_at TEXT NOT NULL, decided_by TEXT, decided_at TEXT, UNIQUE (tenant_id, evidence_id))""",
    """CREATE TABLE IF NOT EXISTS snapshots (
        tenant_id TEXT NOT NULL, day TEXT NOT NULL, outstanding_paise INTEGER NOT NULL, overdue_paise INTEGER NOT NULL, overdue_count INTEGER NOT NULL, interest_paise INTEGER NOT NULL,
        PRIMARY KEY (tenant_id, day))""",
    """CREATE TABLE IF NOT EXISTS followups (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, buyer_id TEXT NOT NULL, kind TEXT NOT NULL, outcome TEXT NOT NULL, note TEXT,
        promised_date TEXT, next_date TEXT, invoice_numbers TEXT, actor TEXT, at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS terms_otps (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, offer_id TEXT NOT NULL, code_hash TEXT NOT NULL, last4 TEXT NOT NULL, sent_at TEXT NOT NULL, expires_at TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, used INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS tally_batches (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, kind TEXT NOT NULL, as_of TEXT NOT NULL, company TEXT NOT NULL, dr_ledger TEXT NOT NULL, cr_ledger TEXT NOT NULL,
        created_by TEXT, created_at TEXT NOT NULL, reversed_at TEXT, reversed_by TEXT)""",
    """CREATE TABLE IF NOT EXISTS tally_batch_rows (
        batch_id TEXT NOT NULL, tenant_id TEXT NOT NULL, invoice_id TEXT NOT NULL, invoice_number TEXT, buyer TEXT, remote_id TEXT NOT NULL, amount_paise INTEGER NOT NULL,
        voucher_date TEXT NOT NULL, PRIMARY KEY (batch_id, invoice_id))""",
    """CREATE TABLE IF NOT EXISTS webhook_endpoints (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, url TEXT NOT NULL, secret TEXT NOT NULL, events TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL, consecutive_dead INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS webhook_outbox (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, endpoint_id TEXT NOT NULL, event_id TEXT NOT NULL, event_type TEXT NOT NULL, payload TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, next_attempt_at TEXT NOT NULL, last_error TEXT, created_at TEXT NOT NULL, delivered_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS approvals (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, kind TEXT NOT NULL, subject_id TEXT NOT NULL, summary TEXT NOT NULL, requested_by TEXT NOT NULL, requested_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending', decided_by TEXT, decided_at TEXT, UNIQUE (tenant_id, kind, subject_id))""",
    """CREATE TABLE IF NOT EXISTS anomalies (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, invoice_id TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL, ref TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open', detected_at TEXT NOT NULL, dismissed_at TEXT, dismissed_by TEXT, UNIQUE (tenant_id, ref))""",
    """CREATE TABLE IF NOT EXISTS adjustments (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, invoice_id TEXT NOT NULL, kind TEXT NOT NULL, event_date TEXT NOT NULL, paise INTEGER NOT NULL,
        source TEXT NOT NULL, source_ref TEXT NOT NULL, approximate INTEGER NOT NULL DEFAULT 0, note TEXT, created_at TEXT NOT NULL,
        UNIQUE (tenant_id, invoice_id, source_ref))""",
    """CREATE TABLE IF NOT EXISTS evidence (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, invoice_id TEXT NOT NULL, kind TEXT NOT NULL, filename TEXT NOT NULL, content_type TEXT NOT NULL,
        sha256 TEXT NOT NULL, size INTEGER NOT NULL, note TEXT, uploaded_by TEXT, uploaded_at TEXT NOT NULL, data BLOB NOT NULL,
        UNIQUE (tenant_id, invoice_id, sha256))""",
    """CREATE TABLE IF NOT EXISTS stopped_numbers (tenant_id TEXT NOT NULL, number_hash TEXT NOT NULL, stopped_at TEXT NOT NULL, PRIMARY KEY (tenant_id, number_hash))""",
    """CREATE TABLE IF NOT EXISTS audit_log (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, actor TEXT, action TEXT, detail TEXT, at TEXT)""",
    # Lookups always filter on tenant_id and then on one parent record: without these each is a full table scan.
    "CREATE INDEX IF NOT EXISTS ix_invoices ON invoices (tenant_id, buyer_id)",
    "CREATE INDEX IF NOT EXISTS ix_sync_runs ON sync_runs (tenant_id, finished_at)",
    "CREATE INDEX IF NOT EXISTS ix_reminder_events ON reminder_events (tenant_id, invoice_id)",
    "CREATE INDEX IF NOT EXISTS ix_buyer_links ON buyer_links (tenant_id, invoice_id)",
    "CREATE INDEX IF NOT EXISTS ix_buyer_events ON buyer_events (tenant_id, invoice_id)",
    "CREATE INDEX IF NOT EXISTS ix_matches ON matches (tenant_id, credit_id)",
    "CREATE INDEX IF NOT EXISTS ix_payer_aliases ON payer_aliases (tenant_id, buyer_id)",
    "CREATE INDEX IF NOT EXISTS ix_consent_ledger ON consent_ledger (tenant_id, buyer_id)",
    "CREATE INDEX IF NOT EXISTS ix_privacy_requests ON privacy_requests (tenant_id, buyer_id)",
    "CREATE INDEX IF NOT EXISTS ix_terms_offers ON terms_offers (tenant_id, buyer_id)",
    "CREATE INDEX IF NOT EXISTS ix_terms_otps ON terms_otps (tenant_id)",
    "CREATE INDEX IF NOT EXISTS ix_followups ON followups (tenant_id, buyer_id)",
    "CREATE INDEX IF NOT EXISTS ix_tally_batches ON tally_batches (tenant_id)",
    "CREATE INDEX IF NOT EXISTS ix_tally_batch_rows ON tally_batch_rows (tenant_id, invoice_id)",
    "CREATE INDEX IF NOT EXISTS ix_webhook_endpoints ON webhook_endpoints (tenant_id)",
    "CREATE INDEX IF NOT EXISTS ix_webhook_outbox ON webhook_outbox (tenant_id, endpoint_id)",
    "CREATE INDEX IF NOT EXISTS ix_extractions ON extractions (tenant_id, invoice_id)",
    "CREATE INDEX IF NOT EXISTS ix_anomalies ON anomalies (tenant_id, invoice_id)",
    "CREATE INDEX IF NOT EXISTS ix_audit_log ON audit_log (tenant_id, at)",
]
MIGRATIONS = [
    ("invoices", "unposted_paise", "INTEGER DEFAULT 0"), ("invoices", "receipts_json", "TEXT"),
    ("privacy_requests", "verified_last4", "TEXT"), ("privacy_requests", "verified_at", "TEXT"),
    ("terms_offers", "verified_last4", "TEXT"), ("terms_offers", "verified_at", "TEXT"), ("buyers", "agreed_days", "INTEGER DEFAULT 0"), ("buyers", "agreement_from", "TEXT"), ("buyers", "language", "TEXT DEFAULT 'en'"), ("buyers", "opt_in_source", "TEXT"), ("buyers", "opted_out_at", "TEXT"),
    ("reminder_events", "provider_message_id", "TEXT"), ("reminder_events", "error", "TEXT"), ("reminder_events", "template", "TEXT"),
    ("reminder_events", "language", "TEXT"), ("reminder_events", "attempts", "INTEGER DEFAULT 0"),
    ("reminder_events", "next_attempt_at", "TEXT"), ("reminder_events", "created_at", "TEXT"),
    ("reminder_events", "delivered_at", "TEXT"), ("reminder_events", "read_at", "TEXT"),
    ("buyers", "email", "TEXT"), ("buyers", "preferred_channel", "TEXT"), ("buyers", "consent_channels", "TEXT"),
    ("reminder_events", "recipient", "TEXT"),
    ("audit_log", "seq", "INTEGER"), ("audit_log", "prev_hash", "TEXT"), ("audit_log", "entry_hash", "TEXT"),
]
CONTROL_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS owner_bot (key TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, expires_at INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS leases (name TEXT PRIMARY KEY, holder TEXT NOT NULL, expires_at INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS idempotency (
        scope TEXT NOT NULL, ikey TEXT NOT NULL, req_hash TEXT NOT NULL, status INTEGER NOT NULL DEFAULT 0, body TEXT, content_type TEXT, created_at INTEGER NOT NULL, PRIMARY KEY (scope, ikey))""",
    """CREATE TABLE IF NOT EXISTS message_index (message_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS scans (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, expires_at TEXT NOT NULL, unlocked INTEGER NOT NULL DEFAULT 0, ip_hash TEXT, result TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS scan_leads (id TEXT PRIMARY KEY, email TEXT NOT NULL, consent_at TEXT NOT NULL, scan_id TEXT, ip_hash TEXT)""",
    """CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, role TEXT NOT NULL, pw_hash TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, last_login TEXT)""",
    """CREATE TABLE IF NOT EXISTS advisers (
        id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, pw_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, last_login TEXT)""",
    """CREATE TABLE IF NOT EXISTS adviser_grants (
        adviser_id TEXT NOT NULL, tenant_id TEXT NOT NULL, role TEXT NOT NULL, granted_by TEXT NOT NULL, granted_at TEXT NOT NULL, revoked_at TEXT, PRIMARY KEY (adviser_id, tenant_id))""",
    """CREATE TABLE IF NOT EXISTS tenants (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, key_hash TEXT NOT NULL UNIQUE, db_url TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1, created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS api_keys (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, key_hash TEXT NOT NULL UNIQUE, label TEXT NOT NULL, scope TEXT NOT NULL,
        created_at TEXT NOT NULL, expires_at TEXT, revoked_at TEXT)""",
    "CREATE INDEX IF NOT EXISTS ix_api_keys ON api_keys (tenant_id)",
    "CREATE INDEX IF NOT EXISTS ix_users ON users (tenant_id)",
    "CREATE INDEX IF NOT EXISTS ix_adviser_grants ON adviser_grants (tenant_id)",
]
KEY_SCOPES = ("connector", "read", "full")          # connector: /v1/connector/* only; read: GET only; full: everything (the original tenant key)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def to_paise(rupees: float) -> int:
    return int(round(float(rupees) * 100))


def to_rupees(paise: int) -> float:
    return round(paise / 100.0, 2)


SEEN_WINDOW_DAYS = 30      # a bank credit can be a receipt Tally already shows only if Tally showed it on the bank date or up to this long after


def _load_receipts(row: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return json.loads((row or {}).get("receipts_json") or "null") or {"open": [], "seen": []}


def _claim(book: Dict[str, Any], credit: Dict[str, Any], paise: int, match_id: Optional[str], in_tally: Optional[bool] = None) -> int:
    """The part of ``paise`` from this credit that Tally already reflects; with ``match_id``, mark those receipts as taken by it.

    A credit that was undone gets its own receipts back, in part or in full. Otherwise only an exact amount counts (one receipt, or all the
    unclaimed ones together) noticed on or soon after the bank date: a looser rule could swallow a genuinely new payment.

    ``in_tally`` is the owner's answer and overrides the rule: False, this is new money; True, Tally already shows it, so any unclaimed
    receipt may be used, in part, leaving the rest for another credit (one receipt paid by two transfers, TDS, rounding)."""
    if in_tally is False:
        return 0
    free = [x for x in book["seen"] if x["m"] is None]
    take = [x for x in free if x["c"] == credit["id"]]
    if not take:
        day = date.fromisoformat(credit["txn_date"])
        near = [x for x in free if 0 <= (date.fromisoformat(x["d"]) - day).days <= SEEN_WINDOW_DAYS]
        exact = next((x for x in near if x["p"] == paise), None)
        take = [exact] if exact else (near if sum(x["p"] for x in near) == paise else [])
    if in_tally:
        take = take + [x for x in free if not any(x is t for t in take)]
    got = 0
    for x in take:
        use = min(x["p"], paise - got)
        if use <= 0:
            break
        got += use
        if match_id is not None:
            if x["p"] > use:
                book["seen"].append(dict(x, p=x["p"] - use))
            x.update(p=use, m=match_id, c=credit["id"])
    return got


def _tally_moved(book: Dict[str, Any], received: int, reversed_: int, paid: int, unposted_after: int) -> None:
    """Record what a sync showed: money newly off the balance, or a receipt taken back."""
    today = ist_date(now_iso())
    for o in book["open"]:                                  # oldest match first: Tally now shows the money it was holding
        use = min(o["p"], received)
        if use:
            book["seen"].append({"d": today, "p": use, "m": o["m"], "c": o["c"], "u": 1})      # u: dated only by the bank match, no record from Tally
            o["p"] -= use
            received -= use
    if received:
        book["seen"].append({"d": today, "p": received, "m": None, "c": None})
    if reversed_:                                           # deleted or bounced in Tally: it can no longer stand for a later payment
        excess = sum(x["p"] for x in book["seen"]) - paid
        for x in sorted(reversed(book["seen"]), key=lambda x: x["m"] is not None):
            cut = min(x["p"], max(0, excess))
            x["p"] -= cut
            excess -= cut
    over = sum(o["p"] for o in book["open"]) - unposted_after
    for o in reversed(book["open"]):
        cut = min(o["p"], max(0, over))
        o["p"] -= cut
        over -= cut
    book["open"] = [o for o in book["open"] if o["p"]]
    book["seen"] = [x for x in book["seen"] if x["p"]]


SCHEMA_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,40}$")


def split_schema_param(url: str) -> Tuple[str, Optional[str]]:
    """`postgresql://u@h/db?schema=dueclock&sslmode=require` -> (url without `schema`, 'dueclock'). libpq would reject the unknown parameter."""
    parsed = urlparse(url)
    q = parse_qs(parsed.query, keep_blank_values=True)
    schema = (q.pop("schema", [None])[0])
    if schema is not None and not SCHEMA_NAME.match(schema):
        raise ValueError("schema must be lowercase letters, digits and underscores (max 41 characters)")
    return urlunparse(parsed._replace(query=urlencode({k: v[0] for k, v in q.items()}))), schema


def _no_nul(params: Tuple) -> Tuple:
    """A NUL character is never part of a name, note or address, and PostgreSQL refuses it outright (SQLite would keep it). Dropped from every text parameter so both behave alike."""
    if any(isinstance(v, str) and "\x00" in v for v in params):
        return tuple(v.replace("\x00", "") if isinstance(v, str) else v for v in params)
    return params


def _plain(v: Any) -> Any:
    """PostgreSQL returns SUM() of bigint as Decimal; the rest of the code expects int/float."""
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


class Database:
    """Thin portable wrapper over sqlite3 or psycopg2. SQL uses ``?`` placeholders."""

    def __init__(self, url: str):
        self.url = url
        self.lock = threading.RLock()
        self._depth = 0
        self._tx_open = False                                # PostgreSQL: has this transaction already had its search_path set?
        if url.startswith(("postgres://", "postgresql://")):
            import psycopg2
            import psycopg2.extras
            self.kind = "pg"
            clean, self.schema = split_schema_param(url)
            self._dsn = clean
            self._stmt_ms = number("DUECLOCK_DB_STATEMENT_TIMEOUT_MS")   # per transaction, so it also works through a transaction pooler; 0 = off
            self.conn = psycopg2.connect(clean)
            self._cursor_factory = psycopg2.extras.RealDictCursor
            if self.schema:                                  # shared database: all customers live in one dedicated schema
                with self.conn.cursor() as c:
                    c.execute("SELECT pg_advisory_xact_lock(727274)")          # concurrent CREATE SCHEMA IF NOT EXISTS races in the catalog
                    c.execute(f'CREATE SCHEMA IF NOT EXISTS "{self.schema}"')
                self.conn.commit()
            # The schema is selected with SET LOCAL at the start of EVERY transaction (see _prefix), never per session, so this also works
            # through a transaction-mode pooler (Supabase port 6543), where consecutive transactions may run on different server connections.
        else:
            self.kind = "sqlite"
            path = url.replace("sqlite:///", "")
            if path != ":memory:":
                os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            self._path = path
            self._open_sqlite()
            self._cursor_factory = None

    def _open_sqlite(self) -> None:
        self.conn = sqlite3.connect(self._path, check_same_thread=False, timeout=number("DUECLOCK_SQLITE_BUSY_SECONDS"))      # wait this long for another process's write lock (SQLite's default is 5 s)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")

    def _sql(self, sql: str) -> str:
        # psycopg2 treats every % as a parameter marker: literal percent signs (LIKE patterns) must be doubled first.
        return sql.replace("%", "%%").replace("?", "%s") if self.kind == "pg" else sql

    def _cur(self):
        if self.kind == "sqlite" and self.conn is None:                       # closed while idle to save a file handle: reopen
            self._open_sqlite()
        if self.kind == "pg" and self.conn.closed and self._depth == 0:       # psycopg2 already knows the connection is gone
            self._reconnect()
        return self.conn.cursor(cursor_factory=self._cursor_factory) if self.kind == "pg" else self.conn.cursor()

    def _prefix(self) -> str:
        """First statement of a PostgreSQL transaction carries `SET LOCAL search_path` and `statement_timeout` (same round trip, simple-query protocol). A runaway query is cancelled instead of holding a shared connection for every customer."""
        if self.kind == "pg" and not self._tx_open:
            self._tx_open = True
            return (f'SET LOCAL search_path TO "{self.schema}"; ' if self.schema else "") + (f"SET LOCAL statement_timeout = {self._stmt_ms}; " if self._stmt_ms else "")
        return ""

    def close_idle(self) -> bool:
        """Close this connection if nobody is using it; it reopens by itself on next use (PostgreSQL, and SQLite files; never an in-memory database). Returns whether it was closed."""
        if self._depth != 0 or (self.kind == "sqlite" and (self._path == ":memory:" or self.conn is None)) or not self.lock.acquire(blocking=False):
            return False
        try:
            if self._depth != 0:
                return False
            if self.kind == "pg":
                if self.conn.closed:
                    return False
                self.conn.close()
                self._tx_open = False
            else:
                self.conn.close()
                self.conn = None
            return True
        finally:
            self.lock.release()

    def _lost(self, e: BaseException) -> bool:
        """PostgreSQL only: the server or a pooler dropped our connection (restart, idle timeout, failover)."""
        if self.kind != "pg":
            return False
        import psycopg2
        return isinstance(e, (psycopg2.OperationalError, psycopg2.InterfaceError))

    def _reconnect(self) -> None:
        """Open a fresh connection after the old one was lost. Only ever called outside a transaction (a lost transaction cannot be resumed)."""
        import psycopg2
        try:
            self.conn.close()
        except Exception:                                  # noqa: BLE001 - the old connection is already dead
            pass
        self.conn = psycopg2.connect(self._dsn)
        self._tx_open = False

    def _commit(self) -> None:
        self.conn.commit()
        self._tx_open = False

    def _rollback(self) -> None:
        self.conn.rollback()
        self._tx_open = False

    @contextmanager
    def schema_lock(self):
        """Serialise schema setup: PostgreSQL advisory lock inside one transaction across processes; a process-wide lock on SQLite."""
        if self.kind != "pg":
            with _SCHEMA_THREADS:                            # SQLite: threads in one process take turns (other processes wait on the busy timeout)
                yield
            return
        with self.transaction():
            self.execute("SELECT pg_advisory_xact_lock(727274)")
            yield

    def lock_down(self) -> None:
        """PostgreSQL only. Our tables must never be reachable through a hosted REST layer (Supabase exposes `public` to its anon/authenticated roles):
        enable row-level security with no policies, and revoke those roles' privileges. Our own connection owns the tables and is unaffected."""
        if self.kind != "pg":
            return
        for r in self.query("SELECT c.relname AS t FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                            "WHERE n.nspname = current_schema() AND c.relkind = 'r' AND NOT c.relrowsecurity"):          # only tables not yet locked: no needless DDL locks
            self.execute(f'ALTER TABLE "{r["t"]}" ENABLE ROW LEVEL SECURITY')
        self.execute("""DO $$
            DECLARE r text;
            BEGIN
              FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                  EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA %I FROM %I', current_schema(), r);
                  EXECUTE format('REVOKE ALL ON SCHEMA %I FROM %I', current_schema(), r);
                END IF;
              END LOOP;
            END $$""")

    def _ddl(self, sql: str) -> str:
        """SQLite INTEGER is 64-bit; PostgreSQL INTEGER is 32-bit (paise overflow above ~Rs 2.1 crore) and REAL is 4-byte. Widen both."""
        if self.kind != "pg":
            return sql
        return re.sub(r"\bBLOB\b", "BYTEA", re.sub(r"\bINTEGER\b", "BIGINT", re.sub(r"\bREAL\b", "DOUBLE PRECISION", sql)))

    def insert_unique(self, sql: str, params: Tuple = ()) -> bool:
        """INSERT that returns False on a UNIQUE violation (anything else raises). Never aborts an enclosing transaction (savepoint on PostgreSQL)."""
        params = _no_nul(params)
        with self.lock:
            cur = self._cur()
            if self.kind == "pg":
                import psycopg2.errors
                try:
                    cur.execute(self._prefix() + "SAVEPOINT dc_unique")
                except Exception as e:
                    if not (self._depth == 0 and self._lost(e)):
                        raise
                    self._reconnect()                                          # dropped connection before anything was written: reconnect once
                    cur = self._cur()
                    cur.execute(self._prefix() + "SAVEPOINT dc_unique")
                try:
                    cur.execute(self._sql(sql), params)
                except psycopg2.errors.UniqueViolation:
                    cur.execute("ROLLBACK TO SAVEPOINT dc_unique")
                    if self._depth == 0:
                        self._rollback()
                    return False
                except Exception:
                    if self._depth == 0:
                        self._rollback()
                    raise
                cur.execute("RELEASE SAVEPOINT dc_unique")
            else:
                try:
                    cur.execute(sql, params)
                except sqlite3.IntegrityError as e:
                    if "UNIQUE" in str(e).upper():
                        return False
                    raise
            if self._depth == 0:
                self._commit()
            return True

    def execute(self, sql: str, params: Tuple = ()) -> int:
        params = _no_nul(params)
        with self.lock:
            cur = self._cur()
            try:
                cur.execute(self._prefix() + self._sql(sql), params)
            except Exception as e:
                if self._depth == 0 and self._lost(e):          # dropped connection, nothing committed yet: reconnect once and run the statement again
                    self._reconnect()
                    cur = self._cur()
                    cur.execute(self._prefix() + self._sql(sql), params)
                else:
                    if self._depth == 0 and self.kind == "pg":
                        self._rollback()                      # never leave the connection in an aborted transaction
                    raise
            if self._depth == 0:
                self._commit()
            return cur.rowcount

    def query(self, sql: str, params: Tuple = ()) -> List[Dict[str, Any]]:
        params = _no_nul(params)
        with self.lock:
            cur = self._cur()
            try:
                try:
                    cur.execute(self._prefix() + self._sql(sql), params)
                    rows = [{k: _plain(v) for k, v in dict(r).items()} for r in cur.fetchall()]
                except Exception as e:
                    if not (self._depth == 0 and self._lost(e)):
                        raise
                    self._reconnect()                                  # dropped connection: reconnect once and read again (reads are safe to repeat)
                    cur = self._cur()
                    cur.execute(self._prefix() + self._sql(sql), params)
                    rows = [{k: _plain(v) for k, v in dict(r).items()} for r in cur.fetchall()]
            except Exception:
                if self._depth == 0 and self.kind == "pg":
                    self._rollback()
                raise
            if self.kind == "pg" and self._depth == 0:
                self._commit()                           # end the implicit read transaction: an idle-in-transaction connection holds locks and blocks DDL
            return rows

    def one(self, sql: str, params: Tuple = ()) -> Optional[Dict[str, Any]]:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    @contextmanager
    def transaction(self):
        with self.lock:
            self._depth += 1
            try:
                yield self
            except Exception:
                self._depth -= 1
                self._rollback()
                raise
            else:
                self._depth -= 1
                if self._depth == 0:
                    self._commit()

    def init(self, schema: List[str]) -> None:
        for stmt in schema:
            self.execute(self._ddl(stmt))

    def add_column_if_missing(self, table: str, column: str, ddl: str) -> None:
        if self.kind == "pg":
            self.execute(self._ddl(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {ddl}"))
        elif column not in {r["name"] for r in self.query(f"PRAGMA table_info({table})")}:
            try:
                self.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
            except sqlite3.OperationalError as e:         # another worker added it between our check and our ALTER
                if "duplicate column name" not in str(e):
                    raise

    def close(self) -> None:
        self.conn.close()


def migrate_control(src_sqlite_path: str, dst_url: str) -> Dict[str, int]:
    """Copy a local control.db (tenants, message index, scans, leads) into another control database. Safe to repeat: existing rows are kept."""
    src = Database("sqlite:///" + src_sqlite_path)
    dst = Database(dst_url)
    with dst.schema_lock():
        dst.init(CONTROL_SCHEMA)
        dst.lock_down()
    counts: Dict[str, int] = {}
    have = {r["name"] for r in src.query("SELECT name FROM sqlite_master WHERE type = 'table'")}
    for table in ("tenants", "api_keys", "users", "advisers", "adviser_grants", "message_index", "scans", "scan_leads"):
        if table not in have:
            continue                                          # an older control.db without extra API keys
        rows = src.query(f"SELECT * FROM {table}")
        counts[table] = 0
        for r in rows:
            cols = list(r)
            n = dst.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) ON CONFLICT DO NOTHING", tuple(r[c] for c in cols))
            counts[table] += 1 if n else 0
    return counts


def db_check(url: str, control: bool = False) -> Dict[str, Any]:
    """Open a database URL, set it up, and report what a deployer needs to know. Never prints the URL (it may hold a password)."""
    db = Database(url)
    if control:
        with db.schema_lock():
            db.init(CONTROL_SCHEMA)
            db.lock_down()
    else:
        TenantStore(db, "dbcheck")
    out: Dict[str, Any] = {"kind": db.kind, "ok": True, "tables": sum("CREATE TABLE" in s for s in (CONTROL_SCHEMA if control else TENANT_SCHEMA)), "database": "control" if control else "tenant"}
    if db.kind == "pg":
        out["server"] = db.one("SELECT version() AS v")["v"].split(",")[0]
        out["schema"] = db.one("SELECT current_schema() AS s")["s"]
        tables = db.query("SELECT c.relname AS t, c.relrowsecurity AS rls FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = current_schema() AND c.relkind = 'r'")
        out["tables_found"], out["tables_without_rls"] = len(tables), [t["t"] for t in tables if not t["rls"]]
        exposed = []
        for role in ("anon", "authenticated"):
            if db.one("SELECT 1 AS x FROM pg_roles WHERE rolname = ?", (role,)):
                if db.one("SELECT 1 AS x FROM information_schema.role_table_grants WHERE grantee = ? AND table_schema = current_schema() LIMIT 1", (role,)):
                    exposed.append(role)
        out["roles_with_table_access"] = exposed
        out["ok"] = not out["tables_without_rls"] and not exposed
        if out["schema"] == "public":
            out["warning"] = "tables are in the public schema, which hosted REST layers expose; prefer ?schema=dueclock"
    return out


@dataclass(frozen=True)
class TenantContext:
    tenant_id: str
    name: str
    db_url: str


_AUDIT_LOCK = threading.Lock()


def hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


class ControlPlane:
    """Maps API keys to customers and their databases. Keys are random, shown once, stored hashed."""

    secret: Optional[bytes] = None                           # keys the hashes of stopped numbers; the app sets its own, else the data directory's

    def __init__(self, data_dir: str, control_db_url: Optional[str] = None):
        """The control database holds API-key hashes, the tenant list and the exposure-scan leads (email addresses). By default a SQLite file in
        ``data_dir``; with ``control_db_url`` (or DUECLOCK_CONTROL_DB_URL) it lives in PostgreSQL, in its own non-public schema."""
        self.data_dir = data_dir
        os.makedirs(os.path.join(data_dir, "tenants"), exist_ok=True)
        url = control_db_url or os.environ.get("DUECLOCK_CONTROL_DB_URL") or "sqlite:///" + os.path.join(data_dir, "control.db")
        if url.startswith(("postgres://", "postgresql://")) and not split_schema_param(url)[1]:
            raise ValueError("the control database must use its own schema, e.g. postgresql://...?schema=dueclock_control (never the public schema: hosted REST layers expose it)")
        self.db = Database(url)
        with self.db.schema_lock():
            self.db.init(CONTROL_SCHEMA)
            self.db.lock_down()
        self._stores: Dict[str, "TenantStore"] = {}
        self._dbs: "OrderedDict[Tuple[str, int], Database]" = OrderedDict()
        self._lock = threading.Lock()

    def create_tenant(self, name: str, db_url: Optional[str] = None) -> Tuple[str, str]:
        tenant_id = uuid.uuid4().hex[:16]
        api_key = "dc_" + secrets.token_urlsafe(32)
        db_url = db_url or os.environ.get("DUECLOCK_TENANT_DB_URL")
        if not db_url:
            if self.db.kind == "pg":
                # A hosted control database with customer data on one server's local disk is almost always a mistake (data lost with the disk, invisible to other servers).
                raise ValueError("no customer database given: set DUECLOCK_TENANT_DB_URL (or pass --db-url postgresql://...?schema=...). To really use a local file, pass --db-url sqlite:///path explicitly.")
            db_url = "sqlite:///" + os.path.join(self.data_dir, "tenants", f"{tenant_id}.db")
        tdb = Database(db_url)
        with tdb.schema_lock():
            tdb.init(TENANT_SCHEMA)
            tdb.lock_down()
        tdb.close()
        self.db.execute(
            "INSERT INTO tenants (id, name, key_hash, db_url, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            (tenant_id, name, hash_key(api_key), db_url, now_iso()),
        )
        return tenant_id, api_key

    def authenticate(self, api_key: Optional[str]) -> Optional[TenantContext]:
        if not api_key:
            return None
        h = hash_key(api_key)
        row = self.db.one("SELECT id, name, key_hash, db_url FROM tenants WHERE key_hash = ? AND active = 1", (h,))
        if not row or not hmac.compare_digest(row["key_hash"], h):
            return None
        return TenantContext(row["id"], row["name"], row["db_url"])

    def authenticate_scoped(self, api_key: Optional[str], now_iso_: Optional[str] = None) -> Optional[Tuple[TenantContext, str]]:
        """(tenant, scope) for the tenant's original key (scope 'full') or an extra key that is neither revoked nor expired."""
        if not api_key:
            return None
        ctx = self.authenticate(api_key)
        if ctx:
            return ctx, "full"
        h, now_iso_ = hash_key(api_key), now_iso_ or now_iso()
        row = self.db.one("SELECT k.key_hash, k.scope, k.expires_at, t.id, t.name, t.db_url FROM api_keys k JOIN tenants t ON t.id = k.tenant_id "
                          "WHERE k.key_hash = ? AND k.revoked_at IS NULL AND t.active = 1", (h,))
        if not row or not hmac.compare_digest(row["key_hash"], h) or (row["expires_at"] and row["expires_at"] <= now_iso_):
            return None
        return TenantContext(row["id"], row["name"], row["db_url"]), row["scope"]

    def create_key(self, tenant_id: str, label: str, scope: str, ttl_days: Optional[int] = None, now_iso_: Optional[str] = None) -> Tuple[str, str]:
        """An extra, narrower key (e.g. one per connector PC). Returns (key id, plaintext key shown once)."""
        if scope not in KEY_SCOPES:
            raise ValueError(f"scope must be one of {', '.join(KEY_SCOPES)}")
        if not label.strip():
            raise ValueError("label is required (say what the key is for)")
        if not self.db.one("SELECT 1 AS x FROM tenants WHERE id = ? AND active = 1", (tenant_id,)):
            raise ValueError("unknown or inactive tenant")
        now = now_iso_ or now_iso()
        exp = (datetime.fromisoformat(now) + timedelta(days=ttl_days)).isoformat(timespec="seconds") if ttl_days else None
        key, kid = "dc_" + secrets.token_urlsafe(32), uuid.uuid4().hex[:12]
        self.db.execute("INSERT INTO api_keys (id, tenant_id, key_hash, label, scope, created_at, expires_at) VALUES (?,?,?,?,?,?,?)", (kid, tenant_id, hash_key(key), label.strip(), scope, now, exp))
        return kid, key

    def list_keys(self, tenant_id: str) -> List[Dict[str, Any]]:
        return self.db.query("SELECT id, label, scope, created_at, expires_at, revoked_at FROM api_keys WHERE tenant_id = ? ORDER BY created_at", (tenant_id,))

    def revoke_key(self, key_id: str, now_iso_: Optional[str] = None) -> bool:
        return bool(self.db.execute("UPDATE api_keys SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL", (now_iso_ or now_iso(), key_id)))

    # ---- users (owner-screen sign-in with roles; see rbac.py)
    def create_user(self, tenant_id: str, email: str, name: str, role: str, password: str) -> str:
        from .channels import valid_email
        from .passwords import hash_password, policy_error
        from .rbac import ROLES
        email = (email or "").strip().lower()
        if self.db.one("SELECT 1 AS x FROM advisers WHERE email = ?", (email,)):
            raise ValueError("that email belongs to an adviser account; give the adviser access from the Advisers page instead")
        if role not in ROLES or not valid_email(email) or not name.strip():
            raise ValueError("a valid email, a name and a role (owner, manager, accountant, viewer) are required")
        bad = policy_error(password)
        if bad:
            raise ValueError(bad)
        if not self.db.one("SELECT 1 AS x FROM tenants WHERE id = ? AND active = 1", (tenant_id,)):
            raise ValueError("unknown or inactive tenant")
        uid = uuid.uuid4().hex[:16]
        if not self.db.insert_unique("INSERT INTO users (id, tenant_id, email, name, role, pw_hash, active, created_at) VALUES (?,?,?,?,?,?,1,?)",
                                     (uid, tenant_id, email, name.strip()[:80], role, hash_password(password), now_iso())):
            raise ValueError("that email is already registered")
        return uid

    def authenticate_user(self, email: str, password: str) -> Optional[Tuple[TenantContext, Dict[str, Any]]]:
        from .passwords import DUMMY, verify_password
        row = self.db.one("SELECT * FROM users WHERE email = ?", ((email or "").strip().lower(),))
        ok = verify_password(password or "", row["pw_hash"] if row else DUMMY)
        if not row or not ok or not row["active"]:
            return None
        ctx = self.context_by_id(row["tenant_id"])
        if ctx is None:
            return None
        self.db.execute("UPDATE users SET last_login = ? WHERE id = ?", (now_iso(), row["id"]))
        return ctx, {k: row[k] for k in ("id", "email", "name", "role")}

    def sso_user(self, email: str) -> Optional[Tuple[TenantContext, Dict[str, Any]]]:
        """Sign-in by a provider-verified email (no password): an existing, active user only."""
        row = self.db.one("SELECT * FROM users WHERE email = ?", ((email or "").strip().lower(),))
        ctx = self.context_by_id(row["tenant_id"]) if row and row["active"] else None
        if ctx is None:
            return None
        self.db.execute("UPDATE users SET last_login = ? WHERE id = ?", (now_iso(), row["id"]))
        return ctx, {k: row[k] for k in ("id", "email", "name", "role")}

    def sso_adviser(self, email: str) -> Optional[Dict[str, Any]]:
        row = self.db.one("SELECT * FROM advisers WHERE email = ?", ((email or "").strip().lower(),))
        if not row or not row["active"]:
            return None
        self.db.execute("UPDATE advisers SET last_login = ? WHERE id = ?", (now_iso(), row["id"]))
        return {"id": row["id"], "email": row["email"], "name": row["name"]}

    def get_user(self, tenant_id: str, user_id: str) -> Optional[Dict[str, Any]]:
        return self.db.one("SELECT id, email, name, role, active FROM users WHERE tenant_id = ? AND id = ?", (tenant_id, user_id))

    def list_users(self, tenant_id: str) -> List[Dict[str, Any]]:
        return self.db.query("SELECT id, email, name, role, active, created_at, last_login FROM users WHERE tenant_id = ? ORDER BY created_at", (tenant_id,))

    def _active_owners(self, tenant_id: str) -> int:
        return int(self.db.one("SELECT COUNT(*) AS n FROM users WHERE tenant_id = ? AND role = 'owner' AND active = 1", (tenant_id,))["n"])

    def update_user(self, tenant_id: str, user_id: str, *, role: Optional[str] = None, active: Optional[bool] = None, password: Optional[str] = None) -> None:
        from .passwords import hash_password, policy_error
        from .rbac import ROLES
        u = self.get_user(tenant_id, user_id)
        if u is None:
            raise LookupError("no such user")
        if role is not None and role not in ROLES:
            raise ValueError("unknown role")
        leaving_owner = u["role"] == "owner" and u["active"] and ((role is not None and role != "owner") or active is False)
        if leaving_owner and self._active_owners(tenant_id) <= 1:
            raise ValueError("there must always be one active owner")
        if password is not None:
            bad = policy_error(password)
            if bad:
                raise ValueError(bad)
            self.db.execute("UPDATE users SET pw_hash = ? WHERE tenant_id = ? AND id = ?", (hash_password(password), tenant_id, user_id))
        if role is not None:
            self.db.execute("UPDATE users SET role = ? WHERE tenant_id = ? AND id = ?", (role, tenant_id, user_id))
        if active is not None:
            self.db.execute("UPDATE users SET active = ? WHERE tenant_id = ? AND id = ?", (1 if active else 0, tenant_id, user_id))

    # ---- advisers: one sign-in, many client businesses (see the owner screen's client console)
    GRANT_ROLES = ("manager", "accountant", "viewer")

    def create_adviser(self, email: str, name: str, password: str) -> str:
        from .channels import valid_email
        from .passwords import hash_password, policy_error
        email = (email or "").strip().lower()
        if not valid_email(email) or not name.strip():
            raise ValueError("a valid email and a name are required")
        bad = policy_error(password)
        if bad:
            raise ValueError(bad)
        aid = uuid.uuid4().hex[:16]
        if not self.db.insert_unique("INSERT INTO advisers (id, email, name, pw_hash, active, created_at) VALUES (?,?,?,?,1,?)", (aid, email, name.strip()[:80], hash_password(password), now_iso())):
            raise ValueError("that email is already an adviser")
        return aid

    def authenticate_adviser(self, email: str, password: str) -> Optional[Dict[str, Any]]:
        from .passwords import DUMMY, verify_password
        row = self.db.one("SELECT * FROM advisers WHERE email = ?", ((email or "").strip().lower(),))
        ok = verify_password(password or "", row["pw_hash"] if row else DUMMY)
        if not row or not ok or not row["active"]:
            return None
        self.db.execute("UPDATE advisers SET last_login = ? WHERE id = ?", (now_iso(), row["id"]))
        return {"id": row["id"], "email": row["email"], "name": row["name"]}

    def credential_stamp(self, tenant_id: str, user_id: str = "") -> str:
        """A short fingerprint of what a browser session was signed in with: the company key, a user's password or an adviser's password.
        It changes when that credential does, which ends every session made with the old one."""
        if user_id.startswith("adv_"):
            row = self.db.one("SELECT pw_hash AS h FROM advisers WHERE id = ?", (user_id[4:],))
        elif user_id:
            row = self.db.one("SELECT pw_hash AS h FROM users WHERE tenant_id = ? AND id = ?", (tenant_id, user_id))
        else:
            row = self.db.one("SELECT key_hash AS h FROM tenants WHERE id = ?", (tenant_id,))
        return hashlib.sha256(("session-stamp|" + (row["h"] if row else "")).encode()).hexdigest()[:16]

    def get_adviser(self, adviser_id: str) -> Optional[Dict[str, Any]]:
        return self.db.one("SELECT id, email, name, active FROM advisers WHERE id = ?", (adviser_id,))

    def grant_adviser(self, tenant_id: str, adviser_email: str, role: str, granted_by: str) -> None:
        if role not in self.GRANT_ROLES:
            raise ValueError("an adviser can be a manager, accountant or viewer, never an owner")
        a = self.db.one("SELECT id FROM advisers WHERE email = ? AND active = 1", ((adviser_email or "").strip().lower(),))
        if a is None:
            raise LookupError("no adviser with that email; they need an adviser account from the DueClock operator first")
        if self.db.one("SELECT 1 AS x FROM adviser_grants WHERE adviser_id = ? AND tenant_id = ?", (a["id"], tenant_id)):
            self.db.execute("UPDATE adviser_grants SET role = ?, granted_by = ?, granted_at = ?, revoked_at = NULL WHERE adviser_id = ? AND tenant_id = ?", (role, granted_by, now_iso(), a["id"], tenant_id))
        else:
            self.db.execute("INSERT INTO adviser_grants (adviser_id, tenant_id, role, granted_by, granted_at) VALUES (?,?,?,?,?)", (a["id"], tenant_id, role, granted_by, now_iso()))

    def revoke_adviser(self, tenant_id: str, adviser_id: str) -> bool:
        return bool(self.db.execute("UPDATE adviser_grants SET revoked_at = ? WHERE tenant_id = ? AND adviser_id = ? AND revoked_at IS NULL", (now_iso(), tenant_id, adviser_id)))

    def list_grants(self, tenant_id: str) -> List[Dict[str, Any]]:
        return self.db.query("SELECT g.adviser_id, a.email, a.name, g.role, g.granted_by, g.granted_at FROM adviser_grants g JOIN advisers a ON a.id = g.adviser_id WHERE g.tenant_id = ? AND g.revoked_at IS NULL AND a.active = 1 ORDER BY g.granted_at", (tenant_id,))

    def get_grant(self, adviser_id: str, tenant_id: str) -> Optional[str]:
        r = self.db.one("SELECT g.role AS role FROM adviser_grants g JOIN advisers a ON a.id = g.adviser_id JOIN tenants t ON t.id = g.tenant_id "
                        "WHERE g.adviser_id = ? AND g.tenant_id = ? AND g.revoked_at IS NULL AND a.active = 1 AND t.active = 1", (adviser_id, tenant_id))
        return r["role"] if r else None

    def clients_of(self, adviser_id: str) -> List[Dict[str, Any]]:
        return self.db.query("SELECT t.id AS tenant_id, t.name, g.role FROM adviser_grants g JOIN advisers a ON a.id = g.adviser_id JOIN tenants t ON t.id = g.tenant_id "
                             "WHERE g.adviser_id = ? AND g.revoked_at IS NULL AND a.active = 1 AND t.active = 1 ORDER BY t.name", (adviser_id,))

    # ---- owner bot: phone binding and one-time pairing codes (F-054)
    def bot_new_pair(self, tenant_id: str, code_hash: str, ttl_s: int, now: Optional[float] = None) -> None:
        t = int(now if now is not None else time.time())
        self.db.execute("DELETE FROM owner_bot WHERE key LIKE 'pair:%' AND (tenant_id = ? OR expires_at < ?)", (tenant_id, t))
        self.db.execute("INSERT INTO owner_bot (key, tenant_id, expires_at) VALUES (?,?,?)", ("pair:" + code_hash, tenant_id, t + ttl_s))

    def bot_take_pair(self, code_hash: str, phone: str, now: Optional[float] = None) -> Optional[str]:
        """Use a pairing code once: bind ``phone`` to its business. None when the code is unknown or expired, or the phone belongs to another business."""
        t = int(now if now is not None else time.time())
        row = self.db.one("SELECT tenant_id FROM owner_bot WHERE key = ? AND expires_at >= ?", ("pair:" + code_hash, t))
        if row is None or not self.db.execute("DELETE FROM owner_bot WHERE key = ?", ("pair:" + code_hash,)):
            return None
        held = self.db.one("SELECT tenant_id FROM owner_bot WHERE key = ?", ("phone:" + phone,))
        if held and held["tenant_id"] != row["tenant_id"]:
            return None
        self.db.execute("DELETE FROM owner_bot WHERE key LIKE 'phone:%' AND tenant_id = ?", (row["tenant_id"],))          # one phone per business
        self.db.execute("INSERT INTO owner_bot (key, tenant_id, expires_at) VALUES (?,?,0)", ("phone:" + phone, row["tenant_id"]))
        return row["tenant_id"]

    def bot_tenant(self, phone: str) -> Optional[str]:
        r = self.db.one("SELECT tenant_id FROM owner_bot WHERE key = ?", ("phone:" + phone,))
        return r["tenant_id"] if r else None

    def bot_phone(self, tenant_id: str) -> Optional[str]:
        r = self.db.one("SELECT key FROM owner_bot WHERE key LIKE 'phone:%' AND tenant_id = ?", (tenant_id,))
        return r["key"][6:] if r else None

    def bot_unbind(self, tenant_id: str) -> None:
        self.db.execute("DELETE FROM owner_bot WHERE tenant_id = ?", (tenant_id,))

    # ---- leases (leader election) and idempotency keys (F-051)
    def acquire_lease(self, name: str, holder: str, ttl_s: int, now: Optional[float] = None) -> bool:
        """Take (or renew) a named lease. Exactly one holder at a time across every server sharing this control database; a crashed holder's lease lapses after ttl_s."""
        t = int(now if now is not None else time.time())
        if self.db.insert_unique("INSERT INTO leases (name, holder, expires_at) VALUES (?,?,?)", (name, holder, t + ttl_s)):
            return True
        return bool(self.db.execute("UPDATE leases SET holder = ?, expires_at = ? WHERE name = ? AND (holder = ? OR expires_at < ?)", (holder, t + ttl_s, name, holder, t)))

    def clear_lease(self, name: str) -> None:
        self.db.execute("DELETE FROM leases WHERE name = ?", (name,))

    def release_lease(self, name: str, holder: str) -> None:
        self.db.execute("DELETE FROM leases WHERE name = ? AND holder = ?", (name, holder))

    def idem_begin(self, scope: str, ikey: str, req_hash: str, now: Optional[float] = None) -> Tuple[str, Optional[Dict[str, Any]]]:
        """('new', None) when this call owns the key; ('replay', stored) when it finished before; ('busy', None) while another call is running it; ('mismatch', None) when the key was used for a different request."""
        t = int(now if now is not None else time.time())
        self.db.execute("DELETE FROM idempotency WHERE created_at < ? AND scope NOT IN ('inbound', 'signed-out')", (t - 86400,))
        self.db.execute("DELETE FROM idempotency WHERE created_at < ?", (t - 7 * 86400,))
        if self.db.insert_unique("INSERT INTO idempotency (scope, ikey, req_hash, status, created_at) VALUES (?,?,?,0,?)", (scope, ikey, req_hash, t)):
            return "new", None
        row = self.db.one("SELECT * FROM idempotency WHERE scope = ? AND ikey = ?", (scope, ikey))
        if row is None:
            return "busy", None
        if row["req_hash"] != req_hash:
            return "mismatch", None
        return ("replay", row) if row["status"] else ("busy", None)

    def claim_inbound(self, message_id: str) -> bool:
        """True the first time a provider message is seen: providers deliver again when they miss our answer, and a second copy must change nothing."""
        return self.idem_begin("inbound", message_id, "-")[0] == "new"

    def release_inbound(self, message_id: str) -> None:
        self.idem_forget("inbound", message_id)

    def end_session(self, nonce: str) -> None:
        self.idem_begin("signed-out", nonce, "-")

    def session_ended(self, nonce: str) -> bool:
        return self.db.one("SELECT 1 AS x FROM idempotency WHERE scope = 'signed-out' AND ikey = ?", (nonce,)) is not None

    def idem_finish(self, scope: str, ikey: str, status: int, body: str, content_type: str) -> None:
        self.db.execute("UPDATE idempotency SET status = ?, body = ?, content_type = ? WHERE scope = ? AND ikey = ?", (status, body, content_type, scope, ikey))

    def idem_forget(self, scope: str, ikey: str) -> None:
        self.db.execute("DELETE FROM idempotency WHERE scope = ? AND ikey = ?", (scope, ikey))

    def contain_tenant(self, tenant_id: str) -> Dict[str, Any]:
        """Incident containment: new company key, every extra key revoked, every user disabled. Returns the new key (shown once) and counts."""
        if not self.db.one("SELECT 1 AS x FROM tenants WHERE id = ?", (tenant_id,)):
            raise ValueError("unknown tenant id")
        self.db.execute("UPDATE api_keys SET revoked_at = ? WHERE tenant_id = ? AND revoked_at IS NULL", (now_iso(), tenant_id))
        users = self.db.execute("UPDATE users SET active = 0 WHERE tenant_id = ? AND active = 1", (tenant_id,))
        self.db.execute("UPDATE adviser_grants SET revoked_at = ? WHERE tenant_id = ? AND revoked_at IS NULL", (now_iso(), tenant_id))
        self.bot_unbind(tenant_id)
        return {"new_key": self.rotate_key(tenant_id), "users_disabled": users}

    def rotate_key(self, tenant_id: str) -> str:
        api_key = "dc_" + secrets.token_urlsafe(32)
        if not self.db.execute("UPDATE tenants SET key_hash = ? WHERE id = ?", (hash_key(api_key), tenant_id)):
            raise ValueError("unknown tenant id")       # handing out a key here would leave the old one, possibly leaked, still working
        return api_key

    def deactivate(self, tenant_id: str) -> None:
        self.db.execute("UPDATE tenants SET active = 0 WHERE id = ?", (tenant_id,))

    def context_by_id(self, tenant_id: str) -> Optional[TenantContext]:
        row = self.db.one("SELECT id, name, db_url FROM tenants WHERE id = ? AND active = 1", (tenant_id,))
        return TenantContext(row["id"], row["name"], row["db_url"]) if row else None

    # ---- exposure scans (public, short-lived) and leads
    def save_scan(self, result_json: str, ip_hash: str, created_iso: str, expires_iso: str) -> str:
        sid = secrets.token_urlsafe(24)
        self.db.execute("INSERT INTO scans (id, created_at, expires_at, unlocked, ip_hash, result) VALUES (?,?,?,0,?,?)", (sid, created_iso, expires_iso, ip_hash, result_json))
        return sid

    def get_scan(self, scan_id: str, now_iso_: str) -> Optional[Dict[str, Any]]:
        return self.db.one("SELECT * FROM scans WHERE id = ? AND expires_at > ?", (scan_id, now_iso_))

    def unlock_scan(self, scan_id: str) -> None:
        self.db.execute("UPDATE scans SET unlocked = 1 WHERE id = ?", (scan_id,))

    def delete_scan(self, scan_id: str) -> bool:
        return bool(self.db.execute("DELETE FROM scans WHERE id = ?", (scan_id,)))

    def purge_scans(self, now_iso_: str) -> int:
        return self.db.execute("DELETE FROM scans WHERE expires_at <= ?", (now_iso_,))

    def count_scans_since(self, ip_hash: str, since_iso: str) -> int:
        return int(self.db.one("SELECT COUNT(*) AS n FROM scans WHERE ip_hash = ? AND created_at >= ?", (ip_hash, since_iso))["n"])

    def add_lead(self, email: str, scan_id: str, ip_hash: str, at_iso: str) -> None:
        self.db.execute("INSERT INTO scan_leads (id, email, consent_at, scan_id, ip_hash) VALUES (?,?,?,?,?)", (uuid.uuid4().hex, email, at_iso, scan_id, ip_hash))

    def index_message(self, message_id: str, tenant_id: str) -> None:
        self.db.execute("INSERT INTO message_index (message_id, tenant_id) VALUES (?, ?) ON CONFLICT (message_id) DO UPDATE SET tenant_id = excluded.tenant_id", (message_id, tenant_id))

    def tenant_for_message(self, message_id: str) -> Optional[str]:
        row = self.db.one("SELECT tenant_id FROM message_index WHERE message_id = ?", (message_id,))
        return row["tenant_id"] if row else None

    def list_tenants(self) -> List[Dict[str, Any]]:
        return self.db.query("SELECT id, name, active, created_at FROM tenants ORDER BY created_at")

    def _database_for(self, url: str, tenant_id: str) -> "Database":
        """One connection per customer does not scale (1,000 customers would open 1,000 PostgreSQL connections, far above a typical limit of 100). Customers that live in the same
        PostgreSQL database share a small fixed set of connections (DUECLOCK_DB_CONNECTIONS_PER_URL, default 4, chosen by customer); SQLite files each keep their own. When customers
        have separate PostgreSQL databases or SQLite files, idle connections beyond DUECLOCK_MAX_OPEN_DBS (default 50) are closed, least recently used first (a SQLite process otherwise runs out of file handles near 1,000 customers); a closed connection reopens on next use."""
        if url.startswith(("postgres://", "postgresql://")):
            import zlib
            per = number("DUECLOCK_DB_CONNECTIONS_PER_URL")
            key = (url, zlib.crc32(tenant_id.encode()) % per)
        else:
            key = (url, -1)                                            # a SQLite file belongs to one customer: tracked for eviction, never shared
        db = self._dbs.get(key)
        if db is None:
            db = self._dbs[key] = Database(url)
        self._dbs.move_to_end(key)
        limit = number("DUECLOCK_MAX_OPEN_DBS")
        if len(self._dbs) > limit:
            for k in list(self._dbs)[:len(self._dbs) - limit]:
                self._dbs[k].close_idle()
        return db

    def store_for(self, ctx: TenantContext) -> "TenantStore":
        with self._lock:
            st = self._stores.get(ctx.tenant_id)
            if st is None:
                self.secret = self.secret or load_secret(self.data_dir)
                st = TenantStore(self._database_for(ctx.db_url, ctx.tenant_id), ctx.tenant_id, number_key=hashlib.sha256(b"stopped-number" + self.secret).digest())
                self._stores[ctx.tenant_id] = st
            return st


import contextvars as _cv
import threading as _th
_SCHEMA_THREADS = _th.RLock()
SIGNED_IN_ACTOR: "_cv.ContextVar" = _cv.ContextVar("signed_in_actor", default=None)     # set per owner-screen request by the role gate


def who(actor: str) -> str:
    """Generic actors ('seller', 'owner screen') become the named person signed in to the owner screen, wherever a name is recorded (audit log, consent ledger, decisions)."""
    return (SIGNED_IN_ACTOR.get() or actor) if actor in ("seller", "owner screen") else actor



def _ist(iso: str):
    """A stored (UTC) timestamp as a moment in India."""
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz
    t = _dt.fromisoformat(iso)
    if t.tzinfo is None:
        t = t.replace(tzinfo=_tz.utc)
    return t.astimezone(_tz(_td(hours=5, minutes=30)))


def ist_date(iso: str) -> str:
    """The Indian calendar date (YYYY-MM-DD) of a stored timestamp. Timestamps are kept in UTC, whose date is a day behind India from 18:30 to midnight UTC, and a written agreement
    counts from the day it was accepted in India. Empty stays empty."""
    return _ist(iso).date().isoformat() if iso else ""


def ist_stamp(iso: str) -> str:
    """"YYYY-MM-DD HH:MM" in India, for showing to people. A plain date has no time to move and is returned as it is."""
    if not iso or len(iso) == 10:
        return iso or ""
    return _ist(iso).strftime("%Y-%m-%d %H:%M")


class _Undo(Exception):
    pass


class TenantStore:
    """Every method filters on ``tenant_id``; there is no unscoped query."""

    def __init__(self, db: Database, tenant_id: str, vault: Optional["Vault"] = None, number_key: Optional[bytes] = None):
        self.number_key = number_key
        self.db = db
        self.tid = tenant_id
        self.vault = vault or Vault.from_env()                       # personal data and secrets are encrypted per field when a master key is configured
        with self.db.schema_lock():
            self.db.init(TENANT_SCHEMA)
            from . import migrations
            migrations.apply(self.db)
            self.db.lock_down()

    # ---- supplier
    def set_supplier(self, p: Dict[str, Any], actor: str = "system") -> None:
        with self.db.transaction():                                  # replace atomically: never leave a customer without a profile
            self.db.execute("DELETE FROM suppliers WHERE tenant_id = ?", (self.tid,))
            self.db.execute(
                "INSERT INTO suppliers (tenant_id, business_name, gstin, udyam_number, category, activity, "
                "udyam_registration_date, upi_vpa, phone, email, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (self.tid, p.get("business_name"), p.get("gstin"), p.get("udyam_number"), (p.get("category") or "UNKNOWN").upper(),
                 (p.get("activity") or "UNKNOWN").upper(), p.get("udyam_registration_date"), p.get("upi_vpa"), self._enc("suppliers.phone", p.get("phone")),
                 self._enc("suppliers.email", p.get("email")), now_iso()),
            )
            self.audit(actor, "supplier.set", p.get("business_name") or "")

    def _enc(self, field: str, value):
        return self.vault.encrypt(self.tid, field, value)

    def _dec(self, field: str, value):
        return self.vault.decrypt(self.tid, field, value)

    def _dec_buyer_contact(self, row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if row is not None:
            for k, f in (("buyer_mobile", "buyers.mobile"), ("buyer_email", "buyers.email")):
                if k in row:
                    row[k] = self._dec(f, row[k])
        return row

    def get_supplier(self) -> Optional[Dict[str, Any]]:
        row = self.db.one("SELECT * FROM suppliers WHERE tenant_id = ?", (self.tid,))
        if row:
            row["phone"], row["email"] = self._dec("suppliers.phone", row.get("phone")), self._dec("suppliers.email", row.get("email"))
        return row

    # ---- buyers
    def upsert_buyer(self, name: str, gstin: Optional[str] = None, mobile: Optional[str] = None, email: Optional[str] = None) -> str:
        key = buyer_key(name)
        for candidate in dict.fromkeys((key, legacy_key(name))):
            row = self.db.one("SELECT id, mobile, email FROM buyers WHERE tenant_id = ? AND name_key = ? AND COALESCE(gstin,'') = ?",
                              (self.tid, candidate, gstin or ""))
            if row:
                break
        if row is None:
            erased = self.get_setting(self._erasure_marker(key, gstin))
            if erased and self.get_buyer(erased):
                return erased                      # the source system still holds the person's details; they do not come back
        if row:
            if mobile and not row["mobile"]:
                self.db.execute("UPDATE buyers SET mobile = ? WHERE id = ? AND tenant_id = ?", (self._enc("buyers.mobile", mobile), row["id"], self.tid))
                self._carry_stop(row["id"], mobile)
            if email and not row["email"]:
                self.db.execute("UPDATE buyers SET email = ? WHERE id = ? AND tenant_id = ?", (self._enc("buyers.email", email), row["id"], self.tid))
            return row["id"]
        bid = uuid.uuid4().hex
        self.db.execute(
            "INSERT INTO buyers (id, tenant_id, name, name_key, gstin, mobile, email, has_written_agreement, created_at) VALUES (?,?,?,?,?,?,?,0,?)",
            (bid, self.tid, name.strip(), key, gstin, self._enc("buyers.mobile", mobile), self._enc("buyers.email", email), now_iso()),
        )
        self._carry_stop(bid, mobile)
        return bid

    def list_buyer_contacts(self) -> List[Dict[str, Any]]:
        """Every buyer with decrypted mobile and email, for matching an import."""
        rows = self.db.query("SELECT id, name, name_key, gstin, mobile, email FROM buyers WHERE tenant_id = ?", (self.tid,))
        for r in rows:
            r["mobile"], r["email"] = self._dec("buyers.mobile", r.get("mobile")), self._dec("buyers.email", r.get("email"))
        return rows

    def set_buyer_contact_fields(self, buyer_id: str, mobile: Optional[str], email: Optional[str]) -> bool:
        """Replace a buyer's mobile and/or email (only the fields given). Does not touch consent."""
        sets, args = [], []
        for col, val in (("mobile", mobile), ("email", email)):
            if val:
                sets.append(f"{col} = ?")
                args.append(self._enc(f"buyers.{col}", val))
        if not sets:
            return False
        before = self.get_buyer(buyer_id)
        n = self.db.execute(f"UPDATE buyers SET {', '.join(sets)} WHERE id = ? AND tenant_id = ?", (*args, buyer_id, self.tid))
        if n and email and before and (before.get("email") or "").strip().lower() != email.strip().lower():
            self._consent_was_for_the_old_address(buyer_id, before)
        if n and mobile and before and self._digits(before.get("mobile")) != self._digits(mobile):
            self._consent_was_for_the_old_number(buyer_id)
            self._carry_stop(buyer_id, mobile)
        return bool(n)

    def _consent_was_for_the_old_address(self, buyer_id: str, before: Dict[str, Any]) -> None:
        """A yes to email was given by whoever reads the old address. A "stop" already recorded stays."""
        channels = [c for c in (before.get("consent_channels") or "").split(",") if c]
        if "email" in channels:
            self.db.execute("UPDATE buyers SET consent_channels = ? WHERE id = ? AND tenant_id = ?", (",".join(c for c in channels if c != "email") or None, buyer_id, self.tid))
            self.audit("system", "buyer.consent_reset", f"{buyer_id}: email address changed")
            self.consent_record(buyer_id, "payment_reminders", "email", "withdrawn", "email address changed", "system")

    @staticmethod
    def _digits(number: Optional[str]) -> str:
        return re.sub(r"\D", "", number or "")[-10:]

    def _consent_was_for_the_old_number(self, buyer_id: str) -> None:
        """A yes to messages was given by whoever holds the old number. A new number starts without it. A "stop" already recorded stays."""
        if self.db.execute("UPDATE buyers SET opt_in_at = NULL WHERE id = ? AND tenant_id = ? AND opt_in_at IS NOT NULL", (buyer_id, self.tid)):
            self.audit("system", "buyer.consent_reset", f"{buyer_id}: mobile number changed")
            self.consent_record(buyer_id, "payment_reminders", "whatsapp", "withdrawn", "mobile number changed", "system")

    def replace_mobile(self, buyer_id: str, mobile: Optional[str], actor: str) -> bool:
        """Set or remove one buyer's number from the owner's own screen."""
        before = self.get_buyer(buyer_id)
        if before is None or self._digits(before.get("mobile")) == self._digits(mobile):
            return False
        self.db.execute("UPDATE buyers SET mobile = ? WHERE id = ? AND tenant_id = ?", (self._enc("buyers.mobile", mobile) if mobile else None, buyer_id, self.tid))
        self.audit(actor, "buyer.mobile", buyer_id)
        self._consent_was_for_the_old_number(buyer_id)
        self._carry_stop(buyer_id, mobile)
        return True

    # ---- what the owner did about a buyer: calls, visits, messages (F04)
    def add_followup(self, buyer_id: str, kind: str, outcome: str, note: str, promised: Optional[str], next_date: Optional[str],
                     invoice_numbers: str, actor: str, at: str) -> str:
        fid = f"{time.time_ns():016x}{uuid.uuid4().hex[:16]}"          # sorts by when it was written, so two notes in one second keep their order
        self.db.execute("INSERT INTO followups (id, tenant_id, buyer_id, kind, outcome, note, promised_date, next_date, invoice_numbers, actor, at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (fid, self.tid, buyer_id, kind, outcome, note, promised, next_date, invoice_numbers, actor, at))
        self.audit(actor, "followup.add", f"{buyer_id} {kind} {outcome}")            # the note itself stays out of the audit log
        return fid

    def followups(self, buyer_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Newest first; all buyers when none is named."""
        sql, args = "SELECT * FROM followups WHERE tenant_id = ?", [self.tid]
        if buyer_id:
            sql, args = sql + " AND buyer_id = ?", args + [buyer_id]
        return self.db.query(sql + " ORDER BY at DESC, id DESC", tuple(args))

    def delete_followup(self, followup_id: str, buyer_id: str, actor: str) -> bool:
        """Removes a note written by mistake, together with the promised date it put on bills: reminders must not stay held for a promise nobody made."""
        with self.db.transaction():
            f = self.db.one("SELECT promised_date, at FROM followups WHERE id = ? AND buyer_id = ? AND tenant_id = ?", (followup_id, buyer_id, self.tid))
            if f is None:
                return False
            self.db.execute("DELETE FROM followups WHERE id = ? AND buyer_id = ? AND tenant_id = ?", (followup_id, buyer_id, self.tid))
            if f["promised_date"]:
                self._withdraw_noted_promise(buyer_id, f["promised_date"], f["at"])
            self.audit(actor, "followup.delete", buyer_id)
        return True

    def _withdraw_noted_promise(self, buyer_id: str, promised: str, at: str) -> None:
        rows = self.db.query("SELECT e.id, e.invoice_id, e.payload, e.at, i.promised_date FROM buyer_events e JOIN invoices i ON i.id = e.invoice_id AND i.tenant_id = e.tenant_id "
                             "WHERE e.tenant_id = ? AND i.buyer_id = ? AND e.kind = 'promise' ORDER BY e.at, e.id", (self.tid, buyer_id))
        mine = [r for r in rows if r["at"] == at and json.loads(r["payload"] or "{}").get("by_owner")]
        for m in mine:
            self.db.execute("DELETE FROM buyer_events WHERE id = ? AND tenant_id = ?", (m["id"], self.tid))
            if m["promised_date"] == promised:                                   # still the date in force: go back to the one before it, if any
                earlier = [json.loads(r["payload"] or "{}").get("date") for r in rows if r["invoice_id"] == m["invoice_id"] and r["id"] != m["id"]]
                self.set_promise(m["invoice_id"], earlier[-1] if earlier else None)

    def export_rows(self, include_contacts: bool) -> Dict[str, List[Dict[str, Any]]]:
        """Every record the business owns, for the full export (export_all.py). Contacts are decrypted only when asked for; vault blobs and secrets are never selected."""
        t = (self.tid,)
        invoices = self.db.query("SELECT i.*, b.name AS buyer_name, b.gstin AS buyer_gstin FROM invoices i JOIN buyers b ON b.id = i.buyer_id WHERE i.tenant_id = ? ORDER BY i.invoice_date, i.invoice_number", t)
        buyers = self.db.query("SELECT id, name, gstin, pan, has_written_agreement, agreed_days, agreement_from, opt_in_at, opted_out_at, language, created_at, mobile, email FROM buyers WHERE tenant_id = ? ORDER BY name", t)
        for r in buyers:
            if include_contacts:
                r["mobile"], r["email"] = self._dec("buyers.mobile", r.get("mobile")), self._dec("buyers.email", r.get("email"))
            else:
                r["mobile"] = r["email"] = None
        reminders = self.db.query("SELECT invoice_id, step, channel, status, language, attempts, created_at, sent_at, delivered_at, read_at, error, recipient FROM reminder_events WHERE tenant_id = ? ORDER BY created_at, id", t)
        for r in reminders:
            r["recipient"] = self._dec("reminder_events.recipient", r.get("recipient")) if include_contacts else None
        return {"invoices": invoices, "buyers": buyers,
                "adjustments": self.db.query("SELECT id, invoice_id, kind, event_date, paise, source, source_ref, approximate, note, created_at FROM adjustments WHERE tenant_id = ? ORDER BY event_date, id", t),
                "bank_credits": self.db.query("SELECT id, txn_date, amount_paise, utr, narration, payer_name, payer_vpa, source, status, matched_paise, imported_at FROM bank_credits WHERE tenant_id = ? ORDER BY txn_date, id", t),
                "buyer_events": self.db.query("SELECT invoice_id, kind, payload, at FROM buyer_events WHERE tenant_id = ? ORDER BY at", t),
                "followups": self.db.query("SELECT buyer_id, at, kind, outcome, note, promised_date, next_date, invoice_numbers, actor FROM followups WHERE tenant_id = ? ORDER BY at, id", t),
                "reminders": reminders,
                "matches": self.db.query("SELECT id, credit_id, status, method, allocations, created_at, confirmed_at, confirmed_by FROM matches WHERE tenant_id = ? ORDER BY created_at, id", t),
                "consent": self.db.query("SELECT buyer_id, purpose, channel, action, source, actor, at FROM consent_ledger WHERE tenant_id = ? ORDER BY at, id", t),
                "agreements": self.db.query("SELECT id, buyer_id, days, status, text, text_sha256, offered_by, offered_at, accepted_at, accepted_name FROM terms_offers WHERE tenant_id = ? ORDER BY offered_at, id", t),
                "privacy_requests": self.db.query("SELECT id, buyer_id, kind, note, status, created_at, due_at, handled_by, handled_at, outcome FROM privacy_requests WHERE tenant_id = ? ORDER BY created_at, id", t),
                "evidence": self.db.query(f"SELECT {self._EV_COLS} FROM evidence WHERE tenant_id = ? ORDER BY uploaded_at, id", t),
                "supplier": self.db.query("SELECT business_name, gstin, udyam_number, category, activity, udyam_registration_date, upi_vpa, phone, email, updated_at FROM suppliers WHERE tenant_id = ?", t),
                "audit": self.audit_export()}

    def set_buyer_agreement(self, buyer_id: str, flag: bool, actor: str, days: Optional[int] = None) -> bool:
        n = self.db.execute("UPDATE buyers SET has_written_agreement = ?, agreed_days = ?, agreement_from = NULL WHERE id = ? AND tenant_id = ?",
                            (1 if flag else 0, int(days or 0) if flag else 0, buyer_id, self.tid))
        if n:
            self.audit(actor, "buyer.agreement", f"{buyer_id}={flag} days={days}")
        return bool(n)

    # ---- e-acceptance of credit terms (F-027)
    TERMS_CONSENT = ("I accept these payment terms for the supplies the seller makes to {buyer} on or after today. I am authorised to accept them for {buyer}. "
                     "I understand this is recorded with the date and time, my name and a fingerprint of my network address and browser.")

    def create_terms_offer(self, buyer_id: str, days: int, note: str, actor: str, seller: str) -> Optional[str]:
        b = self.get_buyer(buyer_id)
        if b is None or not 1 <= int(days) <= 45:
            return None
        note = (note or "").strip()[:300]
        text = (f"Payment terms between {seller} (the seller) and {b['name']} (the buyer): the buyer will pay each invoice within {int(days)} days of delivery. "
                f"Where a payment is late, interest is payable as section 16 of the Micro, Small and Medium Enterprises Development Act, 2006 provides. "
                f"These terms apply to supplies made on or after the date of acceptance." + (f" Note from the seller: {note}" if note else ""))
        self.db.execute("UPDATE terms_offers SET status = 'withdrawn' WHERE tenant_id = ? AND buyer_id = ? AND status = 'offered'", (self.tid, buyer_id))
        oid = uuid.uuid4().hex
        self.db.execute("INSERT INTO terms_offers (id, tenant_id, buyer_id, days, note, text, text_sha256, status, offered_by, offered_at) VALUES (?,?,?,?,?,?,?,'offered',?,?)",
                        (oid, self.tid, buyer_id, int(days), note, text, hashlib.sha256(text.encode()).hexdigest(), who(actor), now_iso()))
        self.audit(actor, "terms.offer", f"{buyer_id} {int(days)} days")
        return oid

    def open_terms_offer(self, buyer_id: str) -> Optional[Dict[str, Any]]:
        return self.db.one("SELECT * FROM terms_offers WHERE tenant_id = ? AND buyer_id = ? AND status = 'offered' ORDER BY offered_at DESC", (self.tid, buyer_id))

    def list_terms(self, buyer_id: str) -> List[Dict[str, Any]]:
        return self.db.query("SELECT * FROM terms_offers WHERE tenant_id = ? AND buyer_id = ? ORDER BY offered_at DESC", (self.tid, buyer_id))

    def get_terms(self, offer_id: str) -> Optional[Dict[str, Any]]:
        return self.db.one("SELECT * FROM terms_offers WHERE tenant_id = ? AND id = ?", (self.tid, offer_id))

    def withdraw_terms(self, buyer_id: str, actor: str) -> bool:
        n = self.db.execute("UPDATE terms_offers SET status = 'withdrawn' WHERE tenant_id = ? AND buyer_id = ? AND status = 'offered'", (self.tid, buyer_id))
        if n:
            self.audit(actor, "terms.withdraw", buyer_id)
        return bool(n)

    # ---- one-time code to the buyer's phone before an acceptance counts as verified (F-027)
    OTP_TTL_S, OTP_COOLDOWN_S, OTP_MAX_SENDS, OTP_MAX_TRIES = 600, 60, 3, 5

    def _otp_hash(self, offer_id: str, code: str) -> str:
        return hashlib.sha256(f"dueclock-otp:{self.tid}:{offer_id}:{code}".encode()).hexdigest()

    def otp_issue(self, offer_id: str, last4: str, now: datetime) -> Tuple[Optional[str], str]:
        """(code, '') or (None, reason): a 6-digit code valid 10 minutes, one per minute, three per offer per hour. A newer code replaces older ones."""
        recent = self.db.query("SELECT sent_at FROM terms_otps WHERE tenant_id = ? AND offer_id = ? AND sent_at > ? ORDER BY sent_at DESC", (self.tid, offer_id, (now - timedelta(hours=1)).isoformat(timespec="seconds")))
        if recent and (now - datetime.fromisoformat(recent[0]["sent_at"])).total_seconds() < self.OTP_COOLDOWN_S:
            return None, "wait"
        if len(recent) >= self.OTP_MAX_SENDS:
            return None, "limit"
        code = f"{secrets.randbelow(1_000_000):06d}"
        self.db.execute("UPDATE terms_otps SET used = 1 WHERE tenant_id = ? AND offer_id = ?", (self.tid, offer_id))
        self.db.execute("INSERT INTO terms_otps (id, tenant_id, offer_id, code_hash, last4, sent_at, expires_at) VALUES (?,?,?,?,?,?,?)",
                        (uuid.uuid4().hex, self.tid, offer_id, self._otp_hash(offer_id, code), last4, now.isoformat(timespec="seconds"), (now + timedelta(seconds=self.OTP_TTL_S)).isoformat(timespec="seconds")))
        return code, ""

    def otp_check(self, offer_id: str, code: str, now: datetime) -> Optional[str]:
        """The last four digits of the phone the code went to when it is right (and now spent), else None. Five wrong tries spend the code."""
        row = self.db.one("SELECT * FROM terms_otps WHERE tenant_id = ? AND offer_id = ? AND used = 0 ORDER BY sent_at DESC", (self.tid, offer_id))
        if row is None or row["expires_at"] < now.isoformat(timespec="seconds"):
            return None
        # counted and spent by the database, so requests arriving together cannot get extra tries or use a code twice
        if not self.db.execute("UPDATE terms_otps SET attempts = attempts + 1 WHERE id = ? AND tenant_id = ? AND used = 0 AND attempts < ?", (row["id"], self.tid, self.OTP_MAX_TRIES)):
            return None
        if not hmac.compare_digest(row["code_hash"], self._otp_hash(offer_id, (code or "").strip())):
            return None
        if not self.db.execute("UPDATE terms_otps SET used = 1 WHERE id = ? AND tenant_id = ? AND used = 0", (row["id"], self.tid)):
            return None
        return row["last4"]

    def accept_terms(self, offer_id: str, name: str, ip_hash: str, ua_hash: str, at: str, verified_last4: Optional[str] = None) -> bool:
        """Record the buyer's acceptance and make the terms the buyer's written agreement from that date. Only an open offer can be accepted, once."""
        o = self.get_terms(offer_id)
        name = (name or "").strip()[:120]
        if o is None or o["status"] != "offered" or len(name) < 2:
            return False
        b = self.get_buyer(o["buyer_id"])
        consent = self.TERMS_CONSENT.format(buyer=b["name"])
        n = self.db.execute("UPDATE terms_offers SET status = 'accepted', accepted_at = ?, accepted_name = ?, ip_hash = ?, ua_hash = ?, consent_text = ?, verified_last4 = ?, verified_at = ? WHERE id = ? AND tenant_id = ? AND status = 'offered'",
                            (at, name, ip_hash, ua_hash, consent, verified_last4, at if verified_last4 else None, offer_id, self.tid))
        if not n:
            return False
        self.db.execute("UPDATE buyers SET has_written_agreement = 1, agreed_days = ?, agreement_from = ? WHERE id = ? AND tenant_id = ?", (o["days"], ist_date(at), o["buyer_id"], self.tid))
        self.audit("buyer", "terms.accept", f"{o['buyer_id']} {o['days']} days by {name}" + (f"; code confirmed on phone ending {verified_last4}" if verified_last4 else "; no phone code"))
        return True

    def terms_evidence(self, offer_id: str) -> Optional[Dict[str, Any]]:
        """What proves an acceptance: the exact text and its hash, the consent statement, who and when, the fingerprints, and the audit-chain head at the time of asking."""
        o = self.get_terms(offer_id)
        if o is None:
            return None
        chain = self.audit_verify()
        return {"offer_id": o["id"], "status": o["status"], "buyer_id": o["buyer_id"], "days": o["days"], "terms_text": o["text"], "terms_sha256": o["text_sha256"],
                "text_matches_hash": hashlib.sha256(o["text"].encode()).hexdigest() == o["text_sha256"], "offered_by": o["offered_by"], "offered_at": o["offered_at"],
                "accepted_at": o["accepted_at"], "accepted_name": o["accepted_name"], "consent_statement": o["consent_text"], "phone_code_confirmed": bool(o.get("verified_last4")), "phone_ending": o.get("verified_last4"), "phone_code_confirmed_at": o.get("verified_at"), "network_fingerprint": o["ip_hash"], "browser_fingerprint": o["ua_hash"],
                "applies_to": f"supplies dated {ist_date(o['accepted_at'])} or later" if o["accepted_at"] else None, "audit_chain_ok": chain.get("ok"), "audit_entries": chain.get("entries")}

    # ---- invoices
    def upsert_invoice(self, rec: Dict[str, Any]) -> Tuple[str, str]:
        """Insert or update by tally_guid. Returns (outcome, invoice_id); outcome is inserted/updated/unchanged."""
        existing = self.db.one("SELECT * FROM invoices WHERE tenant_id = ? AND tally_guid = ?" + (" FOR UPDATE" if self.db.kind == "pg" else ""), (self.tid, rec["tally_guid"]))
        amount, pending = to_paise(rec["amount"]), min(to_paise(rec["amount"]), to_paise(rec["pending_amount"]))
        if existing and not rec.get("amount_known", True):
            amount = max(existing["amount_paise"], to_paise(rec["pending_amount"]))   # original amount stays; only the balance moves
            pending = min(amount, to_paise(rec["pending_amount"]))
        status = "PAID" if pending <= 0 else ("PARTIALLY_PAID" if pending < amount else "PENDING")
        if existing:
            if existing["status"] == "DISPUTED" and pending > 0:
                status = "DISPUTED"
            old_unposted = int(existing.get("unposted_paise") or 0)
            paid, paid_before = amount - pending, existing["amount_paise"] - existing["outstanding_paise"]
            # A balance can fall because the bill was priced down; only the rise in what has been paid is money that Tally now reflects
            received = min(max(0, existing["outstanding_paise"] - pending), max(0, paid - paid_before))
            new_unposted = min(max(0, old_unposted - received), pending)
            fields = (rec["invoice_number"], rec["invoice_date"], rec.get("delivery_date"), rec["buyer_id"], amount, pending,
                      int(rec.get("agreed_credit_days") or 0), status, new_unposted)
            current = (existing["invoice_number"], existing["invoice_date"], existing["delivery_date"], existing["buyer_id"],
                       existing["amount_paise"], existing["outstanding_paise"], existing["agreed_credit_days"], existing["status"], old_unposted)
            if fields == current:
                return "unchanged", existing["id"]
            from . import anomalies as _an
            for kind, detail, key in _an.classify_change(existing, {"amount_paise": amount, "outstanding_paise": pending, "invoice_date": rec["invoice_date"],
                                                                  "invoice_number": rec["invoice_number"], "buyer_id": rec["buyer_id"]}, rec.get("amount_known", True)):
                self.add_anomaly(existing["id"], kind, detail, _an.ref(kind, f"{existing['id']}|{key}"))
            unexplained = received - min(received, old_unposted)                      # money Tally shows that no bank match accounts for
            if unexplained > 0 and not rec.get("corrects_same_upload"):
                self.add_adjustment(existing["id"], "payment", ist_date(now_iso()), unexplained, "tally", f"sync:{now_iso()}:{uuid.uuid4().hex[:8]}", True, "balance dropped in Tally; payment date not available")
            self.withdraw_reversed_payments(existing["id"], paid)
            book = self._book_of(existing)
            _tally_moved(book, received, max(0, paid_before - paid), paid, new_unposted)
            self.db.execute(
                "UPDATE invoices SET invoice_number=?, invoice_date=?, delivery_date=?, buyer_id=?, amount_paise=?, "
                "outstanding_paise=?, agreed_credit_days=?, status=?, unposted_paise=?, receipts_json=?, updated_at=? WHERE id=? AND tenant_id=?",
                fields + (json.dumps(book), now_iso(), existing["id"], self.tid),
            )
            return "updated", existing["id"]
        from . import anomalies as _an
        first = self.db.one("SELECT MIN(created_at) AS m FROM invoices WHERE tenant_id = ?", (self.tid,))["m"]
        initial = first is None or first[:10] >= now_iso()[:10]                  # the first day's import brings the whole history: not "late entries"
        iid = uuid.uuid4().hex
        for kind, detail, key in _an.classify_new(rec, getattr(self, "today", None) or datetime.now(timezone.utc).date(), initial):
            self.add_anomaly(iid, kind, detail, _an.ref(kind, key if kind == "GSTIN_INVALID" else f"{iid}|{key}"))     # a bad GSTIN is reported once, not once per invoice
        book = {"open": [], "seen": []}
        _tally_moved(book, amount - pending, 0, amount - pending, 0)          # part paid when first seen: that money is in Tally too
        self.db.execute(
            "INSERT INTO invoices (id, tenant_id, tally_guid, invoice_number, invoice_date, delivery_date, buyer_id, "
            "amount_paise, outstanding_paise, agreed_credit_days, status, receipts_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (iid, self.tid, rec["tally_guid"], rec["invoice_number"], rec["invoice_date"], rec.get("delivery_date"), rec["buyer_id"],
             amount, pending, int(rec.get("agreed_credit_days") or 0), status, json.dumps(book), now_iso(), now_iso()),
        )
        return "inserted", iid

    def withdraw_reversed_payments(self, invoice_id: str, paid_paise: int) -> None:
        """Payments inferred from Tally balances can never add up to more than Tally now shows as paid: a deleted or bounced receipt takes them back, newest first."""
        rows = self.db.query("SELECT id, paise FROM adjustments WHERE tenant_id = ? AND invoice_id = ? AND source = 'tally' ORDER BY event_date DESC, created_at DESC", (self.tid, invoice_id))
        excess = sum(int(r["paise"]) for r in rows) - paid_paise
        for r in rows:
            if excess <= 0:
                return
            cut = min(excess, int(r["paise"]))
            excess -= cut
            if cut == int(r["paise"]):
                self.db.execute("DELETE FROM adjustments WHERE id = ? AND tenant_id = ?", (r["id"], self.tid))
            else:
                self.db.execute("UPDATE adjustments SET paise = paise - ? WHERE id = ? AND tenant_id = ?", (cut, r["id"], self.tid))

    def onboarding_facts(self) -> Dict[str, int]:
        n = lambda sql: int(self.db.one(sql, (self.tid,))["n"])
        return {"syncs": n("SELECT COUNT(*) AS n FROM sync_runs WHERE tenant_id = ? AND status IN ('ok','partial')"), "invoices": n("SELECT COUNT(*) AS n FROM invoices WHERE tenant_id = ?"),
                "consented_buyers": n("SELECT COUNT(*) AS n FROM buyers WHERE tenant_id = ? AND opt_in_at IS NOT NULL AND opted_out_at IS NULL"),
                "links": n("SELECT COUNT(*) AS n FROM buyer_links WHERE tenant_id = ?"), "credits": n("SELECT COUNT(*) AS n FROM bank_credits WHERE tenant_id = ?")}

    # ---- privacy (see privacy.py)
    def consent_record(self, buyer_id: str, purpose: str, channel: str, action: str, source: str, actor: str) -> None:
        self.db.execute("INSERT INTO consent_ledger (id, tenant_id, buyer_id, purpose, channel, action, source, actor, at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (uuid.uuid4().hex, self.tid, buyer_id, purpose, channel, action, (source or "")[:100], who(actor), datetime.now(timezone.utc).isoformat(timespec="microseconds")))

    def consent_history(self, buyer_id: str) -> List[Dict[str, Any]]:
        return self.db.query("SELECT purpose, channel, action, source, actor, at FROM consent_ledger WHERE tenant_id = ? AND buyer_id = ? ORDER BY at, id", (self.tid, buyer_id))

    def get_buyer(self, buyer_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.one("SELECT * FROM buyers WHERE tenant_id = ? AND id = ?", (self.tid, buyer_id))
        if row:
            row["mobile"], row["email"] = self._dec("buyers.mobile", row.get("mobile")), self._dec("buyers.email", row.get("email"))
        return row

    def add_privacy_request(self, buyer_id: str, kind: str, note: str) -> str:
        from .privacy import due_at
        rid, at = uuid.uuid4().hex, now_iso()
        self.db.execute("INSERT INTO privacy_requests (id, tenant_id, buyer_id, kind, note, status, created_at, due_at) VALUES (?,?,?,?,?,'open',?,?)", (rid, self.tid, buyer_id, kind, (note or "")[:500], at, due_at(at)))
        return rid

    def get_privacy_request(self, request_id: str) -> Optional[Dict[str, Any]]:
        return self.db.one("SELECT * FROM privacy_requests WHERE tenant_id = ? AND id = ?", (self.tid, request_id))

    def privacy_verify(self, request_id: str, last4: str) -> bool:
        """Record that the person asking proved control of the buyer's phone on file (code confirmed). Only an open request, once."""
        n = self.db.execute("UPDATE privacy_requests SET verified_last4 = ?, verified_at = ? WHERE tenant_id = ? AND id = ? AND status = 'open' AND verified_last4 IS NULL", (last4, now_iso(), self.tid, request_id))
        if n:
            self.audit("buyer", "privacy.verified", f"{request_id} phone ending {last4}")
        return bool(n)

    def list_privacy_requests(self, status: Optional[str] = "open") -> List[Dict[str, Any]]:
        sql = "SELECT r.*, b.name AS buyer_name FROM privacy_requests r LEFT JOIN buyers b ON b.id = r.buyer_id WHERE r.tenant_id = ?"
        return self.db.query(sql + (" AND r.status = ?" if status else "") + " ORDER BY r.created_at", (self.tid, status) if status else (self.tid,))

    def close_privacy_request(self, request_id: str, status: str, actor: str, outcome: str) -> bool:
        n = self.db.execute("UPDATE privacy_requests SET status = ?, handled_by = ?, handled_at = ?, outcome = ? WHERE tenant_id = ? AND id = ? AND status = 'open'", (status, actor, now_iso(), outcome[:1000], self.tid, request_id))
        if n:
            self.audit(actor, "privacy.request." + status, request_id)
        return bool(n)

    def anonymise_buyer(self, buyer_id: str) -> Dict[str, int]:
        import json as _j
        short = buyer_id[:8]
        old = self.db.one("SELECT name_key, gstin FROM buyers WHERE tenant_id = ? AND id = ?", (self.tid, buyer_id))
        if old and not old["name_key"].startswith("erased:"):
            self.set_setting(self._erasure_marker(old["name_key"], old["gstin"]), buyer_id)      # a hash: the next sync is recognised without keeping the name
            self._scrub_webhooks(old["name_key"], f"Erased buyer {short}", buyer_id)
        self.db.execute("UPDATE buyers SET name = ?, name_key = ?, mobile = NULL, email = NULL, consent_channels = NULL, preferred_channel = NULL, opted_out_at = ?, opt_in_at = NULL WHERE tenant_id = ? AND id = ?",
                        (f"Erased buyer {short}", f"erased:{buyer_id}", now_iso(), self.tid, buyer_id))
        n_notes = 0
        for ev in self.db.query("SELECT e.id, e.payload FROM buyer_events e JOIN invoices i ON i.id = e.invoice_id WHERE e.tenant_id = ? AND i.buyer_id = ?", (self.tid, buyer_id)):
            p = _j.loads(ev["payload"] or "{}")
            if "note" in p or "reply" in p:
                p.pop("note", None)
                p.pop("reply", None)
                self.db.execute("UPDATE buyer_events SET payload = ? WHERE id = ? AND tenant_id = ?", (_j.dumps(p), ev["id"], self.tid))
                n_notes += 1
        self.db.execute("UPDATE reminder_events SET recipient = NULL WHERE tenant_id = ? AND invoice_id IN (SELECT id FROM invoices WHERE tenant_id = ? AND buyer_id = ?)", (self.tid, self.tid, buyer_id))
        n_notes += self.db.execute("UPDATE followups SET note = '' WHERE tenant_id = ? AND buyer_id = ? AND note IS NOT NULL AND note <> ''", (self.tid, buyer_id))
        for ev in self.db.query("SELECT e.id FROM evidence e JOIN invoices i ON i.id = e.invoice_id WHERE e.tenant_id = ? AND i.buyer_id = ? AND e.kind = 'BUYER' AND e.note IS NOT NULL AND e.note <> ''", (self.tid, buyer_id)):
            self.db.execute("UPDATE evidence SET note = '' WHERE id = ? AND tenant_id = ?", (ev["id"], self.tid))          # the buyer's own words about a file they sent; the file itself is kept as proof
            n_notes += 1
        for off in self.db.query("SELECT id FROM terms_offers WHERE tenant_id = ? AND buyer_id = ? AND status <> 'accepted'", (self.tid, buyer_id)):     # proposals nobody accepted prove nothing: remove them
            self.db.execute("DELETE FROM terms_otps WHERE tenant_id = ? AND offer_id = ?", (self.tid, off["id"]))
            self.db.execute("DELETE FROM terms_offers WHERE tenant_id = ? AND id = ?", (self.tid, off["id"]))
        for rq in self.db.query("SELECT id FROM privacy_requests WHERE tenant_id = ? AND buyer_id = ? AND note IS NOT NULL AND note <> ''", (self.tid, buyer_id)):
            self.db.execute("UPDATE privacy_requests SET note = '' WHERE id = ? AND tenant_id = ?", (rq["id"], self.tid))
            n_notes += 1
        self.db.execute("UPDATE buyer_links SET revoked = 1 WHERE tenant_id = ? AND invoice_id IN (SELECT id FROM invoices WHERE tenant_id = ? AND buyer_id = ?)", (self.tid, self.tid, buyer_id))
        # copies of the name kept elsewhere for display
        for r in self.db.query("SELECT id, invoice_number FROM invoices WHERE tenant_id = ? AND buyer_id = ?", (self.tid, buyer_id)):
            self.db.execute("UPDATE tally_batch_rows SET buyer = ? WHERE invoice_id = ? AND tenant_id = ?", (f"Erased buyer {short}", r["id"], self.tid))
            self.db.execute("UPDATE approvals SET summary = ? WHERE tenant_id = ? AND kind = 'firm_step' AND subject_id LIKE ?",
                            (f"Erased buyer {short} / {r['invoice_number']}: firm reminder", self.tid, r["id"] + ":%"))
        self.db.execute("UPDATE buyers SET opt_in_source = NULL WHERE id = ? AND tenant_id = ?", (buyer_id, self.tid))
        self.db.execute("DELETE FROM tenant_settings WHERE tenant_id = ? AND k LIKE 'kept_form:%'", (self.tid,))       # half-filled forms may name this buyer
        n_notes += self.db.execute("UPDATE privacy_requests SET outcome = '' WHERE tenant_id = ? AND buyer_id = ? AND outcome IS NOT NULL AND outcome <> ''", (self.tid, buyer_id))
        self.db.execute("UPDATE consent_ledger SET source = 'removed on erasure' WHERE tenant_id = ? AND buyer_id = ?", (self.tid, buyer_id))
        for credit_id in self.credits_of_buyer(buyer_id):                 # money records stay (amount, date, UTR); who the payer was does not
            self.db.execute("UPDATE bank_credits SET narration = 'removed: buyer erased', payer_name = NULL, payer_vpa = NULL WHERE id = ? AND tenant_id = ?", (credit_id, self.tid))
            n_notes += 1
        aliases = self.db.execute("DELETE FROM payer_aliases WHERE tenant_id = ? AND buyer_id = ?", (self.tid, buyer_id))
        return {"name_mobile_email_consent_cleared": 1, "free_text_notes_removed": n_notes, "payer_aliases_removed": aliases}

    def credits_of_buyer(self, buyer_id: str) -> List[str]:
        """Bank credits confirmed against this buyer's bills."""
        theirs = {r["id"] for r in self.db.query("SELECT id FROM invoices WHERE tenant_id = ? AND buyer_id = ?", (self.tid, buyer_id))}
        rows = self.db.query("SELECT credit_id, allocations FROM matches WHERE tenant_id = ? AND status = 'confirmed'", (self.tid,))
        return sorted({r["credit_id"] for r in rows if any(a.get("invoice_id") in theirs for a in json.loads(r["allocations"]))})

    def _erasure_marker(self, name_key: str, gstin: Optional[str]) -> str:
        return "erased_buyer:" + hashlib.sha256(f"{self.tid}|{name_key}|{gstin or ''}".encode("utf-8")).hexdigest()

    def _scrub_webhooks(self, old_key: str, new_name: str, buyer_id: str) -> None:
        """Events still in the outbox (waiting, or kept for the retention period) lose the buyer's name and their own words."""
        import json as _j
        theirs = {r["id"] for r in self.db.query("SELECT id FROM invoices WHERE tenant_id = ? AND buyer_id = ?", (self.tid, buyer_id))}
        for row in self.db.query("SELECT id, payload FROM webhook_outbox WHERE tenant_id = ?", (self.tid,)):
            data = _j.loads(row["payload"] or "{}")
            named = old_key in (buyer_key(str(data.get("buyer", ""))), legacy_key(str(data.get("buyer", ""))))
            noted = data.get("invoice_id") in theirs and "note" in data
            if named:
                data["buyer"] = new_name
            if noted:
                data.pop("note")
            if named or noted:
                self.db.execute("UPDATE webhook_outbox SET payload = ? WHERE id = ? AND tenant_id = ?", (_j.dumps(data), row["id"], self.tid))

    # ---- feature flags (see flags.py): a tenant's own override lives in its settings
    def flag(self, name: str) -> bool:
        from . import flags
        return flags.resolve(self.tid, name, self.get_setting("flag:" + name))[0]

    def flag_report(self) -> List[Dict[str, Any]]:
        from . import flags
        out = []
        for name, f in flags.FLAGS.items():
            on, why = flags.resolve(self.tid, name, self.get_setting("flag:" + name))
            out.append({"flag": name, "on": on, "because": why, "description": f.description})
        return out

    def set_flag(self, name: str, state: str) -> None:
        from . import flags
        if name not in flags.FLAGS or state not in ("on", "off", "default"):
            raise ValueError("unknown flag or state (on, off, default)")
        self.set_setting("flag:" + name, "" if state == "default" else state)
        self.audit("system", "flag.set", f"{name}={state}")

    # ---- encryption maintenance (see vault.py)
    _ENC_FIELDS = (("buyers", "mobile", "buyers.mobile"), ("buyers", "email", "buyers.email"), ("suppliers", "phone", "suppliers.phone"), ("suppliers", "email", "suppliers.email"),
                   ("webhook_endpoints", "secret", "webhook_endpoints.secret"), ("evidence", "data", "evidence.data"),
                   ("reminder_events", "recipient", "reminder_events.recipient"))

    def vault_status(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"enabled": self.vault.enabled, "current_key": self.vault.current, "fields": {}}
        for table, col, field in self._ENC_FIELDS:
            counts: Dict[str, int] = {}
            for r in self.db.query(f"SELECT {col} AS v FROM {table} WHERE tenant_id = ? AND {col} IS NOT NULL AND {col} <> ''", (self.tid,)):
                v = bytes(r["v"]) if isinstance(r["v"], memoryview) else r["v"]
                k = self.vault.kid_of(v) or "plaintext"
                counts[k] = counts.get(k, 0) + 1
            out["fields"][field] = counts
        return out

    def rekey(self) -> Dict[str, int]:
        """Encrypt anything still plaintext and move values under an older key to the current one. Safe to repeat; run per tenant after adding a new first key."""
        if not self.vault.enabled:
            raise ValueError("no master key configured (DUECLOCK_MASTER_KEYS)")
        done: Dict[str, int] = {}
        for table, col, field in self._ENC_FIELDS:
            n = 0
            key = "tenant_id" if table == "suppliers" else "id"
            for r in self.db.query(f"SELECT {key} AS k, {col} AS v FROM {table} WHERE tenant_id = ? AND {col} IS NOT NULL AND {col} <> ''", (self.tid,)):
                raw = bytes(r["v"]) if isinstance(r["v"], memoryview) else r["v"]
                if not self.vault.needs_rekey(raw):
                    continue
                new = self._enc(field, self.vault.decrypt(self.tid, field, raw, as_bytes=(table == "evidence")))
                new = new.encode() if table == "evidence" else new
                if table == "suppliers":
                    self.db.execute("UPDATE suppliers SET " + col + " = ? WHERE tenant_id = ?", (new, self.tid))
                else:
                    self.db.execute(f"UPDATE {table} SET {col} = ? WHERE id = ? AND tenant_id = ?", (new, r["k"], self.tid))
                n += 1
            done[field] = n
        self.audit("system", "vault.rekey", ",".join(f"{k}={v}" for k, v in done.items()))
        return done

    # ---- outbound webhooks (see webhooks.py)
    def add_webhook_endpoint(self, url: str, events: List[str]) -> Dict[str, Any]:
        import secrets as _s
        eid, secret = uuid.uuid4().hex[:16], "whsec_" + _s.token_urlsafe(24)
        self.db.execute("INSERT INTO webhook_endpoints (id, tenant_id, url, secret, events, active, created_at) VALUES (?,?,?,?,?,1,?)", (eid, self.tid, url, self._enc("webhook_endpoints.secret", secret), ",".join(events) or "*", now_iso()))
        return {"id": eid, "url": url, "secret": secret, "events": events or ["*"]}

    def list_webhook_endpoints(self) -> List[Dict[str, Any]]:
        return self.db.query("SELECT id, url, events, active, created_at, consecutive_dead FROM webhook_endpoints WHERE tenant_id = ? ORDER BY created_at", (self.tid,))

    def get_webhook_endpoint(self, endpoint_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.one("SELECT * FROM webhook_endpoints WHERE tenant_id = ? AND id = ?", (self.tid, endpoint_id))
        if row:
            row["secret"] = self._dec("webhook_endpoints.secret", row["secret"])
        return row

    def delete_webhook_endpoint(self, endpoint_id: str) -> bool:
        self.db.execute("DELETE FROM webhook_outbox WHERE tenant_id = ? AND endpoint_id = ? AND status = 'pending'", (self.tid, endpoint_id))
        return bool(self.db.execute("DELETE FROM webhook_endpoints WHERE tenant_id = ? AND id = ?", (self.tid, endpoint_id)))

    def emit(self, event_type: str, data: Dict[str, Any]) -> int:
        """Queue an event for every active endpoint subscribed to it. Never raises: a webhook problem must not break the action that caused the event."""
        try:
            import json as _j
            n, eid, at = 0, uuid.uuid4().hex, now_iso()
            for ep in self.db.query("SELECT id, events FROM webhook_endpoints WHERE tenant_id = ? AND active = 1", (self.tid,)):
                subs = ep["events"].split(",")
                if "*" in subs or event_type in subs:
                    self.db.execute("INSERT INTO webhook_outbox (id, tenant_id, endpoint_id, event_id, event_type, payload, status, attempts, next_attempt_at, created_at) VALUES (?,?,?,?,?,?,'pending',0,?,?)",
                                    (uuid.uuid4().hex, self.tid, ep["id"], eid, event_type, _j.dumps(data, default=str), at, at))
                    n += 1
            return n
        except Exception:                                                  # noqa: BLE001 - a webhook must never fail the write that caused it
            logging.getLogger("dueclock.store").exception(f"webhook event {event_type} could not be queued")      # no payload: it names buyers
            return 0

    def due_webhooks(self, now_iso_: str, limit: int = 50) -> List[Dict[str, Any]]:
        return self.db.query("SELECT * FROM webhook_outbox WHERE tenant_id = ? AND status = 'pending' AND next_attempt_at <= ? ORDER BY created_at LIMIT ?", (self.tid, now_iso_, limit))

    def claim_webhook(self, row: Dict[str, Any], until_iso: str) -> bool:
        """Take a due delivery before sending it: of two passes running at once (scheduler and "deliver now", or two servers) one gets it. If the sender dies, it falls due again at ``until_iso``."""
        return bool(self.db.execute("UPDATE webhook_outbox SET next_attempt_at = ? WHERE tenant_id = ? AND id = ? AND status = 'pending' AND next_attempt_at = ?",
                                    (until_iso, self.tid, row["id"], row["next_attempt_at"])))

    def webhook_backlog(self, older_than_iso: str) -> int:
        """Webhook deliveries still waiting although they were queued before ``older_than_iso``: a receiver that never answers or a stalled worker."""
        return int(self.db.one("SELECT COUNT(*) AS n FROM webhook_outbox WHERE tenant_id = ? AND status = 'pending' AND created_at < ?", (self.tid, older_than_iso))["n"])

    def failed_reminders_since(self, since_iso: str) -> int:
        return int(self.db.one("SELECT COUNT(*) AS n FROM reminder_events WHERE tenant_id = ? AND status = 'failed' AND sent_at >= ?", (self.tid, since_iso))["n"])

    def finish_webhook(self, row_id: str, status: str, attempts: int, error: str, delivered_at: Optional[str], next_at: Optional[str] = None) -> None:
        self.db.execute("UPDATE webhook_outbox SET status = ?, attempts = ?, last_error = ?, delivered_at = ?, next_attempt_at = COALESCE(?, next_attempt_at) WHERE tenant_id = ? AND id = ?",
                        (status, attempts, error[:200], delivered_at, next_at, self.tid, row_id))

    def webhook_ok(self, endpoint_id: str) -> None:
        self.db.execute("UPDATE webhook_endpoints SET consecutive_dead = 0 WHERE tenant_id = ? AND id = ?", (self.tid, endpoint_id))

    def webhook_dead(self, endpoint_id: str, limit: int) -> None:
        self.db.execute("UPDATE webhook_endpoints SET consecutive_dead = consecutive_dead + 1 WHERE tenant_id = ? AND id = ?", (self.tid, endpoint_id))
        self.db.execute("UPDATE webhook_endpoints SET active = 0 WHERE tenant_id = ? AND id = ? AND consecutive_dead >= ?", (self.tid, endpoint_id, limit))

    def list_webhook_deliveries(self, status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        sql, p = "SELECT id, endpoint_id, event_id, event_type, status, attempts, next_attempt_at, last_error, created_at, delivered_at FROM webhook_outbox WHERE tenant_id = ?", [self.tid]
        if status:
            sql, p = sql + " AND status = ?", p + [status]
        return self.db.query(sql + " ORDER BY created_at DESC LIMIT ?", tuple(p + [limit]))

    # ---- approvals (maker-checker for firm reminders; see reminders.py)
    def request_approval(self, kind: str, subject_id: str, summary: str, requested_by: str) -> str:
        """Creates the request once; returns its status (pending | approved | rejected)."""
        self.db.insert_unique("INSERT INTO approvals (id, tenant_id, kind, subject_id, summary, requested_by, requested_at, status) VALUES (?,?,?,?,?,?,?,'pending')",
                              (uuid.uuid4().hex, self.tid, kind, subject_id, summary[:200], requested_by, now_iso()))
        return self.db.one("SELECT status FROM approvals WHERE tenant_id = ? AND kind = ? AND subject_id = ?", (self.tid, kind, subject_id))["status"]

    def list_approvals(self, status: str = "pending") -> List[Dict[str, Any]]:
        return self.db.query("SELECT * FROM approvals WHERE tenant_id = ? AND status = ? ORDER BY requested_at", (self.tid, status))

    def decide_approval(self, approval_id: str, approve: bool, actor: str) -> bool:
        """A person decides once. Someone who requested it themselves cannot approve it (two people); a system-raised request can be decided by any approver."""
        row = self.db.one("SELECT * FROM approvals WHERE tenant_id = ? AND id = ? AND status = 'pending'", (self.tid, approval_id))
        if row is None:
            return False
        if approve and row["requested_by"] == actor:
            raise PermissionError("the person who requested this cannot approve it")
        if not self.db.execute("UPDATE approvals SET status = ?, decided_by = ?, decided_at = ? WHERE tenant_id = ? AND id = ? AND status = 'pending'", ("approved" if approve else "rejected", actor, now_iso(), self.tid, approval_id)):
            return False                                                  # someone else decided it a moment ago
        self.audit(actor, "approval.approve" if approve else "approval.reject", f"{row['kind']} {row['subject_id']}")
        return True

    def audit_export(self) -> List[Dict[str, Any]]:
        return self.db.query("SELECT seq, at, actor, action, detail, prev_hash, entry_hash FROM audit_log WHERE tenant_id = ? ORDER BY COALESCE(seq, 0), at", (self.tid,))

    # ---- data checks (see anomalies.py)
    def add_anomaly(self, invoice_id: str, kind: str, detail: str, ref: str) -> bool:
        new = self._add_anomaly(invoice_id, kind, detail, ref)
        if new:
            self.emit("anomaly.detected", {"invoice_id": invoice_id, "kind": kind, "detail": detail})
        return new

    def _add_anomaly(self, invoice_id: str, kind: str, detail: str, ref: str) -> bool:
        return self.db.insert_unique("INSERT INTO anomalies (id, tenant_id, invoice_id, kind, detail, ref, status, detected_at) VALUES (?,?,?,?,?,?,'open',?)",
                                     (uuid.uuid4().hex, self.tid, invoice_id, kind, detail, ref, now_iso()))

    def list_anomalies(self, status: str = "open") -> List[Dict[str, Any]]:
        return self.db.query("SELECT a.id, a.invoice_id, a.kind, a.detail, a.status, a.detected_at, i.invoice_number, b.name AS buyer_name FROM anomalies a "
                             "LEFT JOIN invoices i ON i.id = a.invoice_id LEFT JOIN buyers b ON b.id = i.buyer_id WHERE a.tenant_id = ? AND a.status = ? ORDER BY a.detected_at DESC, a.id",
                             (self.tid, status))

    def dismiss_anomaly(self, anomaly_id: str, actor: str) -> bool:
        n = self.db.execute("UPDATE anomalies SET status = 'dismissed', dismissed_at = ?, dismissed_by = ? WHERE tenant_id = ? AND id = ? AND status = 'open'", (now_iso(), who(actor), self.tid, anomaly_id))
        if n:
            self.audit(actor, "anomaly.dismiss", anomaly_id)
        return bool(n)

    def detect_duplicates(self) -> int:
        from . import anomalies as _an
        rows = self.db.query("SELECT id, invoice_number, invoice_date, buyer_id, amount_paise FROM invoices WHERE tenant_id = ? AND status <> 'PAID'", (self.tid,))
        buyers = self.db.query("SELECT b.id AS id, b.name AS name, b.gstin AS gstin, MIN(i.id) AS invoice_id FROM buyers b JOIN invoices i ON i.buyer_id = b.id AND i.tenant_id = b.tenant_id "
                               "WHERE b.tenant_id = ? AND i.status <> 'PAID' AND b.gstin IS NOT NULL AND b.gstin <> '' GROUP BY b.id, b.name, b.gstin", (self.tid,))
        return sum(1 for iid, kind, detail, key in _an.find_duplicates(rows) + _an.find_buyer_overlaps(buyers) if self.add_anomaly(iid, kind, detail, _an.ref(kind, key)))

    # ---- adjustments: dated part payments, credit notes, TDS, advances (see adjustments.py)
    def add_adjustment(self, invoice_id: str, kind: str, event_date: str, paise: int, source: str, ref: str, approximate: bool = False, note: str = "") -> bool:
        return self.db.insert_unique(
            "INSERT INTO adjustments (id, tenant_id, invoice_id, kind, event_date, paise, source, source_ref, approximate, note, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (uuid.uuid4().hex, self.tid, invoice_id, kind, event_date, int(paise), source, ref, 1 if approximate else 0, (note or "")[:200], now_iso()))

    def list_adjustments(self, invoice_id: str) -> List[Dict[str, Any]]:
        return self.db.query("SELECT id, kind, event_date, paise, source, approximate, note, created_at FROM adjustments WHERE tenant_id = ? AND invoice_id = ? ORDER BY event_date, created_at",
                             (self.tid, invoice_id))

    def delete_adjustment(self, adjustment_id: str, invoice_id: str) -> bool:
        return bool(self.db.execute("DELETE FROM adjustments WHERE tenant_id = ? AND id = ? AND invoice_id = ?", (self.tid, adjustment_id, invoice_id)))

    def delete_adjustments_by_ref(self, prefix: str) -> int:
        return self.db.execute("DELETE FROM adjustments WHERE tenant_id = ? AND source_ref LIKE ?", (self.tid, prefix.replace("%", "") + "%"))

    def _attach_adjustments(self, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        by: Dict[str, List[Dict[str, Any]]] = {}
        for a in self.db.query("SELECT invoice_id, kind, event_date, paise, approximate, source FROM adjustments WHERE tenant_id = ? ORDER BY event_date", (self.tid,)):
            by.setdefault(a["invoice_id"], []).append(a)
        for r in rows:
            r["adjustments"] = by.get(r["id"], [])
        return rows

    def get_invoice(self, invoice_id: str) -> Optional[Dict[str, Any]]:
        row = self._dec_buyer_contact(self._get_invoice(invoice_id))
        if row is not None:
            row["adjustments"] = [{"kind": a["kind"], "event_date": a["event_date"], "paise": a["paise"], "approximate": a["approximate"], "source": a["source"]} for a in self.list_adjustments(invoice_id)]
        return row

    def _get_invoice(self, invoice_id: str) -> Optional[Dict[str, Any]]:
        return self.db.one(
            "SELECT i.*, b.name AS buyer_name, (CASE WHEN b.has_written_agreement = 1 AND (b.agreement_from IS NULL OR b.agreement_from <= i.invoice_date) THEN 1 ELSE 0 END) AS buyer_agreement, b.agreement_from AS buyer_agreement_from, b.mobile AS buyer_mobile, b.email AS buyer_email, b.preferred_channel AS buyer_preferred_channel, b.consent_channels AS buyer_consent_channels, "
            "b.opt_in_at, b.opted_out_at, b.language AS buyer_language, b.agreed_days AS buyer_agreed_days FROM invoices i JOIN buyers b ON b.id = i.buyer_id "
            "WHERE i.id = ? AND i.tenant_id = ?", (invoice_id, self.tid))

    def list_invoices(self, include_paid: bool = False) -> List[Dict[str, Any]]:
        sql = ("SELECT i.*, b.name AS buyer_name, (CASE WHEN b.has_written_agreement = 1 AND (b.agreement_from IS NULL OR b.agreement_from <= i.invoice_date) THEN 1 ELSE 0 END) AS buyer_agreement, b.agreement_from AS buyer_agreement_from, b.mobile AS buyer_mobile, b.email AS buyer_email, b.preferred_channel AS buyer_preferred_channel, b.consent_channels AS buyer_consent_channels, "
               "b.opt_in_at, b.opted_out_at, b.language AS buyer_language, b.agreed_days AS buyer_agreed_days FROM invoices i JOIN buyers b ON b.id = i.buyer_id WHERE i.tenant_id = ?")
        if not include_paid:
            sql += " AND i.status <> 'PAID'"
        return self._attach_adjustments([self._dec_buyer_contact(r) for r in self.db.query(sql + " ORDER BY i.invoice_date, i.invoice_number", (self.tid,))])

    # ---- buyer links and events
    def create_link(self, invoice_id: str, expires_at_iso: str) -> str:
        lid = uuid.uuid4().hex
        self.db.execute("INSERT INTO buyer_links (id, tenant_id, invoice_id, created_at, expires_at) VALUES (?,?,?,?,?)",
                        (lid, self.tid, invoice_id, now_iso(), expires_at_iso))
        return lid

    def get_link(self, link_id: str) -> Optional[Dict[str, Any]]:
        return self.db.one("SELECT * FROM buyer_links WHERE id = ? AND tenant_id = ?", (link_id, self.tid))

    def list_links(self, invoice_id: str) -> List[Dict[str, Any]]:
        return self.db.query("SELECT * FROM buyer_links WHERE invoice_id = ? AND tenant_id = ? ORDER BY created_at", (invoice_id, self.tid))

    def revoke_links(self, invoice_id: str) -> int:
        return self.db.execute("UPDATE buyer_links SET revoked = 1 WHERE invoice_id = ? AND tenant_id = ?", (invoice_id, self.tid))

    def touch_link(self, link_id: str) -> None:
        self.db.execute("UPDATE buyer_links SET view_count = view_count + 1, last_viewed_at = ? WHERE id = ? AND tenant_id = ?",
                        (now_iso(), link_id, self.tid))

    def add_event(self, invoice_id: str, link_id: Optional[str], kind: str, payload: Optional[Dict[str, Any]] = None, at: Optional[str] = None) -> None:
        self.db.execute("INSERT INTO buyer_events (id, tenant_id, invoice_id, link_id, kind, payload, at) VALUES (?,?,?,?,?,?,?)",
                        (uuid.uuid4().hex, self.tid, invoice_id, link_id, kind, json.dumps(payload or {}), at or now_iso()))
        name = {"promise": "buyer.promise", "dispute": "buyer.dispute", "received": "buyer.received", "recon": "buyer.reconciliation"}.get(kind)
        if name:
            self.emit(name, {"invoice_id": invoice_id, **(payload or {})})

    def count_events(self, link_id: str, kinds: List[str], since_iso: str) -> int:
        marks = ",".join("?" for _ in kinds)
        row = self.db.one(f"SELECT COUNT(*) AS n FROM buyer_events WHERE tenant_id = ? AND link_id = ? AND kind IN ({marks}) AND at >= ?",
                          (self.tid, link_id, *kinds, since_iso))
        return int(row["n"])

    def events_for_invoice(self, invoice_id: str) -> List[Dict[str, Any]]:
        rows = self.db.query("SELECT kind, payload, at, link_id FROM buyer_events WHERE invoice_id = ? AND tenant_id = ? ORDER BY at", (invoice_id, self.tid))
        return [dict(r, payload=json.loads(r["payload"] or "{}")) for r in rows]

    def dispute_events(self) -> List[Dict[str, Any]]:
        """Every dispute raised and every dispute closed, oldest first, for the outcome statistics."""
        rows = self.db.query("SELECT invoice_id, kind, payload, at FROM buyer_events WHERE tenant_id = ? AND kind IN ('dispute','dispute_resolved') ORDER BY at", (self.tid,))
        return [dict(r, payload=json.loads(r["payload"] or "{}")) for r in rows]

    def set_promise(self, invoice_id: str, promised: Optional[str]) -> bool:
        return bool(self.db.execute("UPDATE invoices SET promised_date = ?, updated_at = ? WHERE id = ? AND tenant_id = ?",
                                    (promised, now_iso(), invoice_id, self.tid)))

    def set_acceptance(self, invoice_id: str, accepted: Optional[str]) -> bool:
        return bool(self.db.execute("UPDATE invoices SET acceptance_date = ?, updated_at = ? WHERE id = ? AND tenant_id = ?", (accepted, now_iso(), invoice_id, self.tid)))

    def set_disputed(self, invoice_id: str) -> bool:
        return bool(self.db.execute("UPDATE invoices SET status = 'DISPUTED', updated_at = ? WHERE id = ? AND tenant_id = ? AND outstanding_paise > 0",
                                    (now_iso(), invoice_id, self.tid)))

    def resolve_dispute(self, invoice_id: str) -> bool:
        return bool(self.db.execute(
            "UPDATE invoices SET status = CASE WHEN outstanding_paise < amount_paise THEN 'PARTIALLY_PAID' ELSE 'PENDING' END, updated_at = ? "
            "WHERE id = ? AND tenant_id = ? AND status = 'DISPUTED'", (now_iso(), invoice_id, self.tid)))

    # ---- consent and settings
    def set_contact(self, buyer_id: str, email: Optional[str], preferred_channel: Optional[str], consent_channels: List[str], actor: str) -> bool:
        """Email address, preferred channel and the channels the buyer agreed to (whatsapp consent is the existing opt-in; sms and email are explicit)."""
        before = set(((self.db.one("SELECT consent_channels AS c FROM buyers WHERE id = ? AND tenant_id = ?", (buyer_id, self.tid)) or {}).get("c") or "").split(",")) - {""}
        for ch in sorted(set(consent_channels) - before):
            self.consent_record(buyer_id, "payment_reminders", ch, "granted", "seller recorded", actor)
        for ch in sorted(before - set(consent_channels)):
            self.consent_record(buyer_id, "payment_reminders", ch, "withdrawn", "seller recorded", actor)
        n = self.db.execute("UPDATE buyers SET email = ?, preferred_channel = ?, consent_channels = ? WHERE id = ? AND tenant_id = ?",
                            (self._enc("buyers.email", email), preferred_channel, ",".join(consent_channels), buyer_id, self.tid))
        if n:
            self.audit(actor, "buyer.contact", f"{buyer_id} preferred={preferred_channel} consent={','.join(consent_channels)}")
        return bool(n)

    def set_opt_in(self, buyer_id: str, source: str, at: Optional[str] = None) -> bool:
        n = self.db.execute("UPDATE buyers SET opt_in_at = ?, opt_in_source = ?, opted_out_at = NULL WHERE id = ? AND tenant_id = ?",
                            (at or now_iso(), source, buyer_id, self.tid))
        if n:
            self.audit("seller", "buyer.opt_in", buyer_id)          # the typed source stays off the audit chain: it can name the person and cannot be erased there
            self.consent_record(buyer_id, "payment_reminders", "whatsapp", "granted", source, "seller")
            number = self._buyer_number(buyer_id)
            if number and self.number_key:                   # a fresh yes lifts a remembered stop as well
                self.db.execute("DELETE FROM stopped_numbers WHERE tenant_id = ? AND number_hash = ?", (self.tid, self._number_hash(number)))
        return bool(n)

    def _carry_stop(self, buyer_id: str, mobile: Optional[str]) -> None:
        """A number that said stop stays stopped when it appears on another record (a ledger renamed in Tally, a number moved across). Only a fresh yes lifts it."""
        from .messaging import normalize_mobile
        number = normalize_mobile(mobile)
        if not number:
            return
        kept = self.db.one("SELECT stopped_at FROM stopped_numbers WHERE tenant_id = ? AND number_hash = ?", (self.tid, self._number_hash(number))) if self.number_key else None
        if kept:
            self._stop_carried(buyer_id, kept["stopped_at"])
            return
        if self.db.one("SELECT 1 AS x FROM buyers WHERE tenant_id = ? AND opted_out_at IS NOT NULL LIMIT 1", (self.tid,)) is None:
            return
        others = [b["id"] for b in self.buyers_with_mobile(number) if b["id"] != buyer_id]
        stopped = [r for r in (self.db.one("SELECT opted_out_at FROM buyers WHERE tenant_id = ? AND id = ?", (self.tid, i)) for i in others) if r and r["opted_out_at"]]
        if stopped:
            self._stop_carried(buyer_id, stopped[0]["opted_out_at"])

    def _stop_carried(self, buyer_id: str, at: str) -> None:
        if self.db.execute("UPDATE buyers SET opted_out_at = ? WHERE id = ? AND tenant_id = ? AND opted_out_at IS NULL", (at, buyer_id, self.tid)):
            self.consent_record(buyer_id, "payment_reminders", "all", "withdrawn", "the same number had said stop", "system")

    def _buyer_number(self, buyer_id: str) -> Optional[str]:
        from .messaging import normalize_mobile
        row = self.db.one("SELECT mobile FROM buyers WHERE tenant_id = ? AND id = ?", (self.tid, buyer_id))
        return normalize_mobile(self._dec("buyers.mobile", row["mobile"])) if row and row["mobile"] else None

    def buyers_with_mobile(self, phone: str) -> List[Dict[str, Any]]:
        """Buyer records holding this number, however it was typed; ``messaged`` says whether we ever tried to reach them."""
        from .messaging import normalize_mobile
        rows = self.db.query("SELECT b.id, b.mobile, (SELECT COUNT(*) FROM reminder_events e JOIN invoices i ON i.id = e.invoice_id WHERE i.buyer_id = b.id AND e.tenant_id = b.tenant_id) AS messaged "
                             "FROM buyers b WHERE b.tenant_id = ? AND b.mobile IS NOT NULL", (self.tid,))
        return [{"id": r["id"], "messaged": bool(r["messaged"])} for r in rows if normalize_mobile(self._dec("buyers.mobile", r["mobile"])) == phone]

    def opt_out(self, buyer_id: str, at: Optional[str] = None, actor: str = "seller") -> bool:
        n = self.db.execute("UPDATE buyers SET opted_out_at = ? WHERE id = ? AND tenant_id = ?", (at or now_iso(), buyer_id, self.tid))
        if n:
            self.audit(actor, "buyer.opt_out", buyer_id)
            self.consent_record(buyer_id, "payment_reminders", "all", "withdrawn", "buyer's request" if actor == "buyer" else "recorded by the seller", actor)
        return bool(n)

    def _number_hash(self, number: str) -> str:
        return hmac.new(self.number_key, f"{self.tid}:{number}".encode(), hashlib.sha256).hexdigest()

    def remember_stop(self, mobile: str, at: Optional[str] = None) -> None:
        """A stop from a number no buyer record holds: keep only a keyed hash, so a record that later gains the number starts stopped."""
        if self.number_key:
            self.db.execute("INSERT INTO stopped_numbers (tenant_id, number_hash, stopped_at) VALUES (?,?,?) ON CONFLICT (tenant_id, number_hash) DO NOTHING",
                            (self.tid, self._number_hash(mobile), at or now_iso()))

    def set_language(self, buyer_id: str, language: str) -> bool:
        return bool(self.db.execute("UPDATE buyers SET language = ? WHERE id = ? AND tenant_id = ?", (language, buyer_id, self.tid)))

    # ---- document extraction review queue (F-036)
    def _ext(self, row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if row is not None:
            row.update(json.loads(self._dec("extractions.body", row.pop("body"))))
        return row

    def add_extraction(self, invoice_id: str, evidence_id: str, doc_type: str, fields: List[Dict[str, Any]], findings: List[Dict[str, Any]], proposal: Optional[Dict[str, Any]], actor: str) -> str:
        """One result per stored file (re-reading replaces it while still in review)."""
        eid = uuid.uuid4().hex
        body = self._enc("extractions.body", json.dumps({"fields": fields, "findings": findings, "proposal": proposal}, separators=(",", ":")))
        self.db.execute("DELETE FROM extractions WHERE tenant_id = ? AND evidence_id = ? AND status = 'review'", (self.tid, evidence_id))
        if not self.db.insert_unique("INSERT INTO extractions (id, tenant_id, invoice_id, evidence_id, doc_type, body, created_at) VALUES (?,?,?,?,?,?,?)", (eid, self.tid, invoice_id, evidence_id, doc_type, body, now_iso())):
            return self.db.one("SELECT id FROM extractions WHERE tenant_id = ? AND evidence_id = ?", (self.tid, evidence_id))["id"]      # already decided: keep that decision
        self.audit(actor, "document.read", f"{evidence_id} {doc_type} {len(fields)} fields {len(findings)} findings")
        return eid

    def get_extraction(self, extraction_id: str) -> Optional[Dict[str, Any]]:
        return self._ext(self.db.one("SELECT * FROM extractions WHERE tenant_id = ? AND id = ?", (self.tid, extraction_id)))

    def list_extractions(self, invoice_id: Optional[str] = None, status: Optional[str] = None) -> List[Dict[str, Any]]:
        q, a = "SELECT * FROM extractions WHERE tenant_id = ?", [self.tid]
        for col, v in (("invoice_id", invoice_id), ("status", status)):
            if v:
                q, a = q + f" AND {col} = ?", a + [v]
        return [self._ext(r) for r in self.db.query(q + " ORDER BY created_at DESC", tuple(a))]

    def decide_extraction(self, extraction_id: str, apply: bool, actor: str) -> Optional[str]:
        """'applied' (credit days put on the buyer as a written agreement), 'dismissed', or None when it is gone or already decided."""
        x = self.get_extraction(extraction_id)
        if x is None or x["status"] != "review":
            return None
        status = "applied" if apply else "dismissed"
        if apply and not x["proposal"]:
            return None
        try:
            with self.db.transaction():
                if not self.db.execute("UPDATE extractions SET status = ?, decided_by = ?, decided_at = ? WHERE tenant_id = ? AND id = ? AND status = 'review'", (status, who(actor), now_iso(), self.tid, extraction_id)):
                    return None                                           # decided a moment ago by someone else: the buyer's terms are applied once
                if apply:
                    inv = self.get_invoice(x["invoice_id"])
                    if inv is None or not self.set_buyer_agreement(inv["buyer_id"], True, actor, x["proposal"]["days"]):
                        raise _Undo()                                     # could not apply: leave it in review
        except _Undo:
            return None
        self.audit(actor, f"document.{status}", extraction_id)
        return status

    # ---- one line of totals per day, so a weekly report can say what changed (F-045)
    def record_snapshot(self, day: str, totals: Dict[str, Any]) -> bool:
        return self.db.insert_unique("INSERT INTO snapshots (tenant_id, day, outstanding_paise, overdue_paise, overdue_count, interest_paise) VALUES (?,?,?,?,?,?)",
                                     (self.tid, day, to_paise(totals["outstanding"]), to_paise(totals["overdue"]), int(totals["overdue_count"]), to_paise(totals["interest"])))

    def snapshot_on_or_before(self, day: str) -> Optional[Dict[str, Any]]:
        return self.db.one("SELECT * FROM snapshots WHERE tenant_id = ? AND day <= ? ORDER BY day DESC", (self.tid, day))

    def snapshots(self, since: str) -> List[Dict[str, Any]]:
        return self.db.query("SELECT * FROM snapshots WHERE tenant_id = ? AND day >= ? ORDER BY day", (self.tid, since))

    # ---- Tally voucher files (F-042): what was handed to the accountant, so a re-run proposes only new interest and a batch can be reversed
    def tally_exported_paise(self) -> Dict[str, int]:
        rows = self.db.query("SELECT r.invoice_id AS i, SUM(r.amount_paise) AS p FROM tally_batch_rows r JOIN tally_batches b ON b.id = r.batch_id AND b.tenant_id = r.tenant_id "
                             "WHERE r.tenant_id = ? AND b.reversed_at IS NULL GROUP BY r.invoice_id", (self.tid,))
        return {r["i"]: int(r["p"]) for r in rows}

    def add_tally_batch(self, kind: str, as_of: str, company: str, dr: str, cr: str, rows: List[Dict[str, Any]], actor: str, batch_id: Optional[str] = None) -> str:
        bid = batch_id or uuid.uuid4().hex
        self.db.execute("INSERT INTO tally_batches (id, tenant_id, kind, as_of, company, dr_ledger, cr_ledger, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (bid, self.tid, kind, as_of, company, dr, cr, who(actor), now_iso()))
        for r in rows:
            self.db.execute("INSERT INTO tally_batch_rows (batch_id, tenant_id, invoice_id, invoice_number, buyer, remote_id, amount_paise, voucher_date) VALUES (?,?,?,?,?,?,?,?)",
                            (bid, self.tid, r["invoice_id"], r["invoice_number"], r["buyer"], r["remote_id"], r["amount_paise"], r["date"]))
        self.audit(actor, "tally.batch", f"{bid} {kind} {len(rows)} vouchers as of {as_of}")
        return bid

    def list_tally_batches(self) -> List[Dict[str, Any]]:
        return self.db.query("SELECT b.*, (SELECT COUNT(*) FROM tally_batch_rows r WHERE r.batch_id = b.id) AS vouchers, "
                             "(SELECT COALESCE(SUM(amount_paise), 0) FROM tally_batch_rows r WHERE r.batch_id = b.id) AS total_paise FROM tally_batches b WHERE b.tenant_id = ? ORDER BY b.created_at DESC", (self.tid,))

    def get_tally_batch(self, batch_id: str) -> Optional[Dict[str, Any]]:
        b = self.db.one("SELECT * FROM tally_batches WHERE tenant_id = ? AND id = ?", (self.tid, batch_id))
        if b is not None:
            b["rows"] = self.db.query("SELECT * FROM tally_batch_rows WHERE tenant_id = ? AND batch_id = ? ORDER BY invoice_number", (self.tid, batch_id))
        return b

    def reverse_tally_batch(self, batch_id: str, actor: str) -> bool:
        n = self.db.execute("UPDATE tally_batches SET reversed_at = ?, reversed_by = ? WHERE tenant_id = ? AND id = ? AND reversed_at IS NULL", (now_iso(), who(actor), self.tid, batch_id))
        if n:
            self.audit(actor, "tally.reverse", batch_id)
        return bool(n)

    def get_setting(self, k: str, default: Optional[str] = None) -> Optional[str]:
        row = self.db.one("SELECT v FROM tenant_settings WHERE tenant_id = ? AND k = ?", (self.tid, k))
        return row["v"] if row else default

    def set_setting(self, k: str, v: str) -> None:
        self.db.execute("DELETE FROM tenant_settings WHERE tenant_id = ? AND k = ?", (self.tid, k))
        self.db.execute("INSERT INTO tenant_settings (tenant_id, k, v) VALUES (?,?,?)", (self.tid, k, v))

    def set_invoice_paused(self, invoice_id: str, paused: bool) -> bool:
        return bool(self.db.execute("UPDATE invoices SET paused = ? WHERE id = ? AND tenant_id = ?", (1 if paused else 0, invoice_id, self.tid)))

    # ---- reminder events (one row per invoice and step: the idempotency key)
    def claim_step(self, invoice_id: str, step: str, channel: str, template: str, language: str, at: str) -> Optional[str]:
        eid = uuid.uuid4().hex
        ok = self.db.insert_unique(
            "INSERT INTO reminder_events (id, tenant_id, invoice_id, step, channel, status, template, language, attempts, created_at) "
            "VALUES (?,?,?,?,?,'sending',?,?,0,?)", (eid, self.tid, invoice_id, step, channel, template, language, at))
        return eid if ok else None                                 # False: someone already claimed this step

    def update_event(self, event_id: str, **f: Any) -> None:
        if not f:
            return
        cols = ", ".join(f"{k} = ?" for k in f)
        self.db.execute(f"UPDATE reminder_events SET {cols} WHERE id = ? AND tenant_id = ?", (*f.values(), event_id, self.tid))

    def events_for_steps(self, invoice_id: str) -> List[Dict[str, Any]]:
        return self.db.query("SELECT * FROM reminder_events WHERE invoice_id = ? AND tenant_id = ?", (invoice_id, self.tid))

    def number_peers(self) -> Dict[str, List[str]]:
        """Buyer records that share a mobile number (two ledgers for one firm, say): one person reads all their messages. Only shared numbers are listed."""
        from .messaging import normalize_mobile
        by: Dict[str, List[str]] = {}
        for r in self.db.query("SELECT id, mobile FROM buyers WHERE tenant_id = ? AND mobile IS NOT NULL", (self.tid,)):
            n = normalize_mobile(self._dec("buyers.mobile", r["mobile"]))
            if n:
                by.setdefault(n, []).append(r["id"])
        return {i: ids for ids in by.values() if len(ids) > 1 for i in ids}

    def set_recipient(self, event_id: str, number: str) -> None:
        """The number a message is about to go to (encrypted like other numbers): the daily limit follows the phone even if the records are edited afterwards."""
        self.db.execute("UPDATE reminder_events SET recipient = ? WHERE id = ? AND tenant_id = ?", (self._enc("reminder_events.recipient", number), event_id, self.tid))

    def numbers_messaged_since(self, since_iso: str) -> Set[str]:
        rows = self.db.query("SELECT recipient FROM reminder_events WHERE tenant_id = ? AND recipient IS NOT NULL AND status IN ('sending','sent','delivered','read','unknown') "
                             "AND COALESCE(sent_at, created_at) >= ?", (self.tid, since_iso))
        return {n for n in (self._dec("reminder_events.recipient", r["recipient"]) for r in rows) if n}

    def count_buyer_events_since(self, buyer_id: str, since_iso: str, also: Sequence[str] = ()) -> int:
        ids = tuple(dict.fromkeys((buyer_id, *also)))
        row = self.db.one("SELECT COUNT(*) AS n FROM reminder_events e JOIN invoices i ON i.id = e.invoice_id "
                          f"WHERE e.tenant_id = ? AND i.buyer_id IN ({','.join('?' * len(ids))}) AND (e.created_at >= ? OR e.sent_at >= ?) AND e.status <> 'failed'",
                          (self.tid, *ids, since_iso, since_iso))
        return int(row["n"])

    def buyer_had_message_since(self, buyer_id: str, since_iso: str, also: Sequence[str] = ()) -> bool:
        """True if a message to this buyer went out, or may have, since ``since_iso``. Retries still waiting do not count."""
        ids = tuple(dict.fromkeys((buyer_id, *also)))
        return self.db.one(f"SELECT 1 AS x FROM reminder_events e JOIN invoices i ON i.id = e.invoice_id WHERE e.tenant_id = ? AND i.buyer_id IN ({','.join('?' * len(ids))}) "
                           "AND e.status IN ('sending','sent','delivered','read','unknown') AND COALESCE(e.sent_at, e.created_at) >= ? LIMIT 1",
                           (self.tid, *ids, since_iso)) is not None

    def due_retries(self, now_iso_: str) -> List[Dict[str, Any]]:
        return self.db.query("SELECT * FROM reminder_events WHERE tenant_id = ? AND status = 'retry' AND next_attempt_at <= ? ORDER BY created_at", (self.tid, now_iso_))

    def claim_retry(self, event_id: str) -> bool:
        """Take a due retry before sending it: of two overlapping passes only one gets True."""
        return bool(self.db.execute("UPDATE reminder_events SET status = 'sending' WHERE id = ? AND tenant_id = ? AND status = 'retry'", (event_id, self.tid)))

    def claim_fallback(self, event_id: str, detail: str) -> bool:
        return bool(self.db.execute("UPDATE reminder_events SET detail = ? WHERE id = ? AND tenant_id = ? AND detail = ?",
                                    (detail.replace('"pending"', '"claimed"'), event_id, self.tid, detail)))

    def read_history(self, buyer_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Sent WhatsApp reminders with when they were read (None if not read): the optimiser's raw material."""
        sql = ("SELECT e.sent_at, e.read_at, e.delivered_at, i.buyer_id FROM reminder_events e JOIN invoices i ON i.id = e.invoice_id "
               "WHERE e.tenant_id = ? AND e.channel = 'whatsapp' AND e.sent_at IS NOT NULL AND e.status IN ('sent','delivered','read')")
        return self.db.query(sql + (" AND i.buyer_id = ?" if buyer_id else ""), (self.tid, buyer_id) if buyer_id else (self.tid,))

    def pending_fallbacks(self) -> List[Dict[str, Any]]:
        """Messages the provider accepted but later reported undeliverable, still waiting for the next channel to be tried."""
        return self.db.query("SELECT * FROM reminder_events WHERE tenant_id = ? AND status = 'failed' AND detail LIKE '%\"fallback\": \"pending\"%' ORDER BY created_at", (self.tid,))

    def event_by_provider_id(self, message_id: str) -> Optional[Dict[str, Any]]:
        return self.db.one("SELECT * FROM reminder_events WHERE tenant_id = ? AND provider_message_id = ?", (self.tid, message_id))

    def paid_invoices_awaiting_receipt(self) -> List[Dict[str, Any]]:
        return [self._dec_buyer_contact(r) for r in self._paid_invoices_awaiting_receipt()]

    def _paid_invoices_awaiting_receipt(self) -> List[Dict[str, Any]]:
        return self.db.query(
            "SELECT i.*, b.name AS buyer_name, b.mobile AS buyer_mobile, b.email AS buyer_email, b.preferred_channel AS buyer_preferred_channel, b.consent_channels AS buyer_consent_channels, b.opt_in_at, b.opted_out_at, b.language AS buyer_language "
            "FROM invoices i JOIN buyers b ON b.id = i.buyer_id WHERE i.tenant_id = ? AND (i.status = 'PAID' OR i.outstanding_paise <= COALESCE(i.unposted_paise, 0)) "
            "AND EXISTS (SELECT 1 FROM reminder_events r WHERE r.invoice_id = i.id AND r.status IN ('sent','delivered','read') "
            "AND r.step NOT LIKE 'S6%' AND r.step <> 'S7') "
            "AND NOT EXISTS (SELECT 1 FROM reminder_events r2 WHERE r2.invoice_id = i.id AND r2.step = 'S7')", (self.tid,))

    def promise_events(self) -> List[Dict[str, Any]]:
        rows = self.db.query("SELECT invoice_id, payload, at FROM buyer_events WHERE tenant_id = ? AND kind = 'promise' ORDER BY at", (self.tid,))
        return [dict(r, payload=json.loads(r["payload"] or "{}")) for r in rows]

    def reminder_stats(self) -> Dict[str, Any]:
        rows = self.db.query("SELECT status, COUNT(*) AS n FROM reminder_events WHERE tenant_id = ? GROUP BY status", (self.tid,))
        by = {r["status"]: r["n"] for r in rows}
        delivered_or_better = sum(by.get(s, 0) for s in ("sent", "delivered", "read"))
        by_step = {r["step"]: r["n"] for r in self.db.query("SELECT step, COUNT(*) AS n FROM reminder_events WHERE tenant_id = ? GROUP BY step", (self.tid,))}
        return {"by_status": by, "by_step": by_step, "accepted": delivered_or_better,
                "open_rate": round(by.get("read", 0) / delivered_or_better, 4) if delivered_or_better else None}

    # ---- bank credits and matching
    def insert_credit(self, c: Dict[str, Any]) -> Optional[str]:
        cid = uuid.uuid4().hex
        ok = self.db.insert_unique(
            "INSERT INTO bank_credits (id, tenant_id, txn_date, amount_paise, utr, narration, payer_name, payer_vpa, source, status, matched_paise, dedupe_key, imported_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,'unmatched',0,?,?)",
            (cid, self.tid, c["txn_date"], c["amount_paise"], c.get("utr"), c.get("narration"), c.get("payer_name"), c.get("payer_vpa"),
             c.get("source"), c["dedupe_key"], c.get("imported_at") or now_iso()))
        return cid if ok else None

    def get_credit(self, credit_id: str) -> Optional[Dict[str, Any]]:
        return self.db.one("SELECT * FROM bank_credits WHERE id = ? AND tenant_id = ?", (credit_id, self.tid))

    def list_credits(self, status: Optional[str] = None, limit: int = 200) -> List[Dict[str, Any]]:
        sql, args = "SELECT * FROM bank_credits WHERE tenant_id = ?", [self.tid]
        if status:
            sql += " AND status = ?"; args.append(status)
        return self.db.query(sql + " ORDER BY txn_date DESC, imported_at DESC LIMIT ?", (*args, limit))

    def update_credit(self, credit_id: str, **f: Any) -> None:
        cols = ", ".join(f"{k} = ?" for k in f)
        self.db.execute(f"UPDATE bank_credits SET {cols} WHERE id = ? AND tenant_id = ?", (*f.values(), credit_id, self.tid))

    def add_match(self, credit_id: str, status: str, score: float, method: str, reasons: List[str], allocations: List[Dict[str, Any]],
                  confirmed_by: Optional[str] = None, at: Optional[str] = None) -> str:
        mid = uuid.uuid4().hex
        self.db.execute("INSERT INTO matches (id, tenant_id, credit_id, status, score, method, reasons, allocations, created_at, confirmed_at, confirmed_by) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (mid, self.tid, credit_id, status, score, method, json.dumps(reasons), json.dumps(allocations), at or now_iso(),
                         at if status == "confirmed" else None, confirmed_by))
        return mid

    def _match(self, row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        return None if row is None else dict(row, reasons=json.loads(row["reasons"] or "[]"), allocations=json.loads(row["allocations"]))

    def get_match(self, match_id: str) -> Optional[Dict[str, Any]]:
        return self._match(self.db.one("SELECT * FROM matches WHERE id = ? AND tenant_id = ?", (match_id, self.tid)))

    def matches_for_credit(self, credit_id: str) -> List[Dict[str, Any]]:
        return [self._match(r) for r in self.db.query("SELECT * FROM matches WHERE credit_id = ? AND tenant_id = ? ORDER BY score DESC, created_at", (credit_id, self.tid))]

    def lock_for_allocation(self, credit_id: str, invoice_ids: List[str]) -> None:
        """Inside a transaction, before reading amounts that are about to be spent: a write that changes nothing takes the row locks (PostgreSQL) or the write lock (SQLite),
        so a second allocation of the same money waits and then sees the first. Invoices are locked in one order, so two callers cannot deadlock."""
        self.db.execute("UPDATE bank_credits SET matched_paise = matched_paise WHERE id = ? AND tenant_id = ?", (credit_id, self.tid))
        for iid in sorted(set(invoice_ids)):
            self.db.execute("UPDATE invoices SET unposted_paise = unposted_paise WHERE id = ? AND tenant_id = ?", (iid, self.tid))

    def claim_match(self, match_id: str, from_status: str, **f: Any) -> bool:
        """Move a match out of ``from_status`` in one conditional UPDATE: of any number of simultaneous callers (threads, servers) exactly one gets True."""
        cols = ", ".join(f"{k} = ?" for k in f)
        return bool(self.db.execute(f"UPDATE matches SET {cols} WHERE id = ? AND tenant_id = ? AND status = ?", (*f.values(), match_id, self.tid, from_status)))

    def update_match(self, match_id: str, **f: Any) -> None:
        cols = ", ".join(f"{k} = ?" for k in f)
        self.db.execute(f"UPDATE matches SET {cols} WHERE id = ? AND tenant_id = ?", (*f.values(), match_id, self.tid))

    def delete_suggested_matches(self, credit_id: str) -> None:
        self.db.execute("DELETE FROM matches WHERE credit_id = ? AND tenant_id = ? AND status = 'suggested'", (credit_id, self.tid))

    # ---- what Tally has already taken off each bill: the one rule for whether matched bank money comes off the balance
    # invoices.receipts_json holds {"open": [...], "seen": [...]}. "open" is bank money matched but not yet in Tally (it makes up unposted_paise);
    # "seen" is money a Tally balance already reflects: {"d": date noticed, "p": paise, "m": match holding it or None, "c": credit id or None}.
    # The adjustments table only dates payments for the interest calculation; it never decides what is taken off.
    def _receipts(self, invoice_id: str, without: Optional[str] = None) -> Tuple[Dict[str, Any], int]:
        lock = " FOR UPDATE" if self.db.kind == "pg" else ""
        row = self.db.one("SELECT * FROM invoices WHERE id = ? AND tenant_id = ?" + lock, (invoice_id, self.tid))
        return self._book_of(row, without), int((row or {}).get("unposted_paise") or 0)

    def _book_of(self, row: Optional[Dict[str, Any]], without: Optional[str] = None) -> Dict[str, Any]:
        """The bill's receipts. A bill last written before receipts were tracked has none stored: rebuild them from its balance and confirmed matches.

        What Tally shows paid beyond what matches put there is unclaimed. The day Tally showed it is not known; the bill's last change is the
        latest it can have been, so a credit dated after that is never taken for it. ``without`` is a match being booked right now."""
        if not row or row.get("receipts_json"):
            return _load_receipts(row)
        done = [(m["id"], m["credit_id"], sum(a["paise"] for a in json.loads(m["allocations"]) if a["invoice_id"] == row["id"]))
                for m in self.db.query("SELECT id, credit_id, allocations FROM matches WHERE tenant_id = ? AND status = 'confirmed' ORDER BY confirmed_at, created_at", (self.tid,))
                if m["id"] != without]
        unposted = int(row.get("unposted_paise") or 0)
        paid = row["amount_paise"] - row["outstanding_paise"]
        posted = min(paid, max(0, sum(p for _, _, p in done) - unposted))              # matched money that Tally has since recorded
        changed = ist_date(row["updated_at"]) if row.get("updated_at") else ist_date(now_iso())
        book: Dict[str, Any] = {"open": [], "seen": []}
        rest = paid - posted
        for mid, cid, paise in done:
            use = min(paise, posted)
            posted, paise = posted - use, paise - use
            if use:
                book["seen"].append({"d": changed, "p": use, "m": mid, "c": cid, "u": 1})
            if min(paise, unposted):
                book["open"].append({"m": mid, "c": cid, "p": min(paise, unposted)})
                unposted -= min(paise, unposted)
        if rest:
            book["seen"].append({"d": changed, "p": rest, "m": None, "c": None})
        return book

    def already_in_tally(self, invoice_id: str, credit: Dict[str, Any], paise: int, in_tally: Optional[bool] = None) -> int:
        """How much of this allocation Tally's balance already reflects, so it must not be taken off again."""
        return _claim(self._receipts(invoice_id)[0], credit, paise, None, in_tally)

    def unclaimed_receipts(self, invoice_id: str) -> int:
        """Money Tally shows received on this bill that no bank credit has been tied to."""
        return sum(x["p"] for x in self._receipts(invoice_id)[0]["seen"] if x["m"] is None)

    def receipts_this_credit_could_be(self, credit: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Bills, paid ones included, shaped for the matcher: what each shows received around this credit's date and tied to no other credit."""
        day = date.fromisoformat(credit["txn_date"])
        out = []
        for r in self.invoices_with_unclaimed_receipts():
            paise = sum(x["p"] for x in self._receipts(r["id"])[0]["seen"]
                        if x["m"] is None and (x["c"] == credit["id"] or 0 <= (date.fromisoformat(x["d"]) - day).days <= SEEN_WINDOW_DAYS))
            if paise:
                out.append(dict(r, effective_paise=paise))
        return out

    def invoices_with_unclaimed_receipts(self) -> List[Dict[str, Any]]:
        rows = self.db.query(
            "SELECT i.id, i.invoice_number, i.invoice_date, i.buyer_id, b.name AS buyer_name, i.outstanding_paise - COALESCE(i.unposted_paise,0) AS effective_paise "
            "FROM invoices i JOIN buyers b ON b.id = i.buyer_id WHERE i.tenant_id = ? AND i.amount_paise > i.outstanding_paise "
            "ORDER BY i.invoice_date, i.invoice_number", (self.tid,))
        out = [dict(r, unclaimed_paise=self.unclaimed_receipts(r["id"])) for r in rows]
        from .upi import payref
        return [dict(r, payref=payref(self.tid, r["id"])) for r in out if r["unclaimed_paise"]]

    def book_match(self, invoice_id: str, match_id: str, credit: Dict[str, Any], paise: int, in_tally: Optional[bool] = None) -> int:
        """Take this match off the balance; returns the part not taken off because Tally already shows it."""
        with self.db.transaction():
            book, _ = self._receipts(invoice_id, without=match_id)
            rest = paise - _claim(book, credit, paise, match_id, in_tally)
            if rest:
                book["open"].append({"m": match_id, "c": credit["id"], "p": rest})
            self._save_receipts(invoice_id, book, rest)
        return paise - rest

    def unbook_match(self, invoice_id: str, match_id: str, paise: int) -> List[Tuple[str, int]]:
        """Undo: put back only what this match itself still holds off the balance. What Tally has recorded stays Tally's and can be matched again.
        Returns (date, paise) of money Tally recorded that only this match dated, so the caller can keep a record of it."""
        with self.db.transaction():
            book, unposted = self._receipts(invoice_id)
            mine = [o for o in book["open"] if o["m"] == match_id]
            held = [x for x in book["seen"] if x["m"] == match_id]
            if mine or held:
                back = sum(o["p"] for o in mine)
            else:                                   # confirmed before receipts were tracked: never take what another match is holding
                back = min(paise, max(0, unposted - sum(o["p"] for o in book["open"])))
            book["open"] = [o for o in book["open"] if o["m"] != match_id]
            unrecorded = []
            for x in held:
                x["m"] = None
                if x.pop("u", None):
                    unrecorded.append((x["d"], x["p"]))
            self._save_receipts(invoice_id, book, -back)
        return unrecorded

    def _save_receipts(self, invoice_id: str, book: Dict[str, Any], delta_paise: int) -> None:
        self.apply_unposted(invoice_id, delta_paise)
        self.db.execute("UPDATE invoices SET receipts_json = ? WHERE id = ? AND tenant_id = ?", (json.dumps(book), invoice_id, self.tid))

    def apply_unposted(self, invoice_id: str, delta_paise: int) -> None:
        self.db.execute("UPDATE invoices SET unposted_paise = MAX(0, MIN(outstanding_paise, COALESCE(unposted_paise,0) + ?)), updated_at = ? WHERE id = ? AND tenant_id = ?"
                        if self.db.kind == "sqlite" else
                        "UPDATE invoices SET unposted_paise = GREATEST(0, LEAST(outstanding_paise, COALESCE(unposted_paise,0) + ?)), updated_at = ? WHERE id = ? AND tenant_id = ?",
                        (delta_paise, now_iso(), invoice_id, self.tid))

    def matching_invoices(self) -> List[Dict[str, Any]]:
        from .upi import payref
        rows = self._matching_invoices()
        for r in rows:
            r["payref"] = payref(self.tid, r["id"])
        return rows

    def _matching_invoices(self) -> List[Dict[str, Any]]:
        return self.db.query(
            "SELECT i.id, i.invoice_number, i.invoice_date, i.buyer_id, b.name AS buyer_name, i.outstanding_paise - COALESCE(i.unposted_paise,0) AS effective_paise "
            "FROM invoices i JOIN buyers b ON b.id = i.buyer_id WHERE i.tenant_id = ? AND i.status <> 'PAID' AND i.outstanding_paise > COALESCE(i.unposted_paise,0) "
            "ORDER BY i.invoice_date, i.invoice_number", (self.tid,))

    def aliases(self) -> Dict[str, str]:
        return {r["alias_key"]: r["buyer_id"] for r in self.db.query("SELECT alias_key, buyer_id FROM payer_aliases WHERE tenant_id = ?", (self.tid,))}

    def put_alias(self, alias_key: str, buyer_id: str) -> None:
        self.db.execute("DELETE FROM payer_aliases WHERE tenant_id = ? AND alias_key = ?", (self.tid, alias_key))
        self.db.execute("INSERT INTO payer_aliases (tenant_id, alias_key, buyer_id) VALUES (?,?,?)", (self.tid, alias_key, buyer_id))

    def reconciliation_summary(self) -> Dict[str, Any]:
        rows = self.db.query("SELECT status, COUNT(*) AS n, COALESCE(SUM(amount_paise - matched_paise),0) AS open_paise FROM bank_credits WHERE tenant_id = ? GROUP BY status", (self.tid,))
        unposted = self.db.one("SELECT COALESCE(SUM(unposted_paise),0) AS p, COUNT(*) AS n FROM invoices WHERE tenant_id = ? AND COALESCE(unposted_paise,0) > 0", (self.tid,))
        return {"credits": {r["status"]: {"count": r["n"], "unallocated": to_rupees(r["open_paise"])} for r in rows},
                "matched_not_yet_in_tally": {"invoices": unposted["n"], "amount": to_rupees(unposted["p"])}}

    # ---- sync log and audit
    def record_sync(self, **k: Any) -> str:
        sid = uuid.uuid4().hex
        self.db.execute(
            "INSERT INTO sync_runs (id, tenant_id, connector_version, tally_version, os, started_at, finished_at, status, "
            "records_received, inserted, updated, unchanged, errors, error_detail) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, self.tid, k.get("connector_version"), k.get("tally_version"), k.get("os"), k.get("started_at"), now_iso(),
             k.get("status"), k.get("received", 0), k.get("inserted", 0), k.get("updated", 0), k.get("unchanged", 0),
             k.get("errors", 0), k.get("error_detail")),
        )
        return sid

    def list_syncs(self, limit: int = 20) -> List[Dict[str, Any]]:
        return self.db.query("SELECT * FROM sync_runs WHERE tenant_id = ? ORDER BY finished_at DESC LIMIT ?", (self.tid, limit))

    def audit(self, actor: str, action: str, detail: str = "") -> None:
        """Append a hash-chained entry. Two writers racing for the same position: the loser retries on the next one.
        When a named person is signed in to the owner screen, generic actors ('seller', 'owner screen') are recorded as that person."""
        actor = who(actor)
        with _AUDIT_LOCK:                                    # one writer at a time inside this process; the UNIQUE index and the retry cover other processes
            self._audit_append(actor, action, detail)

    def _audit_append(self, actor: str, action: str, detail: str) -> None:
        for attempt in range(60):
            if attempt:
                time.sleep(min(0.002 * attempt, 0.05))
            last = self.db.one("SELECT seq, entry_hash FROM audit_log WHERE tenant_id = ? AND seq IS NOT NULL ORDER BY seq DESC LIMIT 1", (self.tid,))
            seq, prev = (last["seq"] + 1, last["entry_hash"]) if last else (1, auditchain.GENESIS)
            rid, at = uuid.uuid4().hex, now_iso()
            h = auditchain.entry_hash(prev, seq, rid, actor, action, detail, at)
            if self.db.insert_unique("INSERT INTO audit_log (id, tenant_id, actor, action, detail, at, seq, prev_hash, entry_hash) VALUES (?,?,?,?,?,?,?,?,?)",
                                     (rid, self.tid, actor, action, detail, at, seq, prev, h)):
                return
        raise RuntimeError("could not append to the audit log (too many concurrent writers)")

    # ---- evidence vault (files attached to an invoice; see evidence.py)
    _EV_COLS = "id, invoice_id, kind, filename, content_type, sha256, size, note, uploaded_by, uploaded_at"

    def add_evidence(self, invoice_id: str, kind: str, filename: str, content_type: str, data: bytes, note: str, actor: str, max_files: int) -> Dict[str, Any]:
        """Stores the file once per (invoice, content hash). Returns the row without the bytes. Raises OverflowError past ``max_files``."""
        import hashlib as _h
        digest = _h.sha256(data).hexdigest()
        have = self.db.one(f"SELECT {self._EV_COLS} FROM evidence WHERE tenant_id = ? AND invoice_id = ? AND sha256 = ?", (self.tid, invoice_id, digest))
        if have:
            return have
        if int(self.db.one("SELECT COUNT(*) AS n FROM evidence WHERE tenant_id = ? AND invoice_id = ?", (self.tid, invoice_id))["n"]) >= max_files:
            raise OverflowError(f"at most {max_files} files per invoice")
        eid = uuid.uuid4().hex
        self.db.insert_unique("INSERT INTO evidence (id, tenant_id, invoice_id, kind, filename, content_type, sha256, size, note, uploaded_by, uploaded_at, data) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                              (eid, self.tid, invoice_id, kind, filename, content_type, digest, len(data), (note or "")[:300], who(actor), now_iso(),
                               (self._enc("evidence.data", data) or "").encode() if self.vault.enabled else data))
        self.audit(actor, "evidence.add", f"{invoice_id} {kind} {filename} sha256={digest[:16]}")
        return self.db.one(f"SELECT {self._EV_COLS} FROM evidence WHERE tenant_id = ? AND invoice_id = ? AND sha256 = ?", (self.tid, invoice_id, digest))

    def list_evidence(self, invoice_id: str) -> List[Dict[str, Any]]:
        return self.db.query(f"SELECT {self._EV_COLS} FROM evidence WHERE tenant_id = ? AND invoice_id = ? ORDER BY uploaded_at, id", (self.tid, invoice_id))

    def get_evidence(self, evidence_id: str, with_data: bool = True) -> Optional[Dict[str, Any]]:
        row = self.db.one(f"SELECT {self._EV_COLS}{', data' if with_data else ''} FROM evidence WHERE tenant_id = ? AND id = ?", (self.tid, evidence_id))
        if row and with_data:
            row["data"] = self.vault.decrypt(self.tid, "evidence.data", bytes(row["data"]), as_bytes=True)         # PostgreSQL returns a memoryview
        return row

    def delete_evidence(self, evidence_id: str, actor: str) -> bool:
        row = self.get_evidence(evidence_id, with_data=False)
        if row is None:
            return False
        self.db.execute("DELETE FROM evidence WHERE tenant_id = ? AND id = ?", (self.tid, evidence_id))
        self.audit(actor, "evidence.delete", f"{row['invoice_id']} {row['kind']} {row['filename']} sha256={row['sha256'][:16]}")
        return True

    def audit_verify(self, anchor: Optional[Tuple[int, str]] = None) -> Dict[str, Any]:
        return auditchain.verify(self.db.query("SELECT * FROM audit_log WHERE tenant_id = ?", (self.tid,)), anchor)

    def audit_entries(self) -> List[Dict[str, Any]]:
        return self.db.query("SELECT * FROM audit_log WHERE tenant_id = ? ORDER BY at", (self.tid,))
