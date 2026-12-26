"""Synthetic checks (F-049): hit the public endpoints the way a customer's browser or a load balancer would and report pass or fail with timings.
Run from anywhere with ``dueclock-core synthetic-check https://your-host``; exit status 1 when anything fails, so a scheduler or monitor can alert on it."""
from __future__ import annotations

import time
from typing import Callable, Dict, List, Tuple

# name, path, expected status, text that must appear (empty: any)
CHECKS: List[Tuple[str, str, int, str]] = [
    ("process is up", "/v1/health", 200, '"status":"ok"'),
    ("database is reachable", "/v1/ready", 200, "ready"),
    ("public exposure scan loads", "/exposure-scan", 200, "<html"),
    ("owner sign-in page loads", "/app/login", 200, "<form"),
    ("unknown buyer link is refused politely", "/p/not-a-real-token", 404, ""),
]


def run(get: Callable[[str], Tuple[int, str]], base: str, slow_ms: int = 3000) -> List[Dict[str, object]]:
    out = []
    for name, path, want, needle in CHECKS:
        t0 = time.monotonic()
        try:
            status, text = get(base.rstrip("/") + path)
            err = "" if status == want else f"expected {want}, got {status}"
            if not err and needle and needle.replace(" ", "") not in text.replace(" ", ""):
                err = f"response does not contain {needle}"
        except Exception as e:                                                   # noqa: BLE001 - a failed check is a result, not a crash
            err = f"{type(e).__name__}"
        ms = int((time.monotonic() - t0) * 1000)
        if not err and ms > slow_ms:
            err = f"took {ms} ms (limit {slow_ms})"
        out.append({"check": name, "ok": not err, "ms": ms, "error": err})
    return out
