"""Small response behaviours kept out of api.py: ETags for the invoice reads (T-123) and the export counter (T-126)."""
from __future__ import annotations

import hashlib

from fastapi import Request
from fastapi.responses import Response

from .metrics import REGISTRY

ETAG_PATHS = ("/v1/invoices", "/v1/invoices/{invoice_id}")


def _matches(header: str, tag: str) -> bool:
    """RFC 9110 weak comparison: any listed tag, with or without W/, or '*'."""
    return any(t in ("*", tag, tag[2:]) for t in (p.strip() for p in header.split(",")))


async def apply(request: Request, resp: Response) -> Response:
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
