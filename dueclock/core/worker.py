"""Stand-alone scheduler worker (F-051): run the reminder, digest, backup and webhook passes in their own process, apart from the web servers.

    python -m dueclock.core.worker            # loop forever (DUECLOCK_SCHEDULER_MINUTES, default 60); SIGTERM/SIGINT stop it cleanly
    python -m dueclock.core.worker --once     # one pass, then exit (for a cron job or a one-off run)
    python -m dueclock.core.worker --check    # exit 0 if the last pass finished recently, else 1 (container health check)

Leave DUECLOCK_SCHEDULER unset on the web servers when a worker runs. Several workers are still safe: one holds the lease in the control database.
After every pass the worker writes ``worker_heartbeat.json`` in the data directory (time, interval, result counts: no customer data).
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
from datetime import datetime, timezone
from typing import Any, Dict, Optional

HEARTBEAT = "worker_heartbeat.json"
GRACE_S = 120


def _path(data_dir: str) -> str:
    return os.path.join(data_dir, HEARTBEAT)


def write_heartbeat(data_dir: str, interval_s: int, summary: Dict[str, Any], now: Optional[datetime] = None) -> None:
    now = now or datetime.now(timezone.utc)
    body = {"at": now.isoformat(timespec="seconds"), "interval_s": interval_s,
            **{k: summary.get(k) for k in ("tenants", "sent", "failed", "errors", "skipped") if k in summary}}
    tmp = _path(data_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(body, f)
    os.replace(tmp, _path(data_dir))


def check(data_dir: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    """{'ok': bool, 'reason': str, 'age_s': int|None}: ok while the last pass is younger than two intervals plus a grace period."""
    now = now or datetime.now(timezone.utc)
    try:
        with open(_path(data_dir), "r", encoding="utf-8") as f:
            hb = json.load(f)
        age = int((now - datetime.fromisoformat(hb["at"])).total_seconds())
        limit = int(hb["interval_s"]) * 2 + GRACE_S
    except (OSError, ValueError, KeyError):
        return {"ok": False, "reason": "no heartbeat yet: the worker has not finished a pass", "age_s": None}
    if age > limit:
        return {"ok": False, "reason": f"last pass finished {age} s ago (limit {limit} s)", "age_s": age}
    return {"ok": True, "reason": "ok", "age_s": age}


def build(env: Any = None, app: Any = None):
    """The scheduler wired exactly as the web process would wire it, plus a heartbeat after every pass."""
    env = os.environ if env is None else env
    from .api import create_core_app
    from .envcfg import number
    from .scheduler import ReminderScheduler, _ensure_visible_logging
    app = app or create_core_app()
    data_dir = env.get("DUECLOCK_DATA_DIR", "./data")
    s = ReminderScheduler(app.state.control, app.state.engine, interval_s=number("DUECLOCK_SCHEDULER_MINUTES", env) * 60, first_delay_s=0)
    s.digest_fn = getattr(app.state, "digest", None)
    s.worklist_fn = getattr(app.state, "worklist", None)
    inner = s.run_once

    def run_once(keep_lease: bool = False) -> Dict[str, Any]:
        out = inner(keep_lease=keep_lease)
        write_heartbeat(data_dir, s.interval_s, out)
        if env.get("DUECLOCK_METRICS_MULTIPROC") == "1":
            from . import metrics as _m
            _m.publish(_m.REGISTRY, os.path.join(data_dir, "metrics"), "worker", os.getpid())
        return out
    s.run_once = run_once                                              # type: ignore[method-assign]
    _ensure_visible_logging()
    return s, data_dir


def main(argv: Optional[list] = None, env: Any = None) -> int:
    p = argparse.ArgumentParser(prog="dueclock-worker")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--once", action="store_true")
    g.add_argument("--check", action="store_true")
    a = p.parse_args(argv)
    env = os.environ if env is None else env
    if a.check:
        r = check(env.get("DUECLOCK_DATA_DIR", "./data"))
        print(("OK: " if r["ok"] else "FAIL: ") + r["reason"])
        return 0 if r["ok"] else 1
    from .preflight import enforce_in_production
    from .redact import install
    enforce_in_production(env)
    install()
    s, _ = build(env)
    if a.once:
        out = s.run_once()
        print(json.dumps({k: out.get(k) for k in ("tenants", "sent", "failed", "errors", "skipped") if k in out}))
        return 1 if out.get("errors") else 0
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: s.stop())
    s._loop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
