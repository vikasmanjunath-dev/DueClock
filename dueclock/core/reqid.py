"""Request id (T-119): one short id per request, echoed in the X-Request-ID response header, carried in a context variable, and attached to every log record made while the request runs
(record.request_id, "-" outside a request). A caller may supply its own id if it is plain (letters, digits, . _ -; 8 to 64 characters); anything else is replaced."""
import contextvars
import logging
import re
import uuid
from typing import Any

_current: "contextvars.ContextVar[str]" = contextvars.ContextVar("dueclock_request_id", default="-")
_VALID = re.compile(r"[A-Za-z0-9._-]{8,64}")
_installed = False


def new_id(inbound: str = "") -> str:
    return inbound if inbound and _VALID.fullmatch(inbound) else uuid.uuid4().hex[:16]


def current() -> str:
    return _current.get()


def set_current(value: str) -> "contextvars.Token[str]":
    return _current.set(value)


def reset(token: "contextvars.Token[str]") -> None:
    _current.reset(token)


def install() -> None:
    """Make every LogRecord carry request_id (idempotent)."""
    global _installed
    if _installed:
        return
    _installed = True
    old = logging.getLogRecordFactory()

    def factory(*a: Any, **kw: Any) -> logging.LogRecord:
        rec = old(*a, **kw)
        rec.request_id = _current.get()
        return rec

    logging.setLogRecordFactory(factory)
