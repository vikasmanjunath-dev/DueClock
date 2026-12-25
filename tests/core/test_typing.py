"""Type gate (T-134): the statutory-clock modules, and the webhook pinning and response helpers, pass mypy --strict with zero errors. Skipped only where mypy is not installed (CI installs it from requirements-dev.txt)."""
import importlib.util
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STRICT = ["clock", "rules", "adjustments", "settlement", "pinned", "http_extras", "paging", "limits", "csvsafe", "reqid", "tokens", "metrics", "scheduler"]


@pytest.mark.skipif(importlib.util.find_spec("mypy") is None, reason="mypy is not installed")
def test_statutory_modules_pass_mypy_strict():
    r = subprocess.run([sys.executable, "-m", "mypy", "--strict", "--follow-imports=silent", *[f"dueclock/core/{m}.py" for m in STRICT]], cwd=ROOT, capture_output=True, text=True, timeout=280)
    assert r.returncode == 0, r.stdout[-1500:]
