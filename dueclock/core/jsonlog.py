"""One JSON object per log line (DUECLOCK_LOG_JSON=1), for hosts whose log search reads fields. Each request gets a line with its id, route template, status and time taken.

The route template is logged, never the path: paths hold buyer-link tokens and record ids. Messages still pass the redaction filter.
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Mapping

REQUEST = logging.getLogger("dueclock.request")
_FIELDS = ("method", "route", "status", "ms")


def enabled(env: Mapping[str, str]) -> bool:
    return str(env.get("DUECLOCK_LOG_JSON", "")).strip().lower() in ("1", "true", "yes", "on")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"), "level": record.levelname, "logger": record.name,
               "request_id": getattr(record, "request_id", "-"), "message": record.getMessage()}
        out.update({k: getattr(record, k) for k in _FIELDS if hasattr(record, k)})
        if record.exc_info or record.exc_text:
            out["exception"] = record.exc_text or self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False)


def install(env: Mapping[str, str], stream=None) -> bool:
    """Switch every existing log handler to JSON and add the request line. False (nothing changed) unless DUECLOCK_LOG_JSON is set."""
    if not enabled(env):
        return False
    formatter = JsonFormatter()
    for name in ("", "uvicorn", "uvicorn.error", "dueclock"):
        for handler in logging.getLogger(name).handlers:
            handler.setFormatter(formatter)
    if not REQUEST.handlers:
        handler = logging.StreamHandler(stream or sys.stderr)
        handler.setFormatter(formatter)
        REQUEST.addHandler(handler)
    REQUEST.setLevel(logging.INFO)
    REQUEST.propagate = False
    logging.getLogger("uvicorn.access").disabled = True        # it prints full paths, and the request line replaces it
    return True


def request_line(method: str, route: str, status: int, seconds: float) -> None:
    if REQUEST.handlers:
        REQUEST.info("request", extra={"method": method, "route": route, "status": status, "ms": round(seconds * 1000, 1)})
