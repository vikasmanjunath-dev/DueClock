"""Cursor paging for list endpoints (T-122). The order is fixed by the caller's sort key (ties broken by id), the cursor is the opaque id of the last row returned, and an unknown cursor is a 422,
so a client that follows next_cursor reads every row exactly once even while new rows arrive after the point it has reached."""
import base64
import binascii
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException

MAX_LIMIT = 1000


def _enc(i: str) -> str:
    return base64.urlsafe_b64encode(i.encode()).decode().rstrip("=")


def _dec(c: str) -> str:
    try:
        return base64.urlsafe_b64decode(c + "=" * (-len(c) % 4)).decode()
    except (binascii.Error, UnicodeDecodeError, ValueError):
        raise HTTPException(status_code=422, detail="invalid cursor")


def page(rows: List[Dict[str, Any]], key: Callable[[Dict[str, Any]], Any], limit: Optional[int], cursor: Optional[str], reverse: bool = False) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """(rows of this page, next_cursor or None). limit None returns every row."""
    rows = sorted(rows, key=lambda r: (key(r), str(r["id"])), reverse=reverse)
    if limit is None and not cursor:
        return rows, None
    limit = max(1, min(int(limit or MAX_LIMIT), MAX_LIMIT))
    start = 0
    if cursor:
        last = _dec(cursor)
        ids = [str(r["id"]) for r in rows]
        if last not in ids:
            raise HTTPException(status_code=422, detail="invalid cursor")
        start = ids.index(last) + 1
    chunk = rows[start:start + limit]
    more = start + limit < len(rows) and bool(chunk)
    return chunk, (_enc(str(chunk[-1]["id"])) if more else None)
