"""The control plane (API-key hashes, tenant list, message index, scan leads) in a database of its own: SQLite file or PostgreSQL schema."""
import os
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from dueclock.core import cli
from dueclock.core.api import create_core_app
from dueclock.core.store import ControlPlane, Database, db_check, migrate_control, split_schema_param

PG = os.environ.get("DUECLOCK_TEST_PG_URL")
UTC = timezone.utc


def mk(cp, name, tmp_path):
    """Create a tenant on an explicit local SQLite file (these tests are about the control database, not the customer data)."""
    return cp.create_tenant(name, "sqlite:///" + str(tmp_path / "cust" / (uuid.uuid4().hex + ".db")))


@pytest.fixture(params=["sqlite"] + (["pg"] if PG else []))
def ctl_url(request, tmp_path):
    if request.param == "sqlite":
        yield "sqlite:///" + str(tmp_path / "elsewhere" / "control.db")
        return
    schema = "dc_ct_" + uuid.uuid4().hex[:8]
    yield PG + ("&" if "?" in PG else "?") + "schema=" + schema
    import psycopg2
    c = psycopg2.connect(split_schema_param(PG)[0])
    c.autocommit = True
    c.cursor().execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
    c.close()


def test_tenants_and_keys_live_in_the_control_database(tmp_path, ctl_url):
    cp = ControlPlane(str(tmp_path / "d1"), ctl_url)
    tid, key = mk(cp, "Alpha", tmp_path)
    assert cp.authenticate(key).tenant_id == tid and cp.authenticate("dc_wrong") is None
    assert not os.path.exists(tmp_path / "d1" / "control.db")                      # nothing is written to the local data directory's control file
    row = cp.db.one("SELECT key_hash FROM tenants WHERE id = ?", (tid,))
    assert key not in row["key_hash"] and len(row["key_hash"]) >= 32               # only a hash is stored
    new = cp.rotate_key(tid)
    assert cp.authenticate(key) is None and cp.authenticate(new).tenant_id == tid
    cp.deactivate(tid)
    assert cp.authenticate(new) is None


def test_survives_losing_the_app_servers_disk(tmp_path, ctl_url):
    """A new server with an EMPTY data directory sees the same customers and keys: nothing that matters is on local disk."""
    tid, key = mk(ControlPlane(str(tmp_path / "server1"), ctl_url), "Alpha", tmp_path)
    fresh = ControlPlane(str(tmp_path / "server2_empty_disk"), ctl_url)
    assert fresh.authenticate(key).tenant_id == tid and [t["id"] for t in fresh.list_tenants()] == [tid]


def test_two_app_servers_share_one_control_database(tmp_path, ctl_url):
    a, b = ControlPlane(str(tmp_path / "a"), ctl_url), ControlPlane(str(tmp_path / "b"), ctl_url)
    tid, key = mk(a, "Alpha", tmp_path)
    assert b.authenticate(key).tenant_id == tid                                    # created on A, usable on B immediately
    b.deactivate(tid)
    assert a.authenticate(key) is None                                             # and revoked everywhere at once


def test_message_index_upsert_and_scans(tmp_path, ctl_url):
    cp = ControlPlane(str(tmp_path), ctl_url)
    cp.index_message("wamid.1", "t1")
    cp.index_message("wamid.1", "t2")                                              # re-index moves it, never duplicates or fails
    assert cp.tenant_for_message("wamid.1") == "t2" and cp.tenant_for_message("nope") is None
    cp.db.execute("INSERT INTO scan_leads (id, email, consent_at, scan_id, ip_hash) VALUES (?,?,?,?,?)", ("l1", "a@b.test", "2027-01-01", "s1", "h"))
    assert cp.db.one("SELECT COUNT(*) AS n FROM scan_leads")["n"] == 1


def test_postgres_control_database_must_not_use_the_public_schema(tmp_path):
    with pytest.raises(ValueError, match="its own schema"):
        ControlPlane(str(tmp_path), "postgresql://u@localhost:1/postgres")
    with pytest.raises(ValueError, match="its own schema"):
        ControlPlane(str(tmp_path), "postgresql://u@localhost:1/postgres?sslmode=require")


def test_environment_variable_selects_the_control_database(tmp_path, monkeypatch, ctl_url):
    monkeypatch.setenv("DUECLOCK_CONTROL_DB_URL", ctl_url)
    tid, key = mk(ControlPlane(str(tmp_path / "x")), "Alpha", tmp_path)
    monkeypatch.delenv("DUECLOCK_CONTROL_DB_URL")
    assert ControlPlane(str(tmp_path / "y"), ctl_url).authenticate(key).tenant_id == tid


def test_whole_app_runs_on_a_separate_control_database(tmp_path, ctl_url):
    now = datetime(2027, 1, 11, 5, 0, tzinfo=UTC)
    app = create_core_app(str(tmp_path / "d"), control_db_url=ctl_url, now_fn=lambda: now, today_fn=lambda: now.date(), public_base_url="http://b.test")
    c = TestClient(app, follow_redirects=False)
    tid, key = mk(app.state.control, "Alpha", tmp_path)
    h = {"X-API-Key": key}
    r = c.post("/v1/connector/sync", json={"connector_version": "0.1", "records": [dict(guid="g1", invoice_number="INV/1", invoice_date="2027-01-01", buyer_name="Zenith", amount=1000, pending_amount=1000)]}, headers=h)
    assert r.status_code == 200 and c.get("/v1/invoices", headers=h).json()["count"] == 1
    assert c.get("/v1/invoices", headers={"X-API-Key": "dc_bad"}).status_code == 401


def test_migrate_a_local_control_db_into_the_new_one(tmp_path, ctl_url):
    old = ControlPlane(str(tmp_path / "old"), "sqlite:///" + str(tmp_path / "old" / "control.db"))      # the original SQLite control.db
    tid, key = mk(old, "Alpha", tmp_path)
    old.index_message("wamid.9", tid)
    old.db.execute("INSERT INTO scan_leads (id, email, consent_at, scan_id, ip_hash) VALUES (?,?,?,?,?)", ("l1", "a@b.test", "2027-01-01", "s1", "h"))
    counts = migrate_control(str(tmp_path / "old" / "control.db"), ctl_url)
    assert counts == {"tenants": 1, "api_keys": 0, "users": 0, "advisers": 0, "adviser_grants": 0, "message_index": 1, "scans": 0, "scan_leads": 1}
    assert migrate_control(str(tmp_path / "old" / "control.db"), ctl_url) == {"tenants": 0, "api_keys": 0, "users": 0, "advisers": 0, "adviser_grants": 0, "message_index": 0, "scans": 0, "scan_leads": 0}      # repeatable
    new = ControlPlane(str(tmp_path / "new"), ctl_url)
    assert new.authenticate(key).tenant_id == tid and new.tenant_for_message("wamid.9") == tid         # the customer's existing key keeps working


def test_db_check_control_and_cli(tmp_path, ctl_url, monkeypatch, capsys):
    res = db_check(ctl_url, control=True)
    assert res["ok"] and res["database"] == "control" and res["tables"] == 11
    if res["kind"] == "pg":
        assert res["tables_without_rls"] == [] and res["roles_with_table_access"] == [] and res["tables_found"] == 11
    monkeypatch.setenv("DUECLOCK_CONTROL_DB_URL", ctl_url)
    monkeypatch.setattr("sys.argv", ["dueclock-core", "db-check", "--control"])
    with pytest.raises(SystemExit) as e:
        cli.main()
    assert e.value.code == 0 and '"database": "control"' in capsys.readouterr().out


@pytest.mark.skipif(not PG, reason="PostgreSQL only")
def test_public_rest_roles_cannot_read_the_key_hashes(ctl_url):
    import psycopg2
    if not ctl_url.startswith("postgres"):
        pytest.skip("sqlite variant")
    clean, schema = split_schema_param(ctl_url)
    db = Database(ctl_url)
    from dueclock.core.store import CONTROL_SCHEMA
    with db.schema_lock():
        db.init(CONTROL_SCHEMA)
        db.lock_down()
    c = psycopg2.connect(clean)
    c.autocommit = True
    cur = c.cursor()
    cur.execute("DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN; END IF; END $$")
    cur.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO anon; GRANT SELECT ON "{schema}".tenants TO anon')        # a later careless grant...
    db2 = Database(ctl_url)
    with db2.schema_lock():
        db2.lock_down()                                                                                        # ...is revoked again the next time the app starts
    cur.execute(f"SELECT has_table_privilege('anon', '\"{schema}\".tenants', 'SELECT')")
    assert cur.fetchone() == (False,)
    c.close()


def test_a_hosted_control_database_refuses_to_put_customer_data_on_local_disk(tmp_path, ctl_url, monkeypatch):
    monkeypatch.delenv("DUECLOCK_TENANT_DB_URL", raising=False)
    cp = ControlPlane(str(tmp_path), ctl_url)
    real_create = getattr(ControlPlane, "_create_tenant_unpatched", ControlPlane.create_tenant)         # the test harness otherwise supplies a database
    if cp.db.kind == "pg":
        with pytest.raises(ValueError, match="no customer database given"):
            real_create(cp, "Oops")
        assert cp.list_tenants() == []                                       # nothing half-created
        monkeypatch.setenv("DUECLOCK_TENANT_DB_URL", "sqlite:///" + str(tmp_path / "x.db"))
        assert real_create(cp, "Fine")                                       # the environment variable is honoured
    else:
        assert cp.create_tenant("Local")                                     # SQLite control database: local files remain the default


@pytest.mark.skipif(not PG, reason="needs PostgreSQL (DUECLOCK_TEST_PG_URL)")
def test_a_dropped_postgres_connection_is_replaced_outside_transactions_and_not_inside_them():
    """Hosted databases restart and poolers time out idle connections: the app must recover on its own instead of failing until the process is restarted."""
    from dueclock.core.store import Database
    db, admin = Database(PG), Database(PG)
    pid = db.one("SELECT pg_backend_pid() AS p")["p"]
    admin.query("SELECT pg_terminate_backend(%s)" % pid)
    assert db.one("SELECT 1 AS n")["n"] == 1                                   # a read after the drop reconnects and succeeds
    db.execute("CREATE TEMP TABLE IF NOT EXISTS dc_t (n INTEGER)")
    pid2 = db.one("SELECT pg_backend_pid() AS p")["p"]
    assert pid2 != pid
    admin.query("SELECT pg_terminate_backend(%s)" % pid2)
    assert db.execute("SELECT 1") is not None                                  # a write-type statement reconnects too (nothing was committed before the drop)
    pid3 = db.one("SELECT pg_backend_pid() AS p")["p"]
    admin.query("SELECT pg_terminate_backend(%s)" % pid3)
    assert db.insert_unique("CREATE TEMP TABLE IF NOT EXISTS dc_u (id TEXT PRIMARY KEY)") in (True, False)
    pid4 = db.one("SELECT pg_backend_pid() AS p")["p"]
    with pytest.raises(Exception):
        with db.transaction():
            db.query("SELECT 1")
            admin.query("SELECT pg_terminate_backend(%s)" % pid4)
            db.query("SELECT 1")                                               # inside a transaction a lost connection is an error, never a silent restart
    assert db.one("SELECT 1 AS n")["n"] == 1                                   # and the next use recovers
    db.conn.close()
    assert db.one("SELECT 2 AS n")["n"] == 2                                   # a connection psycopg2 already knows is closed is replaced before use


def test_customers_in_one_postgres_database_share_a_few_connections_and_idle_ones_can_be_closed(tmp_path, monkeypatch):
    """1,000 customers must not open 1,000 PostgreSQL connections. Uses a stand-in Database so it needs no server."""
    from dueclock.core import store as S
    made, closed = [], []

    class FakeDB:
        kind = "pg"

        def __init__(self, url):
            made.append(url)
            self.url = url

        def close_idle(self):
            closed.append(self.url)
            return True
    monkeypatch.setattr(S, "Database", FakeDB)
    monkeypatch.setattr(S, "TenantStore", lambda db, tid, **kw: (db, tid))
    cp = S.ControlPlane.__new__(S.ControlPlane)
    import threading
    from collections import OrderedDict
    cp._stores, cp._dbs, cp._lock = {}, OrderedDict(), threading.Lock()
    cp.data_dir = str(tmp_path)
    ctx = lambda i, url: S.TenantContext(tenant_id=f"t{i}", name="n", db_url=url) if hasattr(S, "TenantContext") else None
    stores = [cp.store_for(ctx(i, "postgresql://u@h/db?schema=shared")) for i in range(200)]
    assert len(made) == 4 and len({id(db) for db, _ in stores}) == 4                                  # 200 customers, 4 connections
    assert cp.store_for(ctx(7, "postgresql://u@h/db?schema=shared")) is cp._stores["t7"]
    monkeypatch.setenv("DUECLOCK_DB_CONNECTIONS_PER_URL", "2")
    made.clear()
    cp._stores.clear(); cp._dbs.clear()
    for i in range(50):
        cp.store_for(ctx(i, "postgresql://u@h/other"))
    assert len(made) == 2
    cp._stores.clear(); cp._dbs.clear(); made.clear()
    monkeypatch.setenv("DUECLOCK_MAX_OPEN_DBS", "3")
    for i in range(6):
        cp.store_for(ctx(i, f"postgresql://u@h/db{i}"))                                               # separate databases: more than 3 open, the oldest are asked to close
    assert len(made) == 6 and closed and closed[0] == "postgresql://u@h/db0"
    cp._stores.clear(); cp._dbs.clear(); made.clear()
    cp.store_for(ctx(1, "sqlite:///" + str(tmp_path / "a.db")))
    cp.store_for(ctx(2, "sqlite:///" + str(tmp_path / "b.db")))
    assert len(made) == 2 and len(cp._dbs) == 2                                                        # SQLite files are tracked for eviction but never shared


@pytest.mark.skipif(bool(PG or os.environ.get("DUECLOCK_TENANT_DB_URL") or os.environ.get("DUECLOCK_CONTROL_DB_URL")), reason="SQLite customers only")
def test_idle_sqlite_connections_are_closed_beyond_the_limit_and_reopen_on_use(tmp_path, monkeypatch):
    """Without a cap every customer's SQLite file stays open: a process runs out of file handles near 1,000 customers."""
    from dueclock.core.store import ControlPlane
    monkeypatch.setenv("DUECLOCK_MAX_OPEN_DBS", "5")
    cp = ControlPlane(str(tmp_path))
    keys = []
    for i in range(20):
        tid, key = cp.create_tenant(f"Customer {i}")
        keys.append(key)
    stores = [cp.store_for(cp.authenticate(k)) for k in keys]
    open_now = lambda: sum(1 for st in stores if st.db.conn is not None)
    assert open_now() <= 6 and open_now() >= 1                                                         # evicted down to the cap (the newest are open)
    assert [st.db.one("SELECT COUNT(*) AS n FROM buyers WHERE tenant_id = ?", (st.tid,))["n"] for st in stores] == [0] * 20   # every store still works: closed ones reopen on use
    mem = ControlPlane.__new__(ControlPlane)
    from dueclock.core.store import Database
    m = Database("sqlite:///:memory:")
    m.execute("CREATE TABLE t (n INTEGER)")
    m.execute("INSERT INTO t VALUES (1)")
    assert m.close_idle() is False and m.one("SELECT n FROM t")["n"] == 1                              # an in-memory database is never closed: it would lose its data


@pytest.mark.skipif(not PG, reason="needs PostgreSQL (DUECLOCK_TEST_PG_URL)")
def test_a_runaway_postgres_query_is_cancelled_and_the_connection_stays_usable(monkeypatch):
    """Connections are shared between customers now: one slow query must not hold everyone's connection for minutes."""
    import time
    import psycopg2
    from dueclock.core.store import Database
    monkeypatch.setenv("DUECLOCK_DB_STATEMENT_TIMEOUT_MS", "400")
    db = Database(PG)
    t = time.time()
    with pytest.raises(psycopg2.errors.QueryCanceled):
        db.query("SELECT pg_sleep(5)")
    assert time.time() - t < 3
    assert db.one("SELECT 1 AS n")["n"] == 1                                    # rolled back: the connection works again
    with pytest.raises(psycopg2.errors.QueryCanceled):
        with db.transaction():
            db.query("SELECT 1")
            db.query("SELECT pg_sleep(5)")                                     # inside a transaction the same limit applies
    assert db.one("SELECT 2 AS n")["n"] == 2
    monkeypatch.setenv("DUECLOCK_DB_STATEMENT_TIMEOUT_MS", "0")
    assert Database(PG).one("SELECT pg_sleep(0.6), 3 AS n")["n"] == 3           # 0 switches the limit off


@pytest.mark.skipif(bool(PG or os.environ.get("DUECLOCK_TENANT_DB_URL") or os.environ.get("DUECLOCK_CONTROL_DB_URL")), reason="SQLite only")
def test_sqlite_waits_thirty_seconds_for_another_writers_lock_by_default(tmp_path, monkeypatch):
    """The default of 5 s made servers starting together fail with 'database is locked' on a slow machine (seen in CI)."""
    from dueclock.core.store import Database
    monkeypatch.delenv("DUECLOCK_SQLITE_BUSY_SECONDS", raising=False)
    assert Database("sqlite:///" + str(tmp_path / "a.db")).conn.execute("PRAGMA busy_timeout").fetchone()[0] == 30000
    monkeypatch.setenv("DUECLOCK_SQLITE_BUSY_SECONDS", "2")
    assert Database("sqlite:///" + str(tmp_path / "b.db")).conn.execute("PRAGMA busy_timeout").fetchone()[0] == 2000
