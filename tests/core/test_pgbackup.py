import os
import shutil
import uuid

import pytest

from dueclock.core import pgbackup as PB
from dueclock.core.backup import BackupError
from dueclock.core.vault import Vault, generate_key

PG = os.environ.get("DUECLOCK_TEST_PG_URL")
needs_pg = pytest.mark.skipif(not PG or not shutil.which("pg_dump"), reason="needs PostgreSQL and its client tools (DUECLOCK_TEST_PG_URL, pg_dump)")
K1, K2 = generate_key("k1"), generate_key("k2")


def vault(k=K1):
    return Vault.from_env({"DUECLOCK_MASTER_KEYS": k})


def _db_url(name):
    from urllib.parse import urlparse, urlunparse
    return urlunparse(urlparse(PG)._replace(path="/" + name, query=""))


@pytest.fixture
def two_databases():
    import psycopg2
    src, dst = "dcbk_" + uuid.uuid4().hex[:10], "dcbk_" + uuid.uuid4().hex[:10]
    admin = psycopg2.connect(PG)
    admin.autocommit = True
    for n in (src, dst):
        admin.cursor().execute(f'CREATE DATABASE "{n}"')
    yield _db_url(src), _db_url(dst)
    for n in (src, dst):
        admin.cursor().execute(f'DROP DATABASE IF EXISTS "{n}" WITH (FORCE)')
    admin.close()


def _fill(url, rows=3000, noisy=False):
    from dueclock.core.store import Database
    db = Database(url)
    db.execute("CREATE TABLE buyers (id INTEGER PRIMARY KEY, name TEXT, note TEXT)")
    db.execute("INSERT INTO buyers SELECT g, 'Buyer ' || g, %s FROM generate_series(1, %d) g" % ("repeat(md5(random()::text || g::text), 8)" if noisy else "repeat('x', 400)", rows))       # a few hundred KB: more than one frame is not needed, tampering still is
    return db


@needs_pg
def test_round_trip_into_an_empty_database_and_every_kind_of_damage_is_refused(tmp_path, two_databases):
    from dueclock.core.store import Database
    src, dst = two_databases
    _fill(src)
    out = str(tmp_path / "b.dcpg")
    m = PB.create(src, out, vault())
    assert m["frames"] >= 1 and m["bytes"] > 1000 and oct(os.stat(out).st_mode)[-3:] == "600" and PB.verify(out, vault())["sha256"] == m["sha256"]
    assert b"Buyer 1" not in open(out, "rb").read()                                              # sealed: no readable data in the file
    with pytest.raises(BackupError, match="cannot decrypt"):
        PB.verify(out, vault(K2))                                                                # wrong master key
    raw = open(out, "rb").read()
    for name, bad in (("cut", raw[:-40]), ("flipped", raw[:200] + bytes([raw[200] ^ 1]) + raw[201:]), ("junk", b"hello")):
        p = str(tmp_path / name)
        open(p, "wb").write(bad)
        with pytest.raises(BackupError):
            PB.verify(p, vault())
    p = str(tmp_path / "extra")
    open(p, "wb").write(raw + b"\x00\x00\x00")
    with pytest.raises(BackupError):
        PB.verify(p, vault())
    PB.restore(out, dst, vault())
    assert Database(dst).one("SELECT COUNT(*) AS n FROM buyers")["n"] == 3000
    with pytest.raises(BackupError, match="already holds tables"):
        PB.restore(out, dst, vault())                                                            # never over live data
    with pytest.raises(BackupError, match="no master key"):
        PB.create(src, str(tmp_path / "x"), Vault.from_env({}))
    assert not os.path.exists(str(tmp_path / "x")) and not os.path.exists(out + ".part")


@needs_pg
def test_several_frames_are_chained_and_cannot_be_reordered(tmp_path, two_databases, monkeypatch):
    src, dst = two_databases
    _fill(src, 20000, noisy=True)
    monkeypatch.setattr(PB, "FRAME", 64 * 1024)                                                  # force many frames
    out = str(tmp_path / "b.dcpg")
    m = PB.create(src, out, vault())
    assert m["frames"] > 3
    import struct
    raw = open(out, "rb").read()
    pos, frames = len(PB.MAGIC), []
    while pos < len(raw):
        (n,) = struct.unpack(">I", raw[pos:pos + 4])
        frames.append(raw[pos:pos + 4 + n])
        pos += 4 + n
    swapped = PB.MAGIC + b"".join([frames[1], frames[0]] + frames[2:])
    p = str(tmp_path / "swapped")
    open(p, "wb").write(swapped)
    with pytest.raises(BackupError):
        PB.verify(p, vault())                                                                    # frame numbers are bound into the encryption
    PB.restore(out, dst, vault())


@needs_pg
def test_command_line_round_trip(tmp_path, two_databases):
    import subprocess
    import sys
    src, dst = two_databases
    _fill(src, 500)
    env = {**os.environ, "DUECLOCK_MASTER_KEYS": K1, "DUECLOCK_DATA_DIR": str(tmp_path / "d")}
    out = str(tmp_path / "cli.dcpg")
    run = lambda *a: subprocess.run([sys.executable, "-m", "dueclock.core.cli", *a], env=env, capture_output=True, text=True)
    r = run("pg-backup-create", out, "--db-url", src)
    assert r.returncode == 0 and "backup written" in r.stdout, r.stderr
    assert "backup is intact" in run("pg-backup-verify", out).stdout
    assert "restored a backup" in run("pg-backup-restore", out, "--db-url", dst).stdout
    bad = run("pg-backup-verify", str(tmp_path / "missing"))
    assert bad.returncode != 0


def test_settings_from_newer_client_tools_are_ignored_but_real_errors_are_not():
    """CI found it: PostgreSQL 17 tools write `SET transaction_timeout = 0`, which a 16 server rejects. Needs no server."""
    benign = ('pg_restore: error: could not execute query: ERROR:  unrecognized configuration parameter "transaction_timeout"\n'
              'Command was: SET transaction_timeout = 0;\n')
    real = ('pg_restore: error: could not execute query: ERROR:  relation "buyers" already exists\nCommand was: CREATE TABLE public.buyers (id integer);\n')
    assert PB.real_errors(benign) == [] and PB.benign_only(benign)
    assert len(PB.real_errors(real)) == 1 and not PB.benign_only(real)
    mixed = benign + real
    assert len(PB.real_errors(mixed)) == 1 and PB.real_errors(mixed)[0].startswith("pg_restore: error: could not execute query: ERROR:  relation")
    assert PB.real_errors("") == [] and not PB.benign_only("")
    assert len(PB.real_errors('pg_restore: error: could not execute query: ERROR:  unrecognized configuration parameter "x"\nCommand was: CREATE TABLE y();\n')) == 1      # only SET lines are excused


@needs_pg
@pytest.mark.parametrize("suffix,schema_made_already", [("", False), ("?schema=dueclock", False), ("?schema=dueclock", True)])
def test_every_table_of_a_real_customer_database_comes_back_with_its_rows(tmp_path, two_databases, suffix, schema_made_already):
    from dueclock.core.store import ControlPlane, Database, TenantStore
    src, dst = two_databases
    cp = ControlPlane(str(tmp_path / "data"))
    tid, _ = cp.create_tenant("Acme", src + suffix)
    store = TenantStore(Database(src + suffix), tid)
    store.upsert_buyer("Beta Traders", "", "9845012345", "")
    store.audit("owner", "test", "row")

    def contents(url):
        db = Database(url)
        where = "'dueclock'" if suffix else "current_schema()"
        names = [r["table_name"] for r in db.query(f"SELECT table_name FROM information_schema.tables WHERE table_schema = {where} ORDER BY table_name")]
        return {n: db.one(f"SELECT COUNT(*) AS n FROM {n}")["n"] for n in names}

    before = contents(src + suffix)
    assert len(before) > 25 and before["buyers"] == 1
    out = str(tmp_path / "t.dcpg")
    PB.create(src + suffix, out, vault())
    if schema_made_already:
        Database(dst + suffix)                      # an empty target schema, as some hosts provide
    PB.restore(out, dst + suffix, vault())
    assert contents(dst + suffix) == before

