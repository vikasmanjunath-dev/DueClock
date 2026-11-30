"""One spreadsheet formula guard for every CSV the product writes: a text cell that starts with = + - @ (or a tab or carriage return) would be run as a formula by Excel
or Sheets, so it is prefixed with an apostrophe. Numbers and non-text values pass through unchanged."""
from __future__ import annotations

from typing import Any

_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def cell(v: Any) -> Any:
    return "'" + v if isinstance(v, str) and v.startswith(_DANGEROUS) else v
