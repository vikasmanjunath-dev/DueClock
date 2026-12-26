"""Refusals and failure paths: bank import and matching, reminder retries, scheduler resilience, backup tampering, deployment warnings."""
import hashlib
import io
import json
import logging
import subprocess
import sys
import tarfile
import threading
from datetime import timedelta

import pytest

from dueclock.core import backup, preflight
from dueclock.core.messaging import MockSender, SendResult
from dueclock.core.reminders import ReminderEngine
from dueclock.core.scheduler import ReminderScheduler
from dueclock.core.vault import Vault, generate_key
from tests.core.test_reminders import Env


@pytest.mark.parametrize("body,status,say", [
    ({"format": "xls"}, 422, "csv, rows or pdf"),
    ({"format": "pdf", "content_base64": "!!!"}, 422, "valid base64"),
    ({"format": "pdf", "content_base64": "aGVsbG8="}, 422, "PDF of at most")])
def test_bank_import_refusals(tmp_path, body, status, say):
    e = Env(tmp_path)
    r = e.c.post("/v1/credits/import", json=body, headers=e.h)
    assert r.status_code == status and say in r.text, r.text


@pytest.mark.parametrize("method,url", [("get", "/v1/credits/nope"), ("post", "/v1/credits/nope/suggest"), ("post", "/v1/credits/nope/ignore"),
                                        ("post", "/v1/matches/nope/confirm"), ("post", "/v1/matches/nope/reject"), ("post", "/v1/matches/nope/unconfirm")])
def test_unknown_credit_or_match_is_a_clean_refusal(tmp_path, method, url):
    e = Env(tmp_path)
    r = getattr(e.c, method)(url, headers=e.h)
    assert r.status_code in (404, 409, 422) and r.json()["detail"], (url, r.status_code, r.text)


def test_a_retry_for_an_invoice_paid_meanwhile_is_closed_not_sent(tmp_path):
    e = Env(tmp_path, sender=MockSender(script=[SendResult(False, error="HTTP 500", retryable=True)]))
    assert e.run()["retried"] == 1
    e.store.db.execute("UPDATE invoices SET status = 'PAID' WHERE tenant_id = ?", (e.tid,))
    e.now += timedelta(hours=1)
    assert e.run()["sent"] == 0 and len(e.sender.sent) == 1
    assert e.events()[0]["status"] == "failed" and e.events()[0]["error"] == "invoice no longer open"


def test_reminders_without_any_sender_say_so(tmp_path):
    e = Env(tmp_path)
    engine = ReminderEngine(None, None, public_base_url="http://buyer.test", now_fn=lambda: e.now)
    assert engine.run(e.store).status == "no_sender"


def test_one_failing_pass_does_not_stop_the_scheduler(caplog):
    s = ReminderScheduler.__new__(ReminderScheduler)
    s._stop, s.first_delay_s, s.interval_s = threading.Event(), 0, 0
    calls = []

    def run_once(keep_lease=False):
        calls.append(keep_lease)
        if len(calls) == 2:
            s._stop.set()
        raise RuntimeError("boom")

    s.run_once = run_once
    with caplog.at_level(logging.ERROR, logger="dueclock.scheduler"):
        s._loop()
    assert calls == [True, True] and caplog.text.count("scheduler loop error") == 2


def _archive(path, vault, files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    path.write_bytes(backup.MAGIC + vault.encrypt("backup", "archive", buf.getvalue()).encode())


@pytest.mark.parametrize("files,say", [
    ({"token_secret": b"x"}, "no manifest"),
    ({"../../etc/passwd": b"x"}, "unexpected entry"),
    ({"manifest.json": json.dumps({"files": {"token_secret": {"sha256": "0" * 64, "size": 1}}}).encode(), "token_secret": b"x"}, "does not match"),
    ({"manifest.json": json.dumps({"files": {}}).encode(), "token_secret": b"x"}, "does not list")])
def test_a_tampered_backup_is_refused(tmp_path, monkeypatch, files, say):
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", generate_key("k1"))
    vault = Vault.from_env()
    _archive(tmp_path / "b.dcbk", vault, files)
    with pytest.raises(backup.BackupError, match=say):
        backup.verify(str(tmp_path / "b.dcbk"), vault)


def test_a_file_that_is_not_a_backup_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", generate_key("k1"))
    (tmp_path / "x").write_bytes(b"hello")
    with pytest.raises(backup.BackupError, match="not a DueClock backup"):
        backup.verify(str(tmp_path / "x"), Vault.from_env())


def test_preflight_warns_about_a_url_with_a_path_and_a_local_customer_database():
    codes = {f["code"]: f["level"] for f in preflight.check_env({"DUECLOCK_PUBLIC_URL": "https://dues.example.com/app",
                                                                "DUECLOCK_TENANT_DB_URL": "sqlite:///x.db"})}
    assert codes["PUBLIC_URL_PATH"] == "warn" and codes["TENANT_DB_LOCAL"] == "warn", codes


def test_the_server_entry_point_imports_cleanly(tmp_path):
    env = {"PATH": "/usr/bin:/bin", "DUECLOCK_DATA_DIR": str(tmp_path), "HOME": str(tmp_path)}
    import os
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
    out = subprocess.run([sys.executable, "-c", "from dueclock.core.main import app; print(type(app).__name__)"], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.strip() == "FastAPI", out.stderr[-600:]


def test_a_paid_invoice_gets_one_receipt_and_a_preview_sends_none(tmp_path):
    e = Env(tmp_path)
    assert e.run()["sent"] == 1
    e.store.db.execute("UPDATE invoices SET status = 'PAID' WHERE tenant_id = ?", (e.tid,))
    e.now += timedelta(days=1)
    preview = e.c.get("/v1/reminders/preview", headers=e.h).json()
    assert [d["step"] for d in preview["decisions"]] == ["S7"] and len(e.sender.sent) == 1
    assert e.run()["receipts"] == 1 and len(e.sender.sent) == 2
    assert e.run()["receipts"] == 0


def test_webhook_for_a_removed_endpoint_is_dead_lettered(tmp_path):
    from dueclock.core import webhooks
    e = Env(tmp_path)

    class Store:
        finished = []

        def due_webhooks(self, now, limit):
            return [{"id": "1", "endpoint_id": "gone", "attempts": 2, "event_id": "e", "event_type": "t", "created_at": "c", "payload": "{}"}]

        def get_webhook_endpoint(self, _):
            return None

        def claim_webhook(self, row, until):
            return True

        def finish_webhook(self, *a):
            self.finished.append(a)

    s = Store()
    assert webhooks.deliver_due(s, e.now, client=object())["dead"] == 1
    assert s.finished == [("1", "dead", 2, "endpoint removed or disabled", None)]


def test_review_pack_command_refuses_a_file_it_cannot_accept(tmp_path, capsys):
    from dueclock.core import review_pack
    path = str(tmp_path / "pack.xlsx")
    assert review_pack.main(["build", path]) == 0
    code = review_pack.main(["rulings", path])
    out = capsys.readouterr()
    assert code in (0, 1) and ("refused:" in out.err or "undecided" in out.out), out
