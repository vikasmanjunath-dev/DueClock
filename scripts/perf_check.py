"""Page timings for a business with N open invoices (default 5,000). Exits 1 when insights or report take longer than the budget (default 2.5 s; goals.md G5 targets 1.0 s for ordinary pages).

    python3 scripts/perf_check.py [N] [--budget SECONDS]
Uses the test harness (SQLite, mock sender): run from the repository root."""
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, ".")
from tests.core.test_reminders import Env, rec  # noqa: E402
from tests.core.test_users_roles import FORM  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
N = int(args[0]) if args else 5000
budget = float(sys.argv[sys.argv.index("--budget") + 1]) if "--budget" in sys.argv else 2.5
recs = [rec(i, buyer=f"Buyer {i % 200}", date_=f"2026-{1 + i % 11:02d}-{1 + i % 27:02d}", amount=1000 + i) for i in range(1, N + 1)]
t = time.time()
e = Env(pathlib.Path(tempfile.mkdtemp()), records=recs)
print(f"setup+sync {time.time() - t:.1f} s for {N} invoices")
e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
worst = 0.0
for name, fn in (("GET /app", lambda: e.c.get("/app")), ("GET /v1/worklist", lambda: e.c.get("/v1/worklist", headers=e.h)), ("GET /app/insights", lambda: e.c.get("/app/insights")),
                 ("GET /app/worklist", lambda: e.c.get("/app/worklist")), ("GET /v1/invoices", lambda: e.c.get("/v1/invoices", headers=e.h)), ("GET /app/report", lambda: e.c.get("/app/report")),
                 ("GET /v1/ask", lambda: e.c.get("/v1/ask", params={"q": "top 5 buyers"}, headers=e.h))):
    t = time.time()
    r = fn()
    dt = time.time() - t
    if name in ("GET /app/insights", "GET /app/report"):
        worst = max(worst, dt)
    print(f"{name:22} {r.status_code} {dt:6.2f} s")
print(f"insights/report worst {worst:.2f} s (budget {budget:g} s)")
sys.exit(1 if worst > budget else 0)
