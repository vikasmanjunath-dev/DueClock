"""A gate is only done once it has been seen to fail on a planted case (secret scanner, history scan, planning-file check), and slow requests are logged without their address."""
import logging
import shutil
import subprocess
import sys
from pathlib import Path

from dueclock.core import api as API
from tests.core.test_reminders import Env

ROOT = Path(__file__).resolve().parents[2]
PLANTED = "AKIA" + "ABCDEFGHIJKLMNOP"


def _run(*args, cwd):
    return subprocess.run([sys.executable, *map(str, args)], cwd=cwd, capture_output=True, text=True)


def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=cwd, check=True, capture_output=True)


def test_the_scanner_fails_on_a_planted_secret_and_still_finds_it_after_it_is_deleted(tmp_path):
    scanner = ROOT / "scripts" / "scan_secrets.py"
    _git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_text(PLANTED + "\n")
    _git(tmp_path, "add", "a.txt")
    _git(tmp_path, "commit", "-qm", "one")
    r = _run(scanner, cwd=tmp_path)
    assert r.returncode == 1 and PLANTED not in r.stdout
    _git(tmp_path, "rm", "-q", "a.txt")
    (tmp_path / "b.txt").write_text("clean\n")
    _git(tmp_path, "add", "b.txt")
    _git(tmp_path, "commit", "-qm", "two")
    assert _run(scanner, cwd=tmp_path).returncode == 0
    r = _run(scanner, "--history", cwd=tmp_path)
    assert r.returncode == 1 and "a.txt" in r.stdout and PLANTED not in r.stdout


def test_the_planning_file_check_fails_on_a_planted_error(tmp_path):
    for name in ("goals.md", "blueprint.md", "plan.md", "tracker.md", "LOG.md"):
        if (ROOT / name).exists():
            shutil.copy(ROOT / name, tmp_path / name)
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "check_os_files.py", tmp_path / "scripts")
    script = tmp_path / "scripts" / "check_os_files.py"
    good = _run(script, cwd=tmp_path)
    assert good.returncode == 0, good.stdout + good.stderr
    row = next(ln for ln in (tmp_path / "tracker.md").read_text().split("\n") if ln.startswith("| T-"))
    with open(tmp_path / "tracker.md", "a") as f:
        f.write("\n" + row + "\n")                                   # a duplicated task ID
    assert _run(script, cwd=tmp_path).returncode != 0


def test_a_slow_request_is_logged_by_route_pattern_never_by_address(tmp_path, monkeypatch, caplog):
    e = Env(tmp_path)
    monkeypatch.setattr(API, "SLOW_REQUEST_S", -1.0)
    with caplog.at_level(logging.WARNING, logger="dueclock.slow"):
        e.c.get("/p/SECRET-BUYER-TOKEN?x=private")
    text = " ".join(r.getMessage() for r in caplog.records if r.name == "dueclock.slow")
    assert "slow request GET /p/{token}" in text and "SECRET" not in text and "private" not in text


def test_ready_says_when_the_scheduler_has_stopped_passing(tmp_path):
    from dueclock.core.scheduler import attach
    e = Env(tmp_path)
    assert e.c.get("/v1/ready").json() == {"status": "ready"}          # no scheduler in this process: nothing to report
    s = attach(e.app, {"DUECLOCK_SCHEDULER": "1", "DUECLOCK_SCHEDULER_MINUTES": "1"})
    assert e.c.get("/v1/ready").json() == {"status": "ready", "scheduler": "ok"}
    s.born -= 3600
    assert e.c.get("/v1/ready").json() == {"status": "ready", "scheduler": "stale"}
    s.run_once()
    assert e.c.get("/v1/ready").json()["scheduler"] == "ok"
