"""The audit trail, old databases and the full export: what has to stay true as the schema and the code grow (backlog batch 3)."""
import re
import sqlite3
from pathlib import Path

from dueclock.core import export_all as EX
from dueclock.core.store import MIGRATIONS
from tests.core.test_reminders import Env, rec

ROOT = Path(__file__).resolve().parents[2]
ACTION = re.compile(r'''\.audit\([^,()]+(?:\([^()]*\))?[^,()]*, *f?"([a-z_]+(?:\.[a-z_]*)*)''')


def _actions():
    return {m for p in (ROOT / "dueclock" / "core").glob("*.py") for m in ACTION.findall(p.read_text())}


def test_every_audit_action_is_listed_in_the_runbook():
    text = (ROOT / "docs" / "Operations_Runbook.md").read_text()
    found = _actions()
    assert len(found) > 60                                                  # the pattern still finds the calls
    assert sorted(a for a in found if f"`{a}`" not in text) == []


def test_the_audit_chain_verifies_after_ordinary_work_and_breaks_when_edited(tmp_path):
    e = Env(tmp_path)
    iid = e.invoices()["INV/1"]["id"]
    e.c.post(f"/v1/invoices/{iid}/link", headers=e.h)
    e.c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "tds", "date": "2027-01-05", "amount": 10.0}, headers=e.h)
    e.run()
    assert e.store.audit_verify()["ok"]
    assert e.store.db.execute("UPDATE audit_log SET detail = ? WHERE tenant_id = ? AND seq = 1", ("edited", e.store.tid)) == 1
    assert not e.store.audit_verify()["ok"]


def test_a_database_from_the_first_release_opens_and_keeps_its_rows(tmp_path):
    e = Env(tmp_path, records=[rec(1), rec(2)])
    before = sorted(e.invoices())
    dropped = 0
    for p in (tmp_path / "tenants").glob("*.db"):
        c = sqlite3.connect(str(p))
        for table, column, _ in MIGRATIONS:
            if column not in [r[1] for r in c.execute(f"PRAGMA table_info({table})")]:
                continue
            for name, sql in c.execute("SELECT name, sql FROM sqlite_master WHERE type='index' AND tbl_name=?", (table,)).fetchall():
                if sql and re.search(rf"\b{column}\b", sql):
                    c.execute(f"DROP INDEX {name}")
            c.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
            dropped += 1
        c.execute("DELETE FROM schema_migrations")
        c.commit()
        c.close()
    assert dropped > 5
    again = Env.__new__(Env)
    from fastapi.testclient import TestClient
    from dueclock.core.api import create_core_app
    again.app = create_core_app(str(tmp_path), today_fn=lambda: e.now.date(), now_fn=lambda: e.now)
    again.c, again.h = TestClient(again.app), e.h
    assert sorted(again.invoices()) == before
    for p in (tmp_path / "tenants").glob("*.db"):
        c = sqlite3.connect(str(p))
        assert all(column in [r[1] for r in c.execute(f"PRAGMA table_info({table})")] for table, column, _ in MIGRATIONS)
        c.close()


EXPORTED = {"invoices", "buyers", "adjustments", "bank_credits", "buyer_events", "audit_log"}
NOT_EXPORTED = {                                  # every other table, and why it is not in the zip; a new table must be put in one of the two lists
    "evidence": "files: per-invoice evidence bundle", "reminder_events": "named in the README", "terms_offers": "named in the README", "tenant_settings": "named in the README",
    "suppliers": "named in the README as settings", "consent_ledger": "per buyer in the privacy access export", "privacy_requests": "privacy register export",
    "matches": "derived from bank_credits and adjustments", "payer_aliases": "matching memory", "buyer_links": "credentials", "terms_otps": "credentials", "owner_bot": "credentials",
    "webhook_endpoints": "holds secrets", "webhook_outbox": "delivery queue", "sync_runs": "operational log", "extractions": "working copy of an uploaded document",
    "snapshots": "derived figures", "tally_batches": "what was written back to Tally, which Tally holds", "tally_batch_rows": "same", "approvals": "workflow state",
    "anomalies": "derived checks", "leases": "server locks", "idempotency": "request cache", "message_index": "delivery receipts routing",
    "scans": "anonymous public scans", "scan_leads": "the operator's, not the business's", "users": "sign-ins", "advisers": "the adviser's own account",
    "adviser_grants": "access control", "tenants": "the operator's registry", "api_keys": "credentials", "schema_migrations": "schema bookkeeping",
}


def test_every_table_is_either_in_the_full_export_or_has_a_stated_reason(tmp_path):
    Env(tmp_path)
    tables = set()
    for p in [tmp_path / "control.db", *(tmp_path / "tenants").glob("*.db")]:
        c = sqlite3.connect(str(p))
        tables |= {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        c.close()
    assert sorted(tables - EXPORTED - set(NOT_EXPORTED)) == []
    assert EXPORTED == {f.replace(".csv", "") for f in EX.FILES}
