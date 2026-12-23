"""Numeric settings from the environment. A typo such as DUECLOCK_DB_CONNECTIONS_PER_URL=four used to surface as a traceback the first time the value was used (often inside a
request). ``number`` falls back to the default and logs the problem once; ``problems`` lists every bad value so preflight can block a production start."""
from __future__ import annotations

import logging
import os
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

log = logging.getLogger("dueclock.config")
_warned: set = set()

# name -> (type, minimum, default as text)
NUMERIC: Dict[str, Tuple[Callable[[str], Any], float, str]] = {
    "DUECLOCK_DB_CONNECTIONS_PER_URL": (int, 1, "4"), "DUECLOCK_MAX_OPEN_DBS": (int, 1, "50"), "DUECLOCK_DB_STATEMENT_TIMEOUT_MS": (int, 0, "60000"),
    "DUECLOCK_SQLITE_BUSY_SECONDS": (float, 0, "30"), "DUECLOCK_API_RATE_PER_MIN": (int, 0, "600"), "DUECLOCK_SCHEDULER_MINUTES": (int, 1, "60"),
    "DUECLOCK_SCHEDULER_WORKERS": (int, 1, "4"), "DUECLOCK_BACKUP_HOURS": (float, 0, "24"), "DUECLOCK_BACKUP_KEEP": (int, 1, "7"),
    "DUECLOCK_BACKUP_DRILL_DAYS": (float, 0, "7"), "DUECLOCK_SMTP_PORT": (int, 1, "587"),
    "DUECLOCK_SESSION_IDLE_MINUTES": (int, 1, "120"), "DUECLOCK_KEEPALIVE_SECONDS": (int, 1, "5"), "DUECLOCK_MAX_CONNECTIONS": (int, 0, "500"), "DUECLOCK_MAX_HEADER_BYTES": (int, 1024, "16384"),
}


def _parse(name: str, raw: str) -> Optional[Any]:
    kind, minimum, _ = NUMERIC[name]
    try:
        v = kind(raw.strip())
    except (TypeError, ValueError):
        return None
    return v if v >= minimum else None


def number(name: str, env: Optional[Mapping[str, str]] = None) -> Any:
    """The value of a numeric setting, or its default when unset or invalid (the invalid case is logged once)."""
    env = os.environ if env is None else env
    kind, _, default = NUMERIC[name]
    raw = env.get(name)
    if raw in (None, ""):
        return kind(default)
    v = _parse(name, raw)
    if v is None:
        if name not in _warned:
            _warned.add(name)
            log.warning("%s=%r is not a valid number (minimum %s): using the default %s", name, raw, NUMERIC[name][1], default)
        return kind(default)
    return v


def problems(env: Mapping[str, str]) -> List[str]:
    return [f"{n}={env[n]!r} is not a number of at least {NUMERIC[n][1]:g}" for n in NUMERIC if env.get(n) not in (None, "") and _parse(n, env[n]) is None]
