import threading

import pytest
from fastapi.testclient import TestClient

from dueclock.core import flags as FL, migrations as MG
from dueclock.core.api import create_core_app
from dueclock.core.store import ControlPlane, Database, TenantStore, now_iso


def test_migrations_are_recorded_once_and_rerunning_is_a_no_op(tmp_path):
    db = Database("sqlite:///" + str(tmp_path / "t.db"))
    s = TenantStore(db, "t1")
    got = MG.applied(db)
    assert [r["id"] for r in got] == [m.id for m in MG.MIGRATIONS] and MG.status(db)["pending"] == []
    TenantStore(db, "t1")
    assert len(MG.applied(db)) == len(MG.MIGRATIONS)
    assert MG.apply(db) == [] and s.db.one("SELECT COUNT(*) AS n FROM schema_migrations")["n"] == len(MG.MIGRATIONS)


def test_a_new_migration_is_pending_then_applied_exactly_once(tmp_path, monkeypatch):
    db = Database("sqlite:///" + str(tmp_path / "t.db"))
    TenantStore(db, "t1")
    calls = []
    extra = MG.Migration(len(MG.MIGRATIONS) + 1, "test: add a nullable column", lambda d: (calls.append(1), d.add_column_if_missing("buyers", "nickname", "TEXT")))
    monkeypatch.setattr(MG, "MIGRATIONS", MG.MIGRATIONS + [extra])
    assert [m.id for m in MG.pending(db)] == [extra.id] and MG.status(db)["latest"] == extra.id
    assert MG.apply(db) == [extra.id] and MG.apply(db) == [] and len(calls) == 1
    db.execute("INSERT INTO buyers (id, tenant_id, name, name_key, nickname, has_written_agreement, created_at) VALUES ('b','t1','X','x','nick',0,?)", (now_iso(),))
    assert db.one("SELECT nickname FROM buyers WHERE id = 'b'")["nickname"] == "nick"


def test_many_servers_starting_at_once_while_writes_continue(tmp_path):
    path = "sqlite:///" + str(tmp_path / "t.db")
    first = TenantStore(Database(path), "t1")
    errors, stop = [], threading.Event()

    def writer():
        i = 0
        while not stop.is_set():
            try:
                first.upsert_buyer(f"Buyer {i}")
                i += 1
            except Exception as e:                                       # noqa: BLE001
                errors.append(repr(e))
                return

    def starter():
        try:
            TenantStore(Database(path), "t1")
        except Exception as e:                                           # noqa: BLE001
            errors.append(repr(e))

    w = threading.Thread(target=writer)
    w.start()
    ts = [threading.Thread(target=starter) for _ in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    stop.set(); w.join()
    assert errors == [] and len(MG.applied(first.db)) == len(MG.MIGRATIONS)
    assert first.db.one("SELECT COUNT(*) AS n FROM buyers WHERE tenant_id = 't1'")["n"] > 0


def test_flag_precedence_and_staged_rollout():
    reg = {"f": FL.Flag(False, "x"), "canary": FL.Flag(False, "y", rollout_pct=20), "on": FL.Flag(True, "z")}
    r = lambda name, ov=None, env=None, t="tenant1": FL.resolve(t, name, ov, env or {}, reg)
    assert r("f") == (False, "default") and r("on") == (True, "default")
    assert r("f", env={"DUECLOCK_FLAGS": "f=on"}) == (True, "environment") and r("f", "off", {"DUECLOCK_FLAGS": "f=on"}) == (False, "tenant override")
    assert r("on", env={"DUECLOCK_FLAGS": "other=off, on=off"})[0] is False and r("f", env={"DUECLOCK_FLAGS": "f=maybe"}) == (False, "default")
    with pytest.raises(KeyError):
        FL.resolve("t", "nope", None, {}, reg)
    tenants = [f"tenant{i}" for i in range(1000)]
    on20 = {t for t in tenants if r("canary", t=t)[0]}
    assert 140 < len(on20) < 260 and on20 == {t for t in tenants if r("canary", t=t)[0]}                    # about 20%, and stable
    reg["canary"] = FL.Flag(False, "y", rollout_pct=50)
    assert on20 <= {t for t in tenants if r("canary", t=t)[0]}                                              # growing the percentage never removes anyone
    reg["canary"] = FL.Flag(False, "y", rollout_pct=0)
    assert not any(r("canary", t=t)[0] for t in tenants)
    reg["canary"] = FL.Flag(False, "y", rollout_pct=100)
    assert all(r("canary", t=t)[0] for t in tenants)


def test_flags_gate_features_and_the_api_reports_why(tmp_path):
    app = create_core_app(str(tmp_path))
    c = TestClient(app)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    rep = c.get("/v1/flags", headers=h).json()["flags"]
    assert {f["flag"] for f in rep} == set(FL.FLAGS) and all(f["on"] and f["because"] == "default" for f in rep) and c.get("/v1/flags").status_code == 401
    assert c.get("/v1/reminders/optimiser", headers=h).status_code == 200
    r = c.put("/v1/flags/send_time_optimiser?state=off", headers=h).json()["flags"]
    assert next(f for f in r if f["flag"] == "send_time_optimiser") == {"flag": "send_time_optimiser", "on": False, "because": "tenant override", "description": FL.FLAGS["send_time_optimiser"].description}
    assert c.get("/v1/reminders/optimiser", headers=h).status_code == 404
    c.put("/v1/flags/webhooks?state=off", headers=h)
    assert c.post("/v1/webhook-endpoints", json={"url": "https://x.example.com/h"}, headers=h).status_code == 404
    c.put("/v1/flags/filing_pack?state=off", headers=h)
    assert c.get("/v1/buyers/anything/filing-pack", headers=h).status_code == 404
    c.put("/v1/flags/send_time_optimiser?state=default", headers=h)
    assert c.get("/v1/reminders/optimiser", headers=h).status_code == 200
    assert c.put("/v1/flags/nope?state=on", headers=h).status_code == 404 and c.put("/v1/flags/webhooks?state=maybe", headers=h).status_code == 422
    m = c.get("/v1/migrations", headers=h).json()
    assert m["pending"] == [] and m["latest"] == len(m["applied"])


def test_env_flag_turns_a_feature_off_for_everyone(tmp_path, monkeypatch):
    monkeypatch.setenv("DUECLOCK_FLAGS", "filing_pack=off")
    app = create_core_app(str(tmp_path))
    _, key = app.state.control.create_tenant("Acme")
    st = app.state.control.store_for(app.state.control.authenticate(key))
    assert st.flag("filing_pack") is False and st.flag("webhooks") is True


def test_every_self_heal_column_can_be_added_to_a_database_from_an_earlier_release(tmp_path):
    """Drop each late-added column to imitate an old customer database, then let the migration put it back: a bad DDL string would only ever bite on upgrade."""
    import sqlite3
    from dueclock.core.store import MIGRATIONS as COLUMNS
    assert sqlite3.sqlite_version_info >= (3, 35), "needs ALTER TABLE DROP COLUMN"
    db = Database("sqlite:///" + str(tmp_path / "old.db"))
    TenantStore(db, "t1")
    cols = lambda t: {r["name"] for r in db.query(f"PRAGMA table_info({t})")}
    db.execute("DROP INDEX IF EXISTS ux_audit_seq")                                          # an index on a dropped column blocks the drop; migration 2 recreates it
    assert COLUMNS and all(c in cols(t) for t, c, _ in COLUMNS)                              # a new database already has them
    for table, column, _ in COLUMNS:
        db.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    assert not any(c in cols(t) for t, c, _ in COLUMNS)
    db.execute("DELETE FROM schema_migrations")
    assert [m.id for m in MG.pending(db)] == [m.id for m in MG.MIGRATIONS] and MG.apply(db) == [m.id for m in MG.MIGRATIONS]
    missing = [(t, c) for t, c, _ in COLUMNS if c not in cols(t)]
    assert missing == []
    TenantStore(db, "t1").list_invoices()                                                     # the store works on the healed database
    assert MG.apply(db) == []
