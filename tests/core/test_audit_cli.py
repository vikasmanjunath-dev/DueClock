"""Command line: a mistyped tenant id stops the command, and the incident and key commands do what they print."""
import os
import re

import pytest

from dueclock.core import cli
from dueclock.core.store import ControlPlane
from tests.core.test_cli_commands import run


def _tenant(monkeypatch, capsys, tmp_path):
    out, _ = run(monkeypatch, capsys, tmp_path, "create-tenant", "Acme Works")
    return re.search(r"tenant id: (\S+)", out).group(1), re.search(r"dc_[\w-]+", out).group(0)


@pytest.mark.parametrize("command", ["rotate-key", "contain-tenant", "list-keys", "migrate-status", "vault-status", "rekey", "breach-report", "send-reminders"])
def test_a_wrong_tenant_id_stops_the_command(monkeypatch, capsys, tmp_path, command):
    tid, key = _tenant(monkeypatch, capsys, tmp_path)
    out, err = run(monkeypatch, capsys, tmp_path, command, tid[:-1] + "x", expect_exit=2)
    assert err.strip() == "error: unknown tenant id" and "dc_" not in out, (command, out, err)
    assert ControlPlane(str(tmp_path)).authenticate(key)                       # nothing was changed


@pytest.mark.parametrize("command", ["rotate-key", "contain-tenant", "list-keys"])
def test_commands_that_need_a_tenant_say_so(monkeypatch, capsys, tmp_path, command):
    out, err = run(monkeypatch, capsys, tmp_path, command, expect_exit=2)
    assert "needs a tenant id" in err and "dc_" not in out


def test_the_store_itself_refuses_to_issue_a_key_for_nobody(tmp_path):
    cp = ControlPlane(str(tmp_path))
    for call in (cp.rotate_key, cp.contain_tenant):
        with pytest.raises(ValueError, match="unknown tenant id"):
            call("nope")


def test_containment_kills_the_old_key_and_the_new_one_works(monkeypatch, capsys, tmp_path):
    tid, key = _tenant(monkeypatch, capsys, tmp_path)
    out, _ = run(monkeypatch, capsys, tmp_path, "contain-tenant", tid)
    new = re.search(r"dc_[\w-]+", out).group(0)
    cp = ControlPlane(str(tmp_path))
    assert "contained" in out and not cp.authenticate(key) and cp.authenticate(new).tenant_id == tid
    assert "incident.contain" in str(cp.store_for(cp.context_by_id(tid)).audit_export())


def test_maintenance_commands_report_each_tenant(monkeypatch, capsys, tmp_path):
    tid, _ = _tenant(monkeypatch, capsys, tmp_path)
    assert "no master key" in run(monkeypatch, capsys, tmp_path, "rekey", expect_exit=2)[1]
    from dueclock.core.vault import generate_key
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", generate_key("k1"))
    for command in ("retention-run", "migrate-status", "vault-status", "rekey"):
        assert tid in run(monkeypatch, capsys, tmp_path, command)[0], command
    assert "Acme Works" in run(monkeypatch, capsys, tmp_path, "send-reminders", "--dry-run")[0]
    assert "Acme Works" in run(monkeypatch, capsys, tmp_path, "breach-report", tid)[0]
    assert "sandbox tenant id" in run(monkeypatch, capsys, tmp_path, "create-sandbox")[0]
    assert "DUECLOCK_MASTER_KEYS" in run(monkeypatch, capsys, tmp_path, "vault-keygen")[0]


@pytest.mark.skipif(bool(os.environ.get("DUECLOCK_TEST_PG_CONTROL")), reason="file backups cover a SQLite control database; a PostgreSQL one is backed up with pg_dump")
def test_backup_commands_round_trip_and_report_damage(monkeypatch, capsys, tmp_path):
    from dueclock.core.vault import generate_key
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", generate_key("k1"))
    data, out_file = tmp_path / "data", str(tmp_path / "b.dcbk")
    _tenant(monkeypatch, capsys, data)
    assert "backup written" in run(monkeypatch, capsys, data, "backup-create", out_file)[0]
    assert "intact" in run(monkeypatch, capsys, data, "backup-verify", out_file)[0]
    assert "restored" in run(monkeypatch, capsys, tmp_path / "restored", "backup-restore", out_file)[0]
    assert '"ok": true' in run(monkeypatch, capsys, data, "backup-drill", expect_exit=0)[0]
    with open(out_file, "r+b") as f:
        f.seek(-8, 2)
        f.write(b"\0" * 8)
    assert "backup:" in run(monkeypatch, capsys, data, "backup-verify", out_file, expect_exit=2)[1]


def test_clipboard_failure_shows_the_key_once_and_says_why(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_copy_to_clipboard", lambda _: False)
    cli._deliver_key("API key", "dc_secret", True)
    got = capsys.readouterr()
    assert "could not reach the clipboard" in got.err and "dc_secret" in got.out
    monkeypatch.setattr(cli, "_copy_to_clipboard", lambda _: True)
    cli._deliver_key("API key", "dc_secret", True)
    assert "dc_secret" not in capsys.readouterr().out


def test_clipboard_helper_tries_each_tool_and_gives_up_quietly(monkeypatch):
    import subprocess
    tried = []

    def missing(cmd, **kw):
        tried.append(cmd[0])
        raise OSError("not installed")

    monkeypatch.setattr(subprocess, "run", missing)
    assert cli._copy_to_clipboard("x") is False and tried == ["pbcopy", "clip", "wl-copy", "xclip"]
