"""Versioned database migrations (F-052).

Every change to a customer database is a numbered migration recorded in ``schema_migrations``; the runner applies the ones not yet recorded, in order,
under the database's schema lock, so any number of servers starting at once (a rolling deploy) apply each exactly once. The rule for zero downtime
is expand then contract: a release only ADDS (tables, nullable columns, indexes) and old code keeps working; removing anything happens in a later
release, after no running code reads it. Migrations here must therefore be additive and idempotent (safe to re-run if a crash left one half done).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List

from .store import MIGRATIONS as COLUMNS, now_iso


@dataclass(frozen=True)
class Migration:
    id: int
    name: str
    up: Callable[[Any], None]


def _add_columns(db) -> None:
    for table, column, ddl in COLUMNS:
        db.add_column_if_missing(table, column, ddl)


def _audit_seq_index(db) -> None:
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_audit_seq ON audit_log (tenant_id, seq)")      # NULL seq (rows from before the chain) never collide


# Append new migrations at the END with the next number. Never edit or renumber one that has shipped.
MIGRATIONS: List[Migration] = [
    Migration(1, "columns added since the first release", _add_columns),
    Migration(2, "unique audit sequence index", _audit_seq_index),
]

_TABLE = "CREATE TABLE IF NOT EXISTS schema_migrations (id INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"


def applied(db) -> List[Dict[str, Any]]:
    db.execute(_TABLE)
    return db.query("SELECT id, name, applied_at FROM schema_migrations ORDER BY id")


def pending(db) -> List[Migration]:
    done = {r["id"] for r in applied(db)}
    return [m for m in MIGRATIONS if m.id not in done]


def apply(db) -> List[int]:
    """Apply what is missing. Call inside ``db.schema_lock()``. Returns the ids applied by this call."""
    ran: List[int] = []
    for m in pending(db):
        m.up(db)
        if db.insert_unique("INSERT INTO schema_migrations (id, name, applied_at) VALUES (?,?,?)", (m.id, m.name, now_iso())):
            ran.append(m.id)
    _add_columns(db)                                 # cheap self-heal: a column dropped or restored from an old backup is added back even though the ledger says applied
    return ran


def status(db) -> Dict[str, Any]:
    return {"applied": applied(db), "pending": [{"id": m.id, "name": m.name} for m in pending(db)], "latest": MIGRATIONS[-1].id}
