"""Post-deploy check of a running DueClock server (tracker T-016, T-036): prints PASS/WARN/FAIL per item and exits 1 on any FAIL.

    python3 scripts/verify_deployment.py https://dueclock.example.com [--api-key dc_...] [--metrics-token TOKEN]

Read-only: it only issues GET requests (plus one unauthenticated probe that must be refused). With --api-key it also checks the audit chain. Nothing is created or changed."""
import sys
import time
from typing import Callable, List, Optional, Tuple

import httpx

Result = Tuple[str, str, str]                      # level (PASS/WARN/FAIL), name, detail


def run(client: httpx.Client, base: str, api_key: Optional[str] = None, metrics_token: Optional[str] = None) -> List[Result]:
    out: List[Result] = []
    https = base.startswith("https://")
    local = any(h in base for h in ("://127.0.0.1", "://localhost", "://testserver"))

    def check(name: str, fn: Callable[[], Tuple[str, str]]) -> None:
        try:
            level, detail = fn()
        except Exception as e:                                          # noqa: BLE001 - a failing probe is a finding, not a crash
            level, detail = "FAIL", f"{type(e).__name__}: {str(e)[:120]}"
        out.append((level, name, detail))
    get = lambda path, **kw: client.get(base + path, follow_redirects=False, **kw)
    ok = lambda cond, good, bad, level="FAIL": ("PASS", good) if cond else (level, bad)

    check("served over https", lambda: ok(https or local, "https" if https else "local address", "plain http on a public address: buyers' links and the owner sign-in are readable on the wire"))

    def health():
        r = get("/v1/health")
        return ok(r.status_code == 200 and r.json().get("status") == "ok", "health ok", f"status {r.status_code}")
    check("/v1/health", health)

    def ready():
        r = get("/v1/ready")
        return ok(r.status_code == 200 and r.json().get("status") == "ready", "databases reachable, build " + str(r.json().get("build", "unknown")) if r.status_code == 200 else "", f"status {r.status_code}: {r.text[:80]}")
    check("/v1/ready", ready)

    def latency():
        ts = []
        for _ in range(5):
            t = time.monotonic()
            get("/v1/health")
            ts.append(time.monotonic() - t)
        worst = max(ts)
        return ok(worst <= 1.0, f"slowest of 5: {worst * 1000:.0f} ms", f"slowest of 5: {worst:.2f} s (goal: p95 at most 1.0 s)", "WARN")
    check("response time", latency)

    for path in ("/exposure-scan", "/app/login"):
        def headers(path=path):
            r = get(path)
            h = {k.lower(): v for k, v in r.headers.items()}
            missing = [k for k in ("x-content-type-options", "referrer-policy", "content-security-policy", "x-frame-options") if k not in h]
            if r.status_code != 200:
                return "FAIL", f"status {r.status_code}"
            if missing:
                return "FAIL", "missing " + ", ".join(missing)
            if https and "strict-transport-security" not in h:
                return "FAIL", "https but no Strict-Transport-Security"
            return "PASS", "security headers present"
        check(f"headers on {path}", headers)

    def no_cookie_before_login():
        r = get("/app/login")
        return ok("set-cookie" not in {k.lower() for k in r.headers}, "no cookie before sign-in", "a cookie is set before sign-in")
    check("login page sets no cookie", no_cookie_before_login)

    def invalid_link():
        r = get("/p/not-a-real-link-0000000000")
        body = r.text.lower()
        return ok(r.status_code == 404 and "traceback" not in body and "internal" not in body, "unknown link: plain 404", f"status {r.status_code}")
    check("buyer link that does not exist", invalid_link)

    def unauth():
        r = get("/v1/invoices")
        return ok(r.status_code in (401, 403), "API refuses a request without a key", f"status {r.status_code}: the API answered without a key")
    check("API needs a key", unauth)

    def metrics_closed():
        r = get("/v1/metrics")
        return ok(r.status_code in (401, 404), "metrics closed without the token", f"status {r.status_code}: metrics are readable by anyone")
    check("metrics are not public", metrics_closed)

    if metrics_token:
        def metrics_open():
            r = get("/v1/metrics", headers={"Authorization": f"Bearer {metrics_token}"})
            return ok(r.status_code == 200 and "dueclock_" in r.text, "metrics readable with the token", f"status {r.status_code}")
        check("metrics with the token", metrics_open)

        def slo():
            r = get("/v1/slo", headers={"Authorization": f"Bearer {metrics_token}"})
            if r.status_code != 200:
                return "FAIL", f"status {r.status_code}"
            alerts = r.json().get("alerts", [])
            return ("PASS", "no alert firing") if not alerts else ("WARN", "firing: " + ", ".join(a["name"] for a in alerts))
        check("alerts firing", slo)

    if api_key:
        def audit():
            r = get("/v1/audit/verify", headers={"X-API-Key": api_key})
            return ok(r.status_code == 200 and r.json().get("ok") is True, "audit chain verifies", f"status {r.status_code}: {r.text[:80]}")
        check("audit chain (with key)", audit)
    return out


def main(argv: List[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    opt = lambda name: argv[argv.index(name) + 1] if name in argv else None
    if not args:
        print(__doc__)
        return 2
    base = args[0].rstrip("/")
    with httpx.Client(timeout=15.0) as c:
        results = run(c, base, opt("--api-key"), opt("--metrics-token"))
    for level, name, detail in results:
        print(f"{level:5} {name:34} {detail}")
    fails = sum(1 for r in results if r[0] == "FAIL")
    print(f"{len(results) - fails}/{len(results)} checks without a failure; {sum(1 for r in results if r[0] == 'WARN')} warning(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
