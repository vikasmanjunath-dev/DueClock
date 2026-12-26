"""No unused imports, undefined names or dead variables in the product code (T-168, T-169). The older prototype modules directly under dueclock/ are not covered."""
import pathlib
import subprocess
import sys

import pytest

pytest.importorskip("pyflakes")
ROOT = pathlib.Path(__file__).resolve().parents[2]


def flakes(*paths):
    return subprocess.run([sys.executable, "-m", "pyflakes", *map(str, paths)], cwd=ROOT, capture_output=True, text=True, timeout=120)


def test_product_code_is_clean():
    r = flakes("dueclock/core", "dueclock/connector", "sdk/python")
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_gate_catches_a_planted_fault(tmp_path):
    (tmp_path / "planted.py").write_text("import os\n")
    r = flakes(tmp_path / "planted.py")
    assert r.returncode == 1 and "imported but unused" in r.stdout
