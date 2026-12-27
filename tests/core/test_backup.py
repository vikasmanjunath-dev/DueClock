import io
import json
import os
import subprocess
import sys
import tarfile

import pytest

from dueclock.core import backup as BK
from dueclock.core.store import ControlPlane
from dueclock.core.vault import Vault, generate_key
from tests.core.test_reminders import Env, rec

pytestmark = pytest.mark.skipif(bool(os.environ.get("DUECLOCK_TEST_PG_URL") or os.environ.get("DUECLOCK_TENANT_DB_URL") or os.environ.get("DUECLOCK_CONTROL_DB_URL")), reason="the archive covers SQLite deployments; PostgreSQL is backed up with the host's tools")
K1 = generate_key("k1")
K2 = generate_key("k2")


def vault(*keys):
    cur = keys[0].split(":")[0] if ":" in keys[0] else "k1"
    return Vault.from_env({"DUECLOCK_MASTER_KEYS": ",".join(keys)})


def populated(tmp_path):
    e = Env(tmp_path, records=[rec(1), rec(2, buyer="Orbit Parts")])
    tid2, key2 = e.app.state.control.create_tenant("Second Co")
    e.c.post("/v1/connector/sync", json={"connector_version": "t", "records": [rec(1, buyer="Other")]}, headers={"X-API-Key": key2})
    return e


def test_backup_is_encrypted_complete_and_verifiable(tmp_path):
    e = populated(tmp_path / "live")
    v = vault(K1)
    arc = str(tmp_path / "b.dcbk")
    man = BK.create(str(tmp_path / "live"), arc, v)
    assert "control.db" in man["files"] and "token_secret" in man["files"] and sum(n.startswith("tenants/") for n in man["files"]) == 2 and man["key_id"] == "k1"
    raw = open(arc, "rb").read()
    assert raw.startswith(BK.MAGIC) and b"Zenith" not in raw and b"Orbit" not in raw and b"SQLite format" not in raw and oct(os.stat(arc).st_mode & 0o777) == "0o600"   # nothing readable without the key
    assert not os.path.exists(arc + ".part") and BK.verify(arc, v)["files"] == man["files"]


def test_refuses_without_a_key_with_the_wrong_key_and_on_any_damage(tmp_path):
    populated(tmp_path / "live")
    arc = str(tmp_path / "b.dcbk")
    with pytest.raises(BK.BackupError, match="never written unencrypted"):
        BK.create(str(tmp_path / "live"), arc, Vault.from_env({}))
    BK.create(str(tmp_path / "live"), arc, vault(K1))
    with pytest.raises(BK.BackupError, match="cannot decrypt"):
        BK.verify(arc, vault(K2))
    raw = open(arc, "rb").read()
    for bad in (raw[:-40], raw[:200] + bytes([raw[200] ^ 1]) + raw[201:], b"not a backup"):
        open(str(tmp_path / "bad"), "wb").write(bad)
        with pytest.raises(BK.BackupError):
            BK.verify(str(tmp_path / "bad"), vault(K1))
    both = vault(K2, K1)                                                   # a rotated ring that still holds the old key reads old backups
    assert BK.verify(arc, both)["key_id"] == "k1"


def test_restore_needs_an_empty_folder_and_rejects_planted_entries(tmp_path):
    populated(tmp_path / "live")
    v = vault(K1)
    arc = str(tmp_path / "b.dcbk")
    BK.create(str(tmp_path / "live"), arc, v)
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "x").write_text("data")
    with pytest.raises(BK.BackupError, match="not empty"):
        BK.restore(arc, str(tmp_path / "full"), v)
    man = BK.restore(arc, str(tmp_path / "new"), v)
    assert set(man["files"]) == {os.path.relpath(os.path.join(d, f), tmp_path / "new") for d, _, fs in os.walk(tmp_path / "new") for f in fs}
    # an archive that smuggles a path outside the allowed names is refused even with the right key
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for n, b in (("manifest.json", json.dumps({"files": {}}).encode()), ("../evil.sh", b"x")):
            ti = tarfile.TarInfo(n)
            ti.size = len(b)
            t.addfile(ti, io.BytesIO(b))
    evil = tmp_path / "evil.dcbk"
    evil.write_bytes(BK.MAGIC + v.encrypt("backup", "archive", buf.getvalue()).encode())
    with pytest.raises(BK.BackupError, match="unexpected entry"):
        BK.restore(str(evil), str(tmp_path / "target2"), v)
    assert not (tmp_path / "evil.sh").exists()


def test_disaster_recovery_drill_proves_the_restored_system_works(tmp_path):
    e = populated(tmp_path / "live")
    res = BK.drill(str(tmp_path / "live"), vault(K1))
    assert res["ok"] and res["tenants_checked"] == 2 and all(c["audit_chain_ok"] and c["invoices_source"] == c["invoices_restored"] for c in res["checks"]) and res["files"] == 4
    assert sorted(c["invoices_restored"] for c in res["checks"]) == [1, 2]
    restored = tmp_path / "restored"
    BK.create(str(tmp_path / "live"), str(tmp_path / "b.dcbk"), vault(K1))
    BK.restore(str(tmp_path / "b.dcbk"), str(restored), vault(K1))
    cp = ControlPlane(str(restored))
    assert cp.authenticate(e.h["X-API-Key"]) is not None                       # the customer's API key still works on the restored system
    from dueclock.core.tokens import load_secret
    assert load_secret(str(restored)) == load_secret(str(tmp_path / "live"))   # and so do the buyer links signed before the disaster


def test_command_line_round_trip(tmp_path):
    populated(tmp_path / "live")
    env = {**os.environ, "DUECLOCK_MASTER_KEYS": K1}
    run = lambda *a: subprocess.run([sys.executable, "-m", "dueclock.core.cli", *a], capture_output=True, text=True, env=env, cwd=".")
    arc = str(tmp_path / "c.dcbk")
    r = run("backup-create", arc, "--data-dir", str(tmp_path / "live"))
    assert r.returncode == 0 and "4 files" in r.stdout, r.stdout + r.stderr
    assert run("backup-verify", arc).returncode == 0 and "intact" in run("backup-verify", arc).stdout
    r = run("backup-restore", arc, "--data-dir", str(tmp_path / "back"))
    assert r.returncode == 0 and (tmp_path / "back" / "control.db").exists()
    assert run("backup-restore", arc, "--data-dir", str(tmp_path / "back")).returncode == 2                                # not empty any more
    assert run("backup-drill", "--data-dir", str(tmp_path / "live")).returncode == 0
    nokey = subprocess.run([sys.executable, "-m", "dueclock.core.cli", "backup-create", arc + "2", "--data-dir", str(tmp_path / "live")], capture_output=True, text=True,
                           env={k: v for k, v in os.environ.items() if k != "DUECLOCK_MASTER_KEYS"}, cwd=".")
    assert nokey.returncode == 2 and "unencrypted" in nokey.stderr


def test_scheduled_backup_due_logic_retention_and_offsite_copy(tmp_path):
    from datetime import datetime, timedelta, timezone
    populated(tmp_path / "live")
    v, folder, copy = vault(K1), str(tmp_path / "bk"), str(tmp_path / "offsite")
    t0 = datetime(2026, 11, 1, 2, 0, tzinfo=timezone.utc)
    r = BK.run_scheduled(str(tmp_path / "live"), folder, v, 3600, 3, copy, t0)
    assert r["ran"] and r["copied"] and sorted(os.listdir(copy)) == sorted(os.listdir(folder)) and BK.verify(os.path.join(copy, r["file"]), v)["files"]
    assert BK.run_scheduled(str(tmp_path / "live"), folder, v, 3600, 3, copy, t0 + timedelta(minutes=59)) == {"ran": False, "last": r["file"]}      # not due yet
    for i in range(1, 6):
        assert BK.run_scheduled(str(tmp_path / "live"), folder, v, 3600, 3, copy, t0 + timedelta(hours=i))["ran"]
    kept = sorted(os.listdir(folder))
    assert len(kept) == 3 and kept[-1].startswith("dueclock-20261101T070000Z") and sorted(os.listdir(copy)) == kept                  # newest three, in both places
    assert not [n for n in os.listdir(copy) if n.endswith(".part")]


def test_scheduled_backup_refuses_without_a_key_and_scheduler_reports_it(tmp_path, monkeypatch):
    from dueclock.core.metrics import REGISTRY as M, evaluate
    from dueclock.core.scheduler import ReminderScheduler
    e = populated(tmp_path / "live")
    monkeypatch.setenv("DUECLOCK_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("DUECLOCK_BACKUP_HOURS", "1")
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", "")
    s = ReminderScheduler(e.app.state.control, e.app.state.engine)
    s.run_once()
    assert not os.path.exists(str(tmp_path / "bk")) or not os.listdir(str(tmp_path / "bk"))
    assert any(a["name"] == "BackupStale" for a in evaluate(M, __import__("time").time()))       # configured but nothing written: page the operator
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", K1)
    s.run_once()
    assert len([n for n in os.listdir(str(tmp_path / "bk")) if n.endswith(".dcbk")]) == 1 and not [a for a in evaluate(M, __import__("time").time()) if a["name"] == "BackupStale"]
    s.run_once()
    assert len([n for n in os.listdir(str(tmp_path / "bk")) if n.endswith(".dcbk")]) == 1                                              # not due again within the hour


def test_backup_stale_rule_is_in_the_generated_prometheus_file():
    from dueclock.core.metrics import alert_rules_yaml
    assert "BackupStale" in alert_rules_yaml() and open("deploy/alerts.yml").read() == alert_rules_yaml()


def test_scheduled_restore_rehearsal_runs_weekly_and_a_corrupt_backup_raises_the_alert(tmp_path, monkeypatch):
    import json, time
    from dueclock.core.metrics import REGISTRY as M, evaluate
    from dueclock.core.scheduler import ReminderScheduler
    e = populated(tmp_path / "live")
    bk = tmp_path / "bk"
    monkeypatch.setenv("DUECLOCK_BACKUP_DIR", str(bk))
    monkeypatch.setenv("DUECLOCK_BACKUP_HOURS", "1")
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", K1)
    s = ReminderScheduler(e.app.state.control, e.app.state.engine)
    s.run_once()
    mk = json.load(open(bk / "last_drill.json"))
    assert mk["ok"] and mk["tenants"] == 2 and M.gauge("dueclock_backup_drill_ok") == 1
    stamp = os.path.getmtime(bk / "last_drill.json")
    s.run_once()
    assert os.path.getmtime(bk / "last_drill.json") == stamp                                          # not due again within the week
    assert not [a for a in evaluate(M, time.time()) if a["name"] == "RestoreDrillFailing"]
    json.dump({"at": 0}, open(bk / "last_drill.json", "w"))                                           # a week passes
    newest = sorted(n for n in os.listdir(bk) if n.endswith(".dcbk"))[-1]
    raw = bytearray(open(bk / newest, "rb").read())
    raw[-5] ^= 0xFF                                                                                    # damage the archive
    open(bk / newest, "wb").write(bytes(raw))
    monkeypatch.setenv("DUECLOCK_BACKUP_HOURS", "9999")                                               # do not write a fresh backup: rehearse the damaged one
    s.run_once()
    assert M.gauge("dueclock_backup_drill_ok") == 0 and not json.load(open(bk / "last_drill.json"))["ok"] and any(a["name"] == "RestoreDrillFailing" for a in evaluate(M, time.time()))
    monkeypatch.setenv("DUECLOCK_BACKUP_DRILL_DAYS", "0")
    json.dump({"at": 0}, open(bk / "last_drill.json", "w"))
    s.run_once()
    assert json.load(open(bk / "last_drill.json"))["at"] == 0                                         # 0 switches the rehearsal off
    M.set("dueclock_backup_drill_ok", 1)                                                               # the registry is process-wide: leave it healthy for other tests
