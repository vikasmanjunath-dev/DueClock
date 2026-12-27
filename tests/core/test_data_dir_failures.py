"""An unusable data folder (T-107): every command that needs it stops with one clear line and exit code 2, never a traceback."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _run(*args, env=None):
    return subprocess.run([sys.executable, "-m", "dueclock.core.cli", *args], cwd=ROOT, capture_output=True, text=True, timeout=60, env={**os.environ, **(env or {})})


@pytest.mark.parametrize("command", ["list-tenants", "send-reminders", "serve"])
def test_a_data_folder_that_cannot_exist_is_one_clear_line(command):
    r = _run("--data-dir", "/dev/null/data", command)
    assert r.returncode == 2 and "Traceback" not in r.stderr, (r.returncode, r.stderr[-300:])
    assert "cannot be used" in r.stderr and "/dev/null/data" in r.stderr


def test_a_data_folder_that_is_a_file_is_refused(tmp_path):
    f = tmp_path / "afile"
    f.write_text("x")
    r = _run("--data-dir", str(f), "list-tenants")
    assert r.returncode == 2 and "Traceback" not in r.stderr and "cannot be used" in r.stderr


def test_a_normal_data_folder_still_works(tmp_path):
    r = _run("--data-dir", str(tmp_path / "fresh"), "list-tenants")
    assert r.returncode == 0 and "Traceback" not in r.stderr
