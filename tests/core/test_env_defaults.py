"""T-166: a default stated in the docs is the default the code uses."""
import pathlib
import re

from dueclock.core.envcfg import NUMERIC

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_the_generated_table_lists_every_numeric_setting():
    table = (ROOT / "docs" / "CLI_and_Config.md").read_text(encoding="utf-8")
    for name, (_, minimum, default) in NUMERIC.items():
        assert f"| `{name}` | {default} | {minimum} |" in table, f"run python3 scripts/make_docs.py ({name})"


def test_prose_defaults_match_the_code():
    """``NAME`` (default N) and table rows that open with one variable, wherever they are written."""
    checked = 0
    for doc in ("deploy/README_DEPLOY.md", "docs/Operations_Runbook.md", "docs/Owner_Guide.md", "docs/Security.md"):
        for line in (ROOT / doc).read_text(encoding="utf-8").splitlines():
            found = re.findall(r"`(DUECLOCK_[A-Z_]+)`[^`()]{0,4}\(default (\d+)", line)
            row = re.match(r"\| `(DUECLOCK_[A-Z_]+)` \|[^`]*\(default (\d+)", line)
            for name, value in found + ([row.groups()] if row else []):
                if name in NUMERIC:
                    checked += 1
                    assert value == NUMERIC[name][2], (doc, name, value, NUMERIC[name][2])
    assert checked >= 8, checked
