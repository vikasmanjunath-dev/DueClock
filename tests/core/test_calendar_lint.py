"""D-006: core code takes "today" from the Indian calendar, never from the host's clock (T-083, T-084)."""
import ast
from datetime import datetime, timezone
from pathlib import Path

from dueclock.core.clock import ist_today

CORE = Path(__file__).resolve().parents[2] / "dueclock" / "core"
ALLOWED = {("review_pack.py", "now"), ("cli.py", "today")}                                  # a file's "issued" stamp and a key's default label: no money follows from them


def test_late_evening_utc_is_already_tomorrow_in_india():
    assert ist_today(datetime(2027, 3, 31, 20, 0, tzinfo=timezone.utc)).isoformat() == "2027-04-01"


def test_no_core_module_reads_the_host_calendar():
    found = []
    for path in sorted(CORE.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            attr, owner = node.func.attr, ast.unparse(node.func.value)
            naive = (attr == "today" and owner.endswith("date")) or attr == "utcnow" or (attr == "now" and owner.endswith("datetime") and not node.args and not node.keywords)
            if naive and (path.name, attr) not in ALLOWED:
                found.append(f"{path.name}:{node.lineno} {owner}.{attr}()")
    assert found == []
