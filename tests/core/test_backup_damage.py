"""A damaged archive, a wrong key or a used folder is refused cleanly (T-193, T-194, T-195)."""
import os

import pytest

from dueclock.core import backup, vault
from dueclock.core.store import ControlPlane


@pytest.fixture()
def made(tmp_path):
    cp = ControlPlane(str(tmp_path / "d"))
    cp.create_tenant("Acme")
    v = vault.Vault.from_env({"DUECLOCK_MASTER_KEYS": vault.generate_key("k1")})
    out = tmp_path / "b.dcbk"
    backup.create(str(tmp_path / "d"), str(out), v)
    return v, out.read_bytes(), tmp_path


def refused(path, v, target):
    with pytest.raises(backup.BackupError) as e:
        backup.restore(str(path), str(target), v)
    assert str(e.value) and not (target.exists() and os.listdir(target))          # one reason, nothing half-written


@pytest.mark.skipif(bool(os.environ.get("DUECLOCK_TEST_PG_CONTROL")), reason="file backups cover a SQLite control database; a PostgreSQL one is backed up with pg_dump")
def test_truncated_or_altered_anywhere_is_refused(made):
    v, data, tmp = made
    cuts = sorted({0, 1, 4, 16, 64, len(data) // 4, len(data) // 2, len(data) - 17, len(data) - 1, *range(0, len(data), max(1, len(data) // 60))})
    bad = tmp / "bad.dcbk"
    for n in cuts:
        bad.write_bytes(data[:n])
        refused(bad, v, tmp / "r1")
    for n in range(0, len(data), max(1, len(data) // 60)):
        bad.write_bytes(data[:n] + bytes([data[n] ^ 1]) + data[n + 1:])
        refused(bad, v, tmp / "r2")


@pytest.mark.skipif(bool(os.environ.get("DUECLOCK_TEST_PG_CONTROL")), reason="file backups cover a SQLite control database; a PostgreSQL one is backed up with pg_dump")
def test_wrong_key_and_used_folder(made):
    v, data, tmp = made
    other = vault.Vault.from_env({"DUECLOCK_MASTER_KEYS": vault.generate_key("k1")})          # same id, different key
    refused(tmp / "b.dcbk", other, tmp / "r3")
    used = tmp / "used"
    used.mkdir()
    (used / "keep.txt").write_text("x")
    with pytest.raises(backup.BackupError):
        backup.restore(str(tmp / "b.dcbk"), str(used), v)
    assert os.listdir(used) == ["keep.txt"] and (used / "keep.txt").read_text() == "x"
