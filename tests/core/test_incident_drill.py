"""T-110: the key-leak steps the runbook names, run for real: afterwards nothing the leaked key could reach or create still works."""
import sys

from dueclock.core import cli, owner_bot as OB
from tests.core.test_reminders import Env

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def run(monkeypatch, capsys, data_dir, *args):
    monkeypatch.setattr(sys, "argv", ["dueclock-core", *args, "--data-dir", str(data_dir)])
    cli.main()
    return capsys.readouterr().out


def test_contain_tenant_closes_every_way_in(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DUECLOCK_CONTROL_DB_URL", raising=False)
    e = Env(tmp_path)
    cp = e.app.state.control
    old = e.h["X-API-Key"]
    _, extra = cp.create_key(e.tid, "pc", "connector", None)
    cp.create_user(e.tid, "clerk@example.com", "Clerk", "manager", "correct-horse-9!")
    assert e.c.post("/v1/webhook-endpoints", json={"url": "https://93.184.216.34/h", "events": ["reminder.sent"]}, headers=e.h).status_code == 200
    cp.bot_new_pair(e.tid, OB.code_hash("ABCD2345", "919000000001"), 900)
    assert cp.bot_take_pair(OB.code_hash("ABCD2345", "919000000001"), "919000000001") == e.tid
    assert e.c.post("/app/login", content=f"key={old}", headers=FORM).status_code == 303

    out = run(monkeypatch, capsys, tmp_path, "contain-tenant", e.tid)
    new = next(w for w in out.split() if w.startswith("dc_"))

    for key in (old, extra):
        assert e.c.get("/v1/invoices", headers={"X-API-Key": key}).status_code == 401
    assert e.c.get("/v1/invoices", headers={"X-API-Key": new}).status_code == 200
    assert e.c.get("/app").status_code in (303, 401)                                        # the signed-in browser is out
    assert cp.bot_tenant("919000000001") is None
    assert e.store.list_webhook_endpoints() == []
    assert e.c.post("/app/login", content="email=clerk%40example.com&password=correct-horse-9%21", headers=FORM).status_code != 303
    assert e.store.audit_verify()["ok"] and any(a["action"] == "incident.contain" for a in e.store.audit_entries())

    report = run(monkeypatch, capsys, tmp_path, "breach-report", e.tid)
    assert e.tid in report and new not in report and old not in report
