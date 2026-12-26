"""Page timings for a business with N open invoices (default 5,000). Exits 1 when insights or report take longer than the budget (default 2.5 s; goals.md G5 targets 1.0 s for ordinary pages).

    python3 scripts/perf_check.py [N] [--budget SECONDS]
    python3 scripts/perf_check.py --records N    # one sync of N new records: PASS when <= 30 s and <= 300 MB peak memory (T-103)
Uses the test harness (SQLite, mock sender): run from the repository root."""
import pathlib
import resource
import sys
import tempfile
import time

sys.path.insert(0, ".")
from tests.core.test_reminders import Env, rec  # noqa: E402
from tests.core.test_users_roles import FORM  # noqa: E402

def sync_budget(n, seconds=30.0, peak_mb=300.0):
    e = Env(pathlib.Path(tempfile.mkdtemp()), records=[rec(0)], optin=False)
    batch = [rec(i, buyer=f"Buyer {i % 200}", amount=1000 + i) for i in range(1, n + 1)]
    t = time.time()
    r = e.sync(batch)
    took = time.time() - t
    # Peak of the whole process (imports, app and client included), so the sync itself uses less. macOS reports bytes, Linux KiB.
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024 if sys.platform == "darwin" else 1024)
    ok = r.status_code == 200 and len(e.invoices()) == n + 1 and took <= seconds and peak <= peak_mb
    print(f"{'PASS' if ok else 'FAIL'} sync of {n} records: HTTP {r.status_code}, {took:.1f} s (budget {seconds:g}), peak {peak:.0f} MB (budget {peak_mb:g})")
    return 0 if ok else 1


if "--records" in sys.argv:
    sys.exit(sync_budget(int(sys.argv[sys.argv.index("--records") + 1])))
args = [a for a in sys.argv[1:] if not a.startswith("--")]
N = int(args[0]) if args else 5000
budget = float(sys.argv[sys.argv.index("--budget") + 1]) if "--budget" in sys.argv else 2.5
recs = [rec(i, buyer=f"Buyer {i % 200}", date_=f"2026-{1 + i % 11:02d}-{1 + i % 27:02d}", amount=1000 + i) for i in range(1, N + 1)]
t = time.time()
e = Env(pathlib.Path(tempfile.mkdtemp()), records=recs[:5000], optin=False)          # one sync takes at most 5,000 records
for i in range(5000, N, 5000):
    assert e.sync(recs[i:i + 5000]).status_code == 200
e.optin_all()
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
