"""The admin commands a person types, run for real against a temporary data directory (the guides tell people to use them in an incident)."""
import json
import re

import pytest

from dueclock.core import cli


def run(monkeypatch, capsys, tmp_path, *args, expect_exit=None):
    monkeypatch.setattr("sys.argv", ["dueclock-core", *args, "--data-dir", str(tmp_path)] if "--data-dir" not in args else ["dueclock-core", *args])
    monkeypatch.delenv("DUECLOCK_CONTROL_DB_URL", raising=False)
    monkeypatch.delenv("DUECLOCK_TENANT_DB_URL", raising=False)
    if expect_exit is None:
        cli.main()
        code = 0
    else:
        with pytest.raises(SystemExit) as e:
            cli.main()
        code = e.value.code
        assert code == expect_exit, (args, code)
    out = capsys.readouterr()
    return out.out, out.err


def test_the_operator_commands_work_end_to_end(monkeypatch, capsys, tmp_path):
    out, _ = run(monkeypatch, capsys, tmp_path, "create-tenant", "Acme Works")
    tid = re.search(r"tenant id: (\S+)", out).group(1)
    assert "API key" in out
    assert "Acme Works" in run(monkeypatch, capsys, tmp_path, "list-tenants")[0]
    assert "new API key" in run(monkeypatch, capsys, tmp_path, "rotate-key", tid)[0]

    out, _ = run(monkeypatch, capsys, tmp_path, "create-key", tid, "--label", "Tally PC", "--scope", "connector", "--days", "30")
    kid = re.search(r"key id: (\S+)", out).group(1)
    assert "expires in 30 days" in out
    listing = run(monkeypatch, capsys, tmp_path, "list-keys", tid)[0]
    assert kid in listing and "Tally PC" in listing
    run(monkeypatch, capsys, tmp_path, "create-key", tid, "--scope", "nonsense", expect_exit=2)          # a bad scope is refused, not stored
    assert run(monkeypatch, capsys, tmp_path, "revoke-key", kid)[0].strip() == "revoked"
    assert "no such active key" in run(monkeypatch, capsys, tmp_path, "revoke-key", kid)[0]
    assert "REVOKED" in run(monkeypatch, capsys, tmp_path, "list-keys", tid)[0]

    out, _ = run(monkeypatch, capsys, tmp_path, "audit-verify", tid)
    assert "audit log: OK" in out
    run(monkeypatch, capsys, tmp_path, "audit-verify", "no-such-tenant", expect_exit=2)

    assert tid in run(monkeypatch, capsys, tmp_path, "migrate-status", tid)[0]
    assert tid in run(monkeypatch, capsys, tmp_path, "retention-run")[0]
    report = run(monkeypatch, capsys, tmp_path, "breach-report", tid)[0]
    assert tid in report and len(report) > 100, report[:200]
    assert "master key" in run(monkeypatch, capsys, tmp_path, "vault-keygen")[0]

    out, _ = run(monkeypatch, capsys, tmp_path, "contain-tenant", tid)
    assert "contained" in out and "new company API key" in out
    run(monkeypatch, capsys, tmp_path, "contain-tenant", expect_exit=2)                                    # a tenant id is required

    out, _ = run(monkeypatch, capsys, tmp_path, "create-sandbox", "demo")
    assert "sandbox tenant id:" in out and "fictional invoices" in out and "sandbox API key" in out
    assert "deactivated" in run(monkeypatch, capsys, tmp_path, "deactivate-tenant", tid)[0]
    assert "inactive" in run(monkeypatch, capsys, tmp_path, "list-tenants")[0]
    _, err = run(monkeypatch, capsys, tmp_path, "deactivate-tenant", "nope", expect_exit=1)
    assert "no such tenant" in err


def test_send_reminders_dry_run_and_preflight_print_a_summary(monkeypatch, capsys, tmp_path):
    out, _ = run(monkeypatch, capsys, tmp_path, "create-tenant", "Beta Forge")
    out, _ = run(monkeypatch, capsys, tmp_path, "send-reminders", "--dry-run")
    assert "Beta Forge" in out and "decisions:" in out
    for k in ("DUECLOCK_ENV", "DUECLOCK_TOKEN_SECRET", "DUECLOCK_MASTER_KEYS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DUECLOCK_DB_CONNECTIONS_PER_URL", "four")
    out, _ = run(monkeypatch, capsys, tmp_path, "preflight", expect_exit=1)            # a bad setting fails the check (exit code 1)
    assert "[FAIL] BAD_NUMBER" in out and "PROXY_NOT_TRUSTED" in out, out
    monkeypatch.delenv("DUECLOCK_DB_CONNECTIONS_PER_URL")
    out, _ = run(monkeypatch, capsys, tmp_path, "preflight", expect_exit=1)
    assert "[FAIL] PUBLIC_URL_MISSING" in out and "[FAIL] BAD_NUMBER" not in out, out        # the unset production settings fail it, the fixed number no longer does


def test_deliver_key_prints_unless_copying(monkeypatch, capsys):
    cli._deliver_key("API key", "dc_secret_value", copy=False)
    assert "dc_secret_value" in capsys.readouterr().out
    monkeypatch.setattr(cli, "_copy_to_clipboard", lambda text: True)
    cli._deliver_key("API key", "dc_secret_value", copy=True)
    assert "dc_secret_value" not in capsys.readouterr().out                       # copied, never shown on screen
