"""Write docs/Feature_Status.md (features and pending items) from scripts/make_roadmap_tracker.py, the single source: run it after editing that script.

Status mapping: Done -> DONE; In progress -> IN_PROGRESS (built and tested, with the honest 'Not built' limits in the row); Not started -> TODO; Blocked -> BLOCKED.
VERIFIED is reserved for items seen working on real infrastructure; none is yet.
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))
import make_roadmap_tracker as T  # noqa: E402  (regenerates the xlsx as a side effect)

MAP = {"Done": "DONE", "In progress": "IN_PROGRESS", "Not started": "TODO", "Blocked": "BLOCKED"}
out = [f"# Feature status\n\nGenerated {date.today().isoformat()} by scripts/export_tracker_md.py from scripts/make_roadmap_tracker.py. Do not edit by hand.\n",
       "## Features\n", "| ID | Phase | Priority | Status | Feature | Limits and notes |", "|---|---|---|---|---|---|"]
for r in T.F:
    note = (r[10] or "").replace("|", "/").replace("\n", " ")
    cut = note.find("Not built")
    out.append(f"| {r[0]} | {r[1]} | {r[8]} | {MAP.get(r[9], r[9])} | {r[3]} | {(note[cut:cut + 260] if cut >= 0 else note[:160])} |")
out += ["", "## Pending items (owner or engineering)\n", "| ID | Item | Detail | Owner | Status |", "|---|---|---|---|---|"]
for p in T.PENDING:
    out.append("| " + " | ".join(str(x).replace("|", "/") for x in p) + " |")
open(os.path.join(os.path.dirname(__file__), "..", "docs", "Feature_Status.md"), "w", encoding="utf-8").write("\n".join(out) + "\n")
print("docs/Feature_Status.md", len(T.F), "features", len(T.PENDING), "pending")
