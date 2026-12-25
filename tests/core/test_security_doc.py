"""T-099: every control in docs/Security.md names a test file that exists."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_every_control_names_an_existing_test():
    table = (ROOT / "docs" / "Security.md").read_text(encoding="utf-8").split("## Controls in the code")[1].split("\n## ")[0]
    rows = [line for line in table.split("\n") if line.startswith("| ")][1:]
    assert len(rows) > 20
    for row in rows:
        named = re.findall(r"`(test_\w+\.py)`", row)
        assert named, row[:60]
        for name in named:
            assert (ROOT / "tests" / "core" / name).is_file(), name
