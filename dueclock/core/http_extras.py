"""Small response behaviours kept out of api.py: ETags for the invoice reads (T-123) and the export counter (T-126)."""
from __future__ import annotations

import hashlib
import math
import re
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.responses import Response

from .limits import MAX_RUPEES
from .metrics import REGISTRY

ETAG_PATHS = ("/v1/invoices", "/v1/invoices/{invoice_id}")


def _matches(header: str, tag: str) -> bool:
    """RFC 9110 weak comparison: any listed tag, with or without W/, or '*'."""
    return any(t in ("*", tag, tag[2:]) for t in (p.strip() for p in header.split(",")))


async def apply(request: Request, resp: Any) -> Any:            # Any: a streaming response from call_next, which has no public type
    route = getattr(request.scope.get("route"), "path", "")
    if request.method != "GET" or resp.status_code != 200:
        return resp
    if resp.headers.get("content-disposition", "").startswith("attachment"):
        REGISTRY.inc("dueclock_exports_total", {"route": route or "unmatched"})
    if route not in ETAG_PATHS:
        return resp
    body = b"".join([chunk async for chunk in resp.body_iterator])
    tag = 'W/"' + hashlib.sha256(body).hexdigest()[:32] + '"'          # weak: the same answer may also travel gzipped
    headers = {k: v for k, v in resp.headers.items() if k.lower() != "content-length"}
    headers["ETag"] = tag
    if _matches(request.headers.get("if-none-match", ""), tag):
        headers.pop("content-type", None)
        return Response(status_code=304, headers=headers)
    return Response(body, status_code=200, headers=headers)


def outermost(app: FastAPI, *names: str) -> None:
    """Move these HTTP middlewares outside all others (first name = outermost), so an early answer from a role check, a rate limit or a size cap still
    carries the request id and the baseline headers, and is counted."""
    def name(m: Any) -> str:
        return getattr(getattr(m, "kwargs", {}).get("dispatch"), "__name__", "")

    first = [m for n in names for m in app.user_middleware if name(m) == n]
    if len(first) != len(names):
        raise RuntimeError(f"middleware not found among {names}")
    app.user_middleware = first + [m for m in app.user_middleware if m not in first]


def form_amount(text: Optional[str]) -> float:
    """An amount typed into an owner form. Raises ValueError for text that is no number; infinity, not-a-number and anything beyond the database's range
    are also counted as refused (they once reached ``to_paise`` and ended as a 500)."""
    value = float(re.sub(r"(?i)^\s*(?:rs\.?|inr|₹)|/-\s*$|,", "", (text or "").strip()).strip())          # "₹1,00,000", "Rs 500", "2,000/-"
    if not math.isfinite(value) or abs(value) > MAX_RUPEES:
        REGISTRY.inc("dueclock_refused_amounts_total", {"source": "owner"})
        raise ValueError("amount out of range")
    return value
