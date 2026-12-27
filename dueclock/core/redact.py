"""Keeps bearer credentials and personal data out of logs: API keys, buyer-link tokens in URLs, database passwords, email addresses and mobile numbers."""
from __future__ import annotations

import logging
import re

_PATTERNS = [
    (re.compile(r"\bdc_[A-Za-z0-9_\-]{20,}"), "dc_[redacted]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-~+/=]{12,}"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(postgres(?:ql)?://[^:/\s@]+:)[^@\s]+@"), r"\1[redacted]@"),
    (re.compile(r"(/p/)[A-Za-z0-9_.\-]{12,}"), r"\1[redacted]"),
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[email]"),
    (re.compile(r"(?<![\w.])(?:\+?91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}(?!\w)"), "[phone]"),
]


def redact(text: str) -> str:
    for pat, rep in _PATTERNS:
        text = pat.sub(rep, text)
    return text


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "uvicorn.access" and isinstance(record.args, tuple):
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)     # uvicorn's access formatter unpacks args: keep their shape
        else:
            record.msg, record.args = redact(record.getMessage()), None
        if record.exc_info:
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
            record.exc_info = None
        return True


def install(logger_names=("", "uvicorn", "uvicorn.error", "uvicorn.access", "dueclock")) -> None:
    for n in logger_names:
        for h in logging.getLogger(n).handlers:
            if not any(isinstance(f, RedactFilter) for f in h.filters):
                h.addFilter(RedactFilter())
