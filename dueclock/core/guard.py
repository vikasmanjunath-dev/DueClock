"""Request guards for every route: body size cap, a per-address limit on anonymous form posts, and baseline response headers."""
from __future__ import annotations

from typing import Callable, Dict, List

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

BODY_LIMITS = (("/p/", 100_000), ("/exposure-scan", 2_000_000), ("/app/", 2_100_000), ("/v1/webhooks/", 1_000_000), ("/", 12_000_000))
PUBLIC_POSTS_PER_WINDOW, PUBLIC_WINDOW_S = 60, 600


def install_guards(app: FastAPI, *, public_base_url: str, now_fn: Callable) -> None:
    """Register before nothing else depends on order: the header step is added last so refusals carry the headers too."""
    posts: Dict[str, List[float]] = {}

    @app.middleware("http")
    async def public_post_limit(request: Request, call_next):
        if request.method == "POST" and request.url.path.startswith(("/p/", "/exposure-scan")):
            now = now_fn().timestamp()
            ip = request.client.host if request.client else "-"
            recent = [t for t in posts.get(ip, []) if t > now - PUBLIC_WINDOW_S]
            if len(recent) >= PUBLIC_POSTS_PER_WINDOW:
                posts[ip] = recent
                return JSONResponse({"detail": "too many requests, try again later"}, status_code=429, headers={"Retry-After": str(int(PUBLIC_WINDOW_S - (now - recent[0])) + 1)})
            posts[ip] = recent + [now]
            if len(posts) > 10000:                                  # bounded memory
                for k in [k for k, v in posts.items() if v[-1] <= now - PUBLIC_WINDOW_S] or list(posts)[:2000]:
                    posts.pop(k, None)
        return await call_next(request)

    @app.middleware("http")
    async def body_size_limit(request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH"):
            limit = next(n for prefix, n in BODY_LIMITS if request.url.path.startswith(prefix))
            cl = request.headers.get("content-length")
            if cl is None and request.headers.get("transfer-encoding") and not request.url.path.startswith("/v1/webhooks/"):
                return JSONResponse({"detail": "a declared Content-Length is required"}, status_code=411)
            if cl is not None and (not cl.isdigit() or int(cl) > limit):
                return JSONResponse({"detail": "request body too large"}, status_code=413)
            if cl is None and request.url.path.startswith("/v1/webhooks/"):          # streamed: count as it arrives
                chunks, size = [], 0
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        return JSONResponse({"detail": "request body too large"}, status_code=413)
                    chunks.append(chunk)
                request._body = b"".join(chunks)
        return await call_next(request)

    @app.middleware("http")
    async def baseline_headers(request: Request, call_next):
        resp = await call_next(request)
        h = resp.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()")
        if public_base_url.startswith("https") or request.url.scheme == "https":
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return resp
