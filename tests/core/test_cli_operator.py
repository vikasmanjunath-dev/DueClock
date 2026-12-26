"""More operator commands run in-process (T-151)."""
import os
import sys

import pytest

from dueclock.core import cli, vault
from dueclock.core.store import ControlPlane


def run(monkeypatch, capsys, data, *args):
    monkeypatch.setattr(sys, "argv", ["dueclock", *args, "--data-dir", str(data)])
    try:
        cli.main()
        code = 0
    except SystemExit as e:
        code = e.code or 0
    out = capsys.readouterr()
    return code, out.out + out.err


@pytest.fixture()
def cmd(tmp_path, monkeypatch, capsys):
    return lambda *a, data=tmp_path / "d": run(monkeypatch, capsys, data, *a)


def make(cmd):
    code, out = cmd("create-tenant", "Acme")
    assert code == 0
    return out.split("tenant id: ")[1].split()[0]


def test_tenant_lifecycle_commands(cmd, tmp_path):
    tid = make(cmd)
    for args, expect in ((("list-keys", tid), ""), (("create-key", tid, "--label", "pc", "--scope", "read"), "key id:"), (("list-keys", tid), "pc"),
                         (("send-reminders", "--dry-run"), "Acme"), (("retention-run",), tid), (("migrate-status",), tid), (("migrate-status", tid), tid),
                         (("audit-verify", tid), "audit log: OK"), (("breach-report", tid), "Acme"), (("vault-status", tid), tid)):
        code, out = cmd(*args)
        assert code == 0 and expect in out, (args, code, out)
    code, out = cmd("contain-tenant", tid)
    assert code == 0 and "contained:" in out and "new company API key" in out
    code, out = cmd("create-sandbox", "x")
    assert code == 0 and "sandbox tenant id:" in out


def test_refusals_are_one_line_with_a_failing_exit_code(cmd):
    make(cmd)
    for args in (("audit-verify", "nope"), ("vault-status", "nope"), ("create-key", "nope", "--label", "x"), ("contain-tenant",), ("synthetic-check",), ("create-adviser",)):
        code, out = cmd(*args)
        assert code != 0 and "Traceback" not in out and out.strip(), (args, code, out)


def test_adviser_password_is_asked_twice(cmd, monkeypatch):
    import getpass
    answers = iter(["correct horse 7", "different 7", "correct horse 7", "correct horse 7"])
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": next(answers))
    assert cmd("create-adviser", "A@Example.com", "--label", "A")[0] != 0
    code, out = cmd("create-adviser", "A@Example.com", "--label", "A")
    assert code == 0 and "a@example.com" in out and "correct horse" not in out


@pytest.mark.skipif(bool(os.environ.get("DUECLOCK_TEST_PG_CONTROL")), reason="file backups cover a SQLite control database; a PostgreSQL one is backed up with pg_dump")
def test_backup_commands_stop_when_done(cmd, tmp_path, monkeypatch):
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", vault.generate_key("k1"))
    make(cmd)
    archive = str(tmp_path / "b.dcbk")
    assert cmd("backup-create", archive)[0] == 0
    elsewhere = tmp_path / "never"
    code, out = cmd("backup-verify", archive, data=elsewhere)
    assert code == 0 and "intact" in out and not elsewhere.exists()               # checking a file must not create a data folder
    code, out = cmd("backup-restore", archive, data=tmp_path / "restored")
    assert code == 0 and ControlPlane(str(tmp_path / "restored")).list_tenants()[0]["name"] == "Acme"
