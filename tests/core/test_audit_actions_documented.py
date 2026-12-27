"""Whoever reads the audit log can look up what every entry means: each action the code records is named in the operations runbook."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ACTION = re.compile(r'''\.audit\([^,()]+(?:\([^()]*\))?[^,()]*, *f?"([a-z_]+(?:\.[a-z_]*)*)''')


def _actions():
    return {m for p in (ROOT / "dueclock" / "core").glob("*.py") for m in ACTION.findall(p.read_text(encoding="utf-8"))}


def test_every_audit_action_is_listed_in_the_runbook():
    text = (ROOT / "docs" / "Operations_Runbook.md").read_text(encoding="utf-8")
    found = _actions()
    assert len(found) > 60                                                  # the pattern still finds the calls
    assert sorted(a for a in found if f"`{a}`" not in text) == []
