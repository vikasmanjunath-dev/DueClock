"""Every table that holds tenant data must be reachable by an index that starts with tenant_id, so no page needs a full scan as a business grows."""
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from dueclock.core.api import create_core_app
from dueclock.core.store import TENANT_SCHEMA, TenantStore


def test_tenant_tables_are_indexed_on_tenant_id(tmp_path):
    app = create_core_app(str(tmp_path))
    with TestClient(app):
        _, key = app.state.control.create_tenant("Precision")
        store = app.state.control.store_for(app.state.control.authenticate(key))
    assert isinstance(store, TenantStore)
    unindexed, tables = [], 0
    for table, columns, leading in (_postgres_tables(store) if store.db.kind != "sqlite" else _sqlite_tables(tmp_path)):
        if "tenant_id" not in columns or table in ("owner_bot", "message_index"):
            continue
        tables += 1
        if "tenant_id" not in leading:
            unindexed.append(table)
    assert tables > 15 and not unindexed, unindexed


def _sqlite_tables(data_dir):
    """(table, its columns, the first column of each index)"""
    for db in Path(data_dir).rglob("*.db"):
        con = sqlite3.connect(db)
        for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            columns = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
            yield table, columns, {next(iter(con.execute(f"PRAGMA index_info({i[1]})")))[2] for i in con.execute(f"PRAGMA index_list({table})")}
        con.close()


def _postgres_tables(store):
    for row in store.db.query("SELECT table_name AS t FROM information_schema.tables WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'"):
        table = row["t"]
        columns = [r["c"] for r in store.db.query("SELECT column_name AS c FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = ?", (table,))]
        indexes = store.db.query("SELECT indexdef AS d FROM pg_indexes WHERE schemaname = current_schema() AND tablename = ?", (table,))
        yield table, columns, {i["d"].split("(", 1)[1].split(",")[0].strip(" )") for i in indexes}


def test_index_statements_are_repeatable():
    con = sqlite3.connect(":memory:")
    for _ in range(2):
        for stmt in TENANT_SCHEMA:
            con.execute(stmt)
