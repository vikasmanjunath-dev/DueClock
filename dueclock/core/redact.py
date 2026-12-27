"""Keeps secrets and personal data out of logs (F-007, F-048): API keys, bearer tokens, database passwords, Meta and Supabase style secrets, buyer-link tokens in URLs,
email addresses, Indian mobile numbers and GSTINs."""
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
    (re.compile(r"(/p/)[A-Za-z0-9_.\-]{12,}"), r"\1[redacted]"),                                   # a buyer-page link is a bearer credential: keep it out of access logs
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[email]"),
    (re.compile(r"(?<![\w.])(?:\+?91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}(?!\w)"), "[phone]"),
    (re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b"), "[gstin]"),
]


def redact(text: str) -> str:
    for pat, rep in _PATTERNS:
        text = pat.sub(rep, text)
    return text


class RedactFilter(logging.Filter):
    """Redacts the final message and any exception text of every record passing through the handler."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name.startswith("uvicorn.access") and isinstance(record.args, tuple):      # its formatter unpacks args, so they are cleaned in place
            record.args = tuple(redact(x) if isinstance(x, str) else x for x in record.args)
        else:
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
