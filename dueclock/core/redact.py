"""Keeps secrets out of logs (F-007): API keys, bearer tokens, database passwords, Meta and Supabase style secrets."""
from __future__ import annotations

import logging
import re

_PATTERNS = [
    (re.compile(r"\bdc_[A-Za-z0-9_\-]{20,}"), "dc_[redacted]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-~+/=]{12,}"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(postgres(?:ql)?://[^:/\s@]+:)[^@\s]+@"), r"\1[redacted]@"),
    (re.compile(r"(?i)\b(x-api-key|authorization|api[_-]?key|token|secret|password)(\s*[=:]\s*)[\"']?[^\s\"',;&]{6,}"), r"\1\2[redacted]"),
    (re.compile(r"\bsb_(?:secret|publishable)_[A-Za-z0-9_\-]{10,}"), "sb_[redacted]"),
    (re.compile(r"\bEAA[A-Za-z0-9]{30,}"), "[redacted-meta-token]"),
]


def redact(text: str) -> str:
    for pat, rep in _PATTERNS:
        text = pat.sub(rep, text)
    return text


class RedactFilter(logging.Filter):
    """Redacts the final message and any exception text of every record passing through the handler."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg, record.args = redact(record.getMessage()), None
        if record.exc_info:
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
            record.exc_info = None
        return True


def install(logger_names=("", "uvicorn", "uvicorn.error", "uvicorn.access", "dueclock")) -> None:
    for n in logger_names:
        lg = logging.getLogger(n)
        for h in lg.handlers:
            if not any(isinstance(f, RedactFilter) for f in h.filters):
                h.addFilter(RedactFilter())
