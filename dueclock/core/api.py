"""FastAPI router for the core product (/v1). All routes are tenant-scoped by API key (header X-API-Key)."""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import time
import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from .csvsafe import cell as csv_cell
from . import http_extras, reqid
from .metrics import REGISTRY
from .envcfg import number
from .buyer_page import BIG as BUYER_BIG
from .buyer_page import render_notice_page, security_headers
from .clock import financial_year_end
from .coverage_doctor import diagnose
from .evaluation import evaluate_row, facts_from_row, owed_and_records
from . import certificate as _cert, evidence as _ev, rulings as _rulings_mod
from .ingest import ingest_sync, MAX_RECORDS
from .limits import BoundedDate
from .channels import channel_senders_from_env
from .messaging import MessageSender, sender_from_env
from .rates import RateTable
from . import clientip, jsonlog
from .reminders import ReminderEngine
from .store import ControlPlane, TenantStore, now_iso, to_paise, to_rupees
from .owner_ui import UiContext, mount_owner_ui
from .scan_ui import mount_scan
from .tokens import SessionSigner, TokenSigner, load_secret, same


MIN_CONNECTOR_VERSION = "0.1.0"


from .schemas import SupplierIn, TallyBatchIn, SettlementIn, WebhookIn, AdjustmentIn, EvidenceIn, ImpactIn, AgreementIn, DisputeResolveIn, SyncIn  # noqa: F401  (re-exported: the models moved to schemas.py)


def _d(text: Optional[str]) -> Optional[date]:
    return date.fromisoformat(text) if text else None


def invoice_view(row: Dict[str, Any], supplier: Optional[Dict[str, Any]], as_of: date, rates: RateTable) -> Dict[str, Any]:
    result = evaluate_row(row, supplier, as_of, rates)
    unposted = int(row.get("unposted_paise") or 0)
    effective = owed_and_records(row)[0]
    recorded = max(0, row["outstanding_paise"] - unposted - effective)        # entered by hand, not yet in Tally
    return {
        "id": row["id"], "invoice_number": row["invoice_number"], "invoice_date": row["invoice_date"], "buyer_id": row["buyer_id"],
        "buyer_name": row["buyer_name"], "amount": to_rupees(row["amount_paise"]), "outstanding": to_rupees(effective), "tally_outstanding": to_rupees(row["outstanding_paise"]), "unposted_payments": to_rupees(unposted), "recorded_not_in_tally": to_rupees(recorded),
        "status": row["status"], "written_agreement": bool(row["buyer_agreement"]), "clock": result.to_dict(),
        "coverage_doctor": diagnose(result.to_dict(), supplier),
    }


def _without_secrets(body: str) -> str:
    """What is kept for a replay: a one-time secret or key is shown once and never written down."""
    try:
        data = json.loads(body)
    except ValueError:
        return body
    if not isinstance(data, dict) or not any(k in data for k in ("secret", "api_key", "key", "new_key")):
        return body
    return json.dumps({k: None if k in ("secret", "api_key", "key", "new_key") else v for k, v in data.items()})


def ist_today(now: Optional[datetime] = None) -> date:
    """Today's date in India (IST). The server's own date is UTC on most hosts, which is a day behind in India from 18:30 to midnight UTC: interest days, due dates, digests and promise limits must follow the Indian calendar."""
    from .reminders import IST
    return (now or datetime.now(timezone.utc)).astimezone(IST).date()


from .buyer_routes import mount_buyer_routes  # noqa: E402  (it imports api lazily inside, so the cycle is harmless)
from .reminder_routes import mount_reminder_routes  # noqa: E402
from .bank_routes import mount_bank_routes  # noqa: E402


# Responses under these paths can hold names, amounts or keys: browsers and proxies must not keep a copy.
PRIVATE_PREFIXES = ("/v1/", "/app", "/p/", "/exposure-scan", "/admin")
PUBLIC_ASSETS = {"/app/manifest.webmanifest", "/app/pwa.js", "/app/sw.js", "/app/offline", "/app/icon-192.png", "/app/icon-512.png"}


def _transient_db_error(exc: BaseException) -> bool:
    import sqlite3
    if isinstance(exc, sqlite3.OperationalError) or (isinstance(exc, sqlite3.DatabaseError) and "malformed" in str(exc)):
        return True
    try:
        import psycopg2
        return isinstance(exc, (psycopg2.OperationalError, psycopg2.InterfaceError))
    except ImportError:
        return False


def create_core_app(
    data_dir: Optional[str] = None,
    control_db_url: Optional[str] = None,
    today_fn: Optional[Callable[[], date]] = None,
    rates: Optional[RateTable] = None,
    *,
    now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    public_base_url: Optional[str] = None,
    scan_url: str = "/exposure-scan",
    privacy_url: str = "",
    grievance_email: str = "support@dueclock.example",
    link_ttl_days: int = 90,
    show_interest: bool = False,
    token_secret: Optional[bytes] = None,
    sender: Optional[MessageSender] = None,
    wa_app_secret: Optional[str] = None,
    wa_verify_token: Optional[str] = None,
    sms_webhook_secret: Optional[str] = None,
    api_rate_per_min: Optional[int] = None,
    approved_languages=("en",),
    channel_senders: Optional[Dict[str, Any]] = None,
    max_sends_per_run: int = 200,
    auto_confirm_at: Optional[float] = None,
) -> FastAPI:
    today_fn = today_fn or ist_today
    data_dir = data_dir or os.environ.get("DUECLOCK_DATA_DIR", "./data")
    privacy_url = privacy_url or os.environ.get("DUECLOCK_PRIVACY_URL") or "/privacy"          # the notice itself is the operator's text
    public_base_url = (public_base_url or os.environ.get("DUECLOCK_PUBLIC_URL", "http://127.0.0.1:8100")).rstrip("/")
    signer = TokenSigner(token_secret or load_secret(data_dir))
    wa_app_secret = wa_app_secret or os.environ.get("DUECLOCK_WA_APP_SECRET")
    wa_verify_token = wa_verify_token or os.environ.get("DUECLOCK_WA_VERIFY_TOKEN")
    rates = rates or RateTable.default()
    control = ControlPlane(data_dir, control_db_url)
    control.secret = token_secret
    app = FastAPI(title="DueClock core", version="1.0.0")
    app.state.control = control
    engine = ReminderEngine(sender if sender is not None else sender_from_env(), signer, public_base_url=public_base_url, rates=rates, now_fn=now_fn,
                            channel_senders=channel_senders if channel_senders is not None else channel_senders_from_env(),
                            index_message=control.index_message, approved_languages=approved_languages, link_ttl_days=link_ttl_days,
                            max_sends_per_run=max_sends_per_run)
    app.state.engine = engine

    def tenant(request: Request, x_api_key: Optional[str] = Header(default=None)) -> TenantStore:
        found = control.authenticate_scoped(x_api_key, now_fn().isoformat(timespec="seconds"))
        if found is None:
            raise HTTPException(status_code=401, detail="invalid, expired, revoked or missing API key")
        ctx, scope = found
        path = request.url.path
        if scope == "connector" and not path.startswith("/v1/connector/"):
            raise HTTPException(status_code=403, detail="this key is limited to the Tally connector")
        if scope == "read" and request.method not in ("GET", "HEAD"):
            raise HTTPException(status_code=403, detail="this key is read-only")
        return control.store_for(ctx)

    rate_per_min = api_rate_per_min if api_rate_per_min is not None else number("DUECLOCK_API_RATE_PER_MIN")
    buckets: Dict[str, List[float]] = {}

    @app.middleware("http")
    async def response_extras(request: Request, call_next):
        return await http_extras.apply(request, await call_next(request))            # innermost: sees the uncompressed body

    @app.middleware("http")
    async def baseline_headers(request: Request, call_next):
        """Defaults for every response (API JSON and CSV downloads included): no content sniffing, no referrer, no device permissions, and HSTS once the site is served over https.
        Pages set stricter values of their own (CSP, frame denial); those are never overridden."""
        resp = await call_next(request)
        h = resp.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()")
        if request.url.path.startswith(PRIVATE_PREFIXES) and request.url.path not in PUBLIC_ASSETS:
            h.setdefault("Cache-Control", "no-store")
        if request.url.path.startswith(("/app", "/p/")):
            h.setdefault("X-Robots-Tag", "noindex")             # redirects, CSV and icons too, not only the HTML pages (T-127)
        if public_base_url.startswith("https") or request.url.scheme == "https":
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return resp

    public_posts: Dict[str, List[float]] = {}
    PUBLIC_POSTS_PER_WINDOW, PUBLIC_WINDOW_S = 60, 600
    app.state.public_posts = public_posts

    @app.middleware("http")
    async def public_post_limit(request: Request, call_next):
        """At most 60 form submissions per 10 minutes from one address on the public buyer and scan pages (in addition to the per-link limits): slows scripted abuse such as code-sending floods."""
        if request.method == "POST" and request.url.path.startswith(("/p/", "/exposure-scan")):
            now = now_fn().timestamp()
            ip = request.client.host if request.client else "-"
            recent = [t for t in public_posts.get(ip, []) if t > now - PUBLIC_WINDOW_S]
            if len(recent) >= PUBLIC_POSTS_PER_WINDOW:
                public_posts[ip] = recent
                METRICS.inc("dueclock_refused_requests_total", {"reason": "public_rate"})
                return JSONResponse({"detail": "too many requests, try again later"}, status_code=429, headers={"Retry-After": str(int(PUBLIC_WINDOW_S - (now - recent[0])) + 1)})
            public_posts[ip] = recent + [now]
            if len(public_posts) > 10000:                                  # bounded memory: forget addresses that have been quiet for a whole window
                for k in [k for k, v in public_posts.items() if not v or v[-1] <= now - PUBLIC_WINDOW_S]:
                    public_posts.pop(k, None)
                if len(public_posts) > 10000:                          # all still active (rotating addresses): drop the stalest fifth, not scan them on every request
                    for k in sorted(public_posts, key=lambda k: public_posts[k][-1])[:2000]:
                        public_posts.pop(k, None)
        return await call_next(request)

    reqid.install()

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        rid = reqid.new_id(request.headers.get("x-request-id", ""))
        request.state.request_id = rid                              # the 500 handler runs outside this middleware and reads it from here
        token = reqid.set_current(rid)
        try:
            resp = await call_next(request)
        finally:
            reqid.reset(token)
        resp.headers["X-Request-ID"] = rid
        return resp

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        """Anything unexpected: log it once with a short reference and answer with a generic message (never a stack trace, file path or customer data)."""
        ref = getattr(request.state, "request_id", None) or uuid.uuid4().hex[:10]
        reqid.set_current(ref)                                                                    # this handler runs outside the request middleware: log lines still carry the id          # the reference a user quotes is the request id, so support finds the log lines at once
        if _transient_db_error(exc):                                    # a locked or dropped database is "try again shortly", not a bug (B-047)
            logging.getLogger("dueclock.api").warning("database unavailable ref=%s %s %s: %s", ref, request.method, request.url.path, type(exc).__name__)
            if request.url.path.startswith(("/app", "/p/")) and "text/html" in request.headers.get("accept", ""):
                return HTMLResponse("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>Please try again</title></head><body><main><h1>Please try again in a minute</h1><p>The service is busy for a moment. Nothing was lost; reload this page shortly.</p></main></body></html>", status_code=503, headers={"Retry-After": "5", "Cache-Control": "no-store"})
            return JSONResponse({"detail": "temporarily unavailable, retry shortly", "reference": ref}, status_code=503, headers={"Retry-After": "5", "Cache-Control": "no-store"})
        logging.getLogger("dueclock.api").error("unhandled error ref=%s %s %s: %s", ref, request.method, request.url.path, type(exc).__name__, exc_info=exc)
        body = {"detail": "internal error", "reference": ref}
        if request.url.path.startswith(("/app", "/p/")) and "text/html" in request.headers.get("accept", ""):
            return HTMLResponse(f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>Request not completed</title><style>:root{{color-scheme:light dark}}.skip{{position:absolute;left:-999px}}.skip:focus{{left:8px;top:8px}}</style></head><body><a href=\"#m\" class=\"skip\">Skip to content</a><main id=\"m\"><h1>We could not complete your request</h1><p>The fault is on our side. Go back and check the page before trying a payment or change again. If it happens again, tell support the reference {ref}.</p></main></body></html>", status_code=500, headers={"Cache-Control": "no-store"})
        return JSONResponse(body, status_code=500, headers={"Cache-Control": "no-store"})

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        """422 with where and why, but never the offending value: a body of NaN or Infinity made FastAPI's own answer unserialisable (a 500), and echoing input back can reflect secrets (B-044)."""
        errs = [{"type": e.get("type"), "loc": [str(x) for x in e.get("loc", ())], "msg": str(e.get("msg", ""))[:300]} for e in exc.errors()[:50]]
        if any(e["loc"] and e["loc"][-1].endswith("amount") for e in errs):
            REGISTRY.inc("dueclock_refused_amounts_total", {"source": "api"})
        return JSONResponse({"detail": errs}, status_code=422, headers={"Cache-Control": "no-store"})

    @app.exception_handler(StarletteHTTPException)
    async def not_found_page(request: Request, exc: StarletteHTTPException):
        if exc.status_code in (404, 405) and request.method == "GET" and request.url.path.startswith(("/app/", "/p/")) and "text/html" in request.headers.get("accept", ""):
            from . import owner_pages
            from .buyer_page import security_headers
            return HTMLResponse(owner_pages.not_found_page(), status_code=exc.status_code, headers=owner_pages.owner_headers()) if request.url.path.startswith("/app/") else HTMLResponse(
                render_notice_page("Page not found", "Check the link, or ask your supplier to send it again."), status_code=exc.status_code, headers=security_headers())
        return await http_exception_handler(request, exc)

    def _unpublished(title: str, what: str) -> HTMLResponse:
        from .buyer_page import _shell, security_headers
        from .site_info import contact_line, operator_footer
        line = contact_line()
        body = (f'<h1>{title}</h1><div class="c"><p>{what}</p>' + (f"<p>Questions: {line}</p>" if line else "") + "</div>" + operator_footer())
        return HTMLResponse(_shell(f"{title} · DueClock", body), headers=security_headers())

    @app.get("/privacy", include_in_schema=False)
    def privacy_placeholder():
        return _unpublished("Privacy notice", "The privacy notice for this service has not been published yet. If a supplier sent you an invoice link, you can ask to see, correct or erase your details from the privacy link on that page.")

    @app.get("/terms", include_in_schema=False)
    def terms_placeholder():
        return _unpublished("Terms of service", "Terms of service for this service have not been published yet.")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        from .pwa import icon_png
        return Response(icon_png(48), media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/robots.txt", include_in_schema=False)
    def robots():
        return Response("User-agent: *\nDisallow: /app\nDisallow: /p/\nDisallow: /v1/\n", media_type="text/plain")

    BODY_LIMITS = (("/p/", 3 * 1024 * 1024), ("/exposure-scan", 3 * 1024 * 1024), ("/v1/webhooks/", 1024 * 1024), ("/app/", 12 * 1024 * 1024), ("/v1/", 25 * 1024 * 1024))     # 25 MB: a 5,000-record sync is about 3 MB, an evidence upload 7 MB as base64

    @app.middleware("http")
    async def body_size_limit(request: Request, call_next):
        """Refuse oversized or undeclared-size bodies on the public buyer pages, the owner screen and the API before anything reads them into memory."""
        if request.method in ("POST", "PUT", "PATCH"):
            for prefix, limit in BODY_LIMITS:
                if request.url.path.startswith(prefix):
                    cl = request.headers.get("content-length")
                    if cl is None and request.headers.get("transfer-encoding") and not request.url.path.startswith("/v1/webhooks/"):          # providers' callbacks may be streamed: size is still capped when declared
                        return JSONResponse({"detail": "a declared Content-Length is required"}, status_code=411)
                    if cl is not None and (not cl.isdigit() or int(cl) > limit):
                        METRICS.inc("dueclock_refused_requests_total", {"reason": "body_size"})
                        return JSONResponse({"detail": "request body too large"}, status_code=413)
                    if cl is None and request.url.path.startswith("/v1/webhooks/"):          # streamed: count as it arrives
                        chunks, size = [], 0
                        async for chunk in request.stream():
                            size += len(chunk)
                            if size > limit:
                                METRICS.inc("dueclock_refused_requests_total", {"reason": "body_size"})
                                return JSONResponse({"detail": "request body too large"}, status_code=413)
                            chunks.append(chunk)
                        request._body = b"".join(chunks)
                    break
        return await call_next(request)

    @app.middleware("http")
    async def api_rate_limit(request: Request, call_next):
        key = request.headers.get("x-api-key")
        path = request.url.path
        left = None
        if rate_per_min > 0 and key and path.startswith("/v1/") and not path.startswith(("/v1/webhooks/", "/v1/health", "/v1/ready", "/v1/cron", "/v1/metrics", "/v1/slo")):
            now = time.monotonic()                                  # real elapsed time, immune to the app's (possibly injected) clock
            tokens, last = buckets.get(hashlib.sha256(key.encode()).hexdigest(), [float(rate_per_min), now])
            tokens = min(float(rate_per_min), tokens + (now - last) * rate_per_min / 60.0)
            if tokens < 1.0:
                wait = max(1, int((1.0 - tokens) * 60.0 / rate_per_min) + 1)
                METRICS.inc("dueclock_refused_requests_total", {"reason": "rate_limit"})
                return JSONResponse({"detail": "rate limit exceeded"}, status_code=429, headers={"Retry-After": str(wait), "X-RateLimit-Limit": str(rate_per_min), "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(wait)})
            buckets[hashlib.sha256(key.encode()).hexdigest()] = [tokens - 1.0, now]
            left = tokens - 1.0
            if len(buckets) > 5000:                                 # bound memory: drop the stalest
                for k in sorted(buckets, key=lambda k: buckets[k][1])[:1000]:
                    buckets.pop(k, None)
        resp = await call_next(request)
        if left is not None:                                        # how much of the allowance is left, and in how many seconds it is full again (T-121)
            resp.headers["X-RateLimit-Limit"] = str(rate_per_min)
            resp.headers["X-RateLimit-Remaining"] = str(max(0, int(left)))
            resp.headers["X-RateLimit-Reset"] = str(max(0, int((rate_per_min - left) * 60.0 / rate_per_min + 0.999)))
        return resp

    from .metrics import REGISTRY as METRICS, evaluate as slo_evaluate

    @app.middleware("http")
    async def record_metrics(request: Request, call_next):
        t0 = time.monotonic()
        status = 500
        try:
            resp = await call_next(request)
            status = resp.status_code
            return resp
        finally:
            route = request.scope.get("route")
            tpl = getattr(route, "path", None) or "unmatched"                 # the template, never the real path: no tokens or ids in labels
            METRICS.inc("dueclock_http_requests_total", {"route": tpl, "status": f"{status // 100}xx"})
            METRICS.observe("dueclock_http_request_seconds", time.monotonic() - t0, {"route": tpl})
            jsonlog.request_line(request.method, tpl, status, time.monotonic() - t0)

    @app.middleware("http")
    async def idempotency(request: Request, call_next):
        """Idempotency-Key on writes (F-051): a retry of the same request with the same key returns the first answer instead of doing the work twice
        (a double adjustment, a second sync). Same key with a different request is refused; a call still running answers 409. Kept 24 hours, per API key."""
        key = request.headers.get("idempotency-key")
        api_key = request.headers.get("x-api-key")
        if not key or not api_key or request.method not in ("POST", "PUT", "PATCH", "DELETE") or not request.url.path.startswith("/v1/"):
            return await call_next(request)
        if control.authenticate_scoped(api_key, now_fn().isoformat(timespec="seconds")) is None:
            return await call_next(request)                      # the route refuses it; a revoked key must not be answered from memory, nor fill the table
        if len(key) > 200:
            return JSONResponse({"detail": "Idempotency-Key is longer than 200 characters"}, status_code=400)
        body = await request.body()
        scope = hashlib.sha256(api_key.encode()).hexdigest()
        req_hash = hashlib.sha256(request.method.encode() + b"|" + request.url.path.encode() + b"?" + request.url.query.encode() + b"|" + body).hexdigest()
        state, stored = control.idem_begin(scope, key, req_hash)
        if state == "mismatch":
            return JSONResponse({"detail": "this Idempotency-Key was already used for a different request"}, status_code=422)
        if state == "busy":
            return JSONResponse({"detail": "a request with this Idempotency-Key is still being processed"}, status_code=409, headers={"Retry-After": "1"})
        if state == "replay":
            return Response(stored["body"] or "", status_code=stored["status"], media_type=stored["content_type"], headers={"Idempotent-Replay": "true"})
        try:
            resp = await call_next(request)
        except BaseException:
            control.idem_forget(scope, key)
            raise
        ctype = resp.headers.get("content-type", "")
        if resp.status_code >= 500 or resp.status_code == 429 or not ctype.startswith(("application/json", "text/")):
            control.idem_forget(scope, key)                       # a failure or an unstorable answer must stay retryable
            return resp
        raw = b"".join([c async for c in resp.body_iterator])
        control.idem_finish(scope, key, resp.status_code, _without_secrets(raw.decode("utf-8", "replace")), ctype)
        headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-length",)}
        return Response(raw, status_code=resp.status_code, headers=headers)

    @app.middleware("http")
    async def buyer_text_size(request: Request, call_next):
        """Larger text on buyer pages: ?size=large|normal (the A+ link) sets a plain preference cookie, which later pages honour. No account, no secret."""
        if not request.url.path.startswith("/p/"):
            return await call_next(request)
        q = request.query_params.get("size")
        BUYER_BIG.set((q == "large") if q in ("large", "normal") else request.cookies.get("dc_size") == "large")
        resp = await call_next(request)
        if q in ("large", "normal"):
            resp.set_cookie("dc_size", q, max_age=31536000, path="/p/", samesite="lax", httponly=True, secure=request.url.scheme == "https")
        return resp

    @app.middleware("http")
    async def compress_public(request: Request, call_next):
        """gzip for buyer pages, the public scan and the JSON API: the saving matters on a slow mobile connection. Not for the owner screen, whose pages carry a
        CSRF token (compressing pages that mix secrets with reflected text invites BREACH-style attacks)."""
        resp = await call_next(request)
        path = request.url.path
        if (not path.startswith(("/p/", "/v1/", "/exposure-scan")) or "gzip" not in request.headers.get("accept-encoding", "") or resp.headers.get("content-encoding")
                or not resp.headers.get("content-type", "").startswith(("text/", "application/json"))):
            return resp
        body = b"".join([chunk async for chunk in resp.body_iterator])
        headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-length", "content-encoding")}
        if len(body) >= 600:
            import gzip
            body = gzip.compress(body, compresslevel=6, mtime=0)
            headers["content-encoding"] = "gzip"
        headers["vary"] = "Accept-Encoding"
        return Response(body, status_code=resp.status_code, headers=headers)

    def _view_metrics():
        """This process's metrics, or with DUECLOCK_METRICS_MULTIPROC=1 the combined view of every process that publishes to the data directory."""
        if os.environ.get("DUECLOCK_METRICS_MULTIPROC") != "1":
            return METRICS
        from . import metrics as _m
        folder = os.path.join(data_dir, "metrics")
        _m.publish(METRICS, folder, "web", os.getpid())
        return _m.aggregate(METRICS, folder, "web", os.getpid())

    def _metrics_auth(authorization: Optional[str]) -> None:
        secret = os.environ.get("DUECLOCK_METRICS_TOKEN")
        if not secret:
            raise HTTPException(status_code=404, detail="not found")           # off unless a token is configured
        if not same((authorization or "").removeprefix("Bearer ").strip(), secret):
            raise HTTPException(status_code=401, detail="metrics token missing or wrong")

    @app.get("/v1/metrics", include_in_schema=False)
    def metrics_text(authorization: Optional[str] = Header(default=None)) -> Response:
        """Prometheus text format. Needs DUECLOCK_METRICS_TOKEN (Authorization: Bearer ...); 404 when it is not set."""
        _metrics_auth(authorization)
        return Response(_view_metrics().render(), media_type="text/plain; version=0.0.4")

    @app.get("/v1/slo", include_in_schema=False)
    def slo_status(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
        """Which SLO alerts are firing now (same token as /v1/metrics)."""
        _metrics_auth(authorization)
        alerts = slo_evaluate(_view_metrics(), time.time())
        return {"status": "degraded" if alerts else "ok", "alerts": alerts}

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse(scan_url, status_code=307)      # public front door: the no-login exposure scan

    @app.head("/v1/health", include_in_schema=False)          # uptime monitors often send HEAD
    @app.get("/v1/health")
    def health() -> Dict[str, Any]:
        return {"status": "ok", "rate_table_confirmed": rates.fully_confirmed}

    @app.get("/v1/cron/reminders")
    def cron_reminders(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
        """Serverless hosts (Vercel) call this on a schedule instead of running the in-process scheduler. Protected by DUECLOCK_CRON_SECRET
        (Vercel sends it as `Authorization: Bearer <CRON_SECRET>`). Safe to call twice: each reminder step is claimed by a UNIQUE row."""
        secret = os.environ.get("DUECLOCK_CRON_SECRET") or os.environ.get("CRON_SECRET")
        if not secret or not same((authorization or "").removeprefix("Bearer ").strip(), secret):
            raise HTTPException(status_code=401, detail="cron secret missing or wrong")
        from .scheduler import ReminderScheduler
        return ReminderScheduler(control, engine).run_once()

    @app.head("/v1/ready", include_in_schema=False)
    @app.get("/v1/ready")
    def ready() -> Any:
        """Readiness for load balancers: is the control database reachable? (/v1/health only says the process is up.)"""
        try:
            control.db.one("SELECT 1 AS x")
        except Exception:                                    # noqa: BLE001
            return JSONResponse({"status": "unavailable"}, status_code=503)
        last = METRICS.gauge("dueclock_scheduler_last_run_timestamp")
        return {"status": "ready", "scheduler_last_run_age_s": None if last is None else max(0, int(time.time() - last)), "build": os.environ.get("DUECLOCK_BUILD_ID") or os.environ.get("SOURCE_VERSION") or os.environ.get("VERCEL_GIT_COMMIT_SHA") or "dev"}

    @app.put("/v1/supplier")
    def put_supplier(body: SupplierIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        payload = body.model_dump()
        payload["udyam_registration_date"] = body.udyam_registration_date.isoformat() if body.udyam_registration_date else None
        from .validate import clean_supplier
        clean, errors = clean_supplier(payload, today_fn(), strict=False)
        if errors:
            raise HTTPException(status_code=422, detail=errors)
        store.set_supplier(clean)
        return {"status": "saved"}

    @app.post("/v1/impact")
    def impact(body: ImpactIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """What would change in my open invoices if these rates or rulings were adopted? Nothing is saved."""
        from .impact import Config, compare
        from .rates import RateEntry
        cur_rl = _rulings_mod.current()
        try:
            new_rates = RateTable([RateEntry(date.fromisoformat(str(r["effective_from"])), float(r["bank_rate_pct"]), True) for r in body.rates], rates.verified_through) if body.rates else rates
            new_rl = _rulings_mod.Rulings(**{**{k: v for k, v in __import__("dataclasses").asdict(cur_rl).items()}, **(body.rulings or {}), "reviewer": cur_rl.reviewer or "proposal", "reviewed_on": cur_rl.reviewed_on or "proposal"})
            new_rl.validate()
        except (ValueError, KeyError, TypeError) as e:
            raise HTTPException(status_code=422, detail=f"invalid proposal: {e}")
        supplier = store.get_supplier()
        items = []
        for row in store.list_invoices(include_paid=False):
            facts, sup = facts_from_row(row, supplier)
            items.append((f"{row['buyer_name']} / {row['invoice_number']}", facts, sup))
        return compare(items, Config(rates, cur_rl), Config(new_rates, new_rl), body.as_of or today_fn())

    def _dispute_stats(store: TenantStore) -> Dict[str, Any]:
        from . import disputes as DP
        return DP.stats(store.dispute_events(), now_fn())

    def _analytics(store: TenantStore, as_of: date) -> Dict[str, Any]:
        from . import analytics as A
        supplier = store.get_supplier()
        rows = store.list_invoices(include_paid=True)
        views = [invoice_view(r, supplier, as_of, rates) for r in rows]
        open_rows = [r for r in rows if r["status"] != "PAID" and r["outstanding_paise"] > 0]
        items = []
        for r in open_rows + [x for x in rows if x not in open_rows and x.get("adjustments")]:          # settled bills with dated payments, for the last year end
            f, sp = facts_from_row(r, supplier)
            items.append({"label": f"{r['buyer_name']} / {r['invoice_number']}", "buyer": r["buyer_name"], "facts": f, "supplier": sp})
        return {"as_of": as_of.isoformat(), "ageing": A.ageing(views), "dso_90_days": A.dso(views, as_of), "concentration": A.concentration(views), "league": A.league(views),
                "year_end": A.year_end_plan(items, as_of, rates), "anomalies": store.list_anomalies(), "forecast": _forecast(store, as_of),
                "disputes": _dispute_stats(store)}
    app.state.analytics = _analytics

    def _report(store: TenantStore, as_of: date, company: str) -> Dict[str, Any]:
        from . import report as R
        supplier = store.get_supplier()
        views = [invoice_view(r, supplier, as_of, rates) for r in store.list_invoices(include_paid=False)]
        return R.build(company or (supplier or {}).get("business_name") or "Your business", as_of.isoformat(), _analytics(store, as_of), views, rates, len(store.list_anomalies()))

    def _clock_curve(store: TenantStore, row: Dict[str, Any], as_of: date):
        from .charts import clock_series
        from .clock import evaluate
        facts, sup = facts_from_row(row, store.get_supplier())
        res = evaluate(facts, sup, as_of, rates, rulings=_rulings_mod.current())
        if not res.covered or res.outstanding <= 0:
            return None
        pts, today_off, rests = clock_series(lambda d: evaluate(facts, sup, d, rates, rulings=_rulings_mod.current()).interest, res.due_date, as_of)
        return pts, today_off, rests
    app.state.clock_curve = _clock_curve

    @app.get("/v1/report")
    def report(as_of: Optional[BoundedDate] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """The board report as data: headline numbers, ageing, buyers, year-end position, top overdue invoices and the basis (rule set, rates, rulings)."""
        return _report(store, as_of or today_fn(), "")

    def _payment_model(store: TenantStore, as_of: date):
        """History of how late each buyer actually paid (exact dates from bank matches and recorded adjustments; the day a Tally balance dropped is a guess)."""
        from . import predict as PR
        supplier, obs, approx = store.get_supplier(), [], 0
        for r in store.list_invoices(include_paid=True):
            if not (r["status"] == "PAID" or r["outstanding_paise"] <= 0):
                continue
            adj = r.get("adjustments") or []
            paid_on = max((a["event_date"] for a in adj), default=(r.get("updated_at") or "")[:10])
            if not paid_on:
                continue
            exact = bool(adj) and not any(a.get("approximate") for a in adj)
            approx += 0 if exact else 1
            due = evaluate_row(r, supplier, as_of, rates).due_date
            obs.append(PR.Obs(r["buyer_id"], (date.fromisoformat(paid_on) - due).days, exact))
        return PR.Model(obs), len(obs), approx
    app.state.payment_model = _payment_model

    def _predictions(store: TenantStore, as_of: date) -> Dict[str, Any]:
        from . import predict as PR
        model, n, approx = _payment_model(store, as_of)
        supplier, out = store.get_supplier(), []
        for r in store.list_invoices(include_paid=False):
            res = evaluate_row(r, supplier, as_of, rates)
            if res.outstanding <= 0:
                continue
            p = PR.predict(model, r["buyer_id"], res.overdue_days)
            d = lambda days: (res.due_date + timedelta(days=days)).isoformat()
            out.append({"invoice_id": r["id"], "invoice": f"{r['buyer_name']} / {r['invoice_number']}", "outstanding": res.outstanding, "due_date": res.due_date.isoformat(),
                        "expected_pay_date": d(p.expected_late_days), "range": [d(p.low_late_days), d(p.high_late_days)], "expected_late_days": p.expected_late_days,
                        "p_pay_within_14_days": p.p_14, "p_pay_within_30_days": p.p_30, "based_on_buyer_invoices": p.buyer_obs, "based_on_all_invoices": p.portfolio_obs, "method": p.method, "note": p.note})
        return {"as_of": as_of.isoformat(), "history_invoices": n, "history_with_guessed_dates": approx, "predictions": out,
                "caveat": "Based on how late this buyer paid before. It is an estimate for planning, not a promise; dates guessed from Tally balance drops make it less sharp."}
    app.state.predictions = _predictions

    def _promise_stats(store: TenantStore, today: date) -> Dict[str, Dict[str, Any]]:
        from . import promises as PM
        rows = {r["id"]: r for r in store.list_invoices(include_paid=True)}
        paid: Dict[str, Optional[date]] = {}
        for r in rows.values():
            if r["status"] == "PAID" or r["outstanding_paise"] <= 0:
                d = max((a["event_date"] for a in (r.get("adjustments") or [])), default=(r.get("updated_at") or "")[:10])
                paid[r["id"]] = date.fromisoformat(d) if d else None
        proms = []
        for ev in store.promise_events():
            r = rows.get(ev["invoice_id"])
            try:
                proms.append({"invoice_id": ev["invoice_id"], "buyer_id": r["buyer_id"], "promised_on": date.fromisoformat(ev["payload"]["date"]), "made_on": date.fromisoformat(ev["at"][:10])})
            except (KeyError, TypeError, ValueError):
                continue
        return PM.by_buyer(proms, paid, today)
    app.state.promise_stats = _promise_stats

    def _forecast(store: TenantStore, as_of: date) -> Dict[str, Any]:
        from . import forecast as FC
        model, n, approx = _payment_model(store, as_of)
        supplier, items, ps = store.get_supplier(), [], _promise_stats(store, as_of)
        for r in store.list_invoices(include_paid=False):
            res = evaluate_row(r, supplier, as_of, rates)
            if res.outstanding > 0:
                items.append({"promise_p": ps.get(r["buyer_id"], {}).get("p_keep", FC.PROMISE_KEPT), "outstanding": res.outstanding, "due_date": res.due_date, "overdue_days": res.overdue_days, "buyer_id": r["buyer_id"],
                              "promised_date": date.fromisoformat(r["promised_date"]) if r.get("promised_date") else None})
        out = FC.forecast(items, model, as_of)
        out["history_invoices"] = n
        out["history_with_guessed_dates"] = approx
        return out
    app.state.forecast = _forecast

    @app.get("/v1/forecast")
    def forecast(as_of: Optional[BoundedDate] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Expected collections for the next 13 weeks with a 10th-90th percentile range."""
        return _forecast(store, as_of or today_fn())

    def _onboarding(store: TenantStore) -> Dict[str, Any]:
        from . import onboarding as OB
        return OB.build(store.onboarding_facts(), store.get_supplier(), engine.sender is not None or bool(engine.channel_senders), store.get_setting("reminders_paused") == "1")
    app.state.onboarding = _onboarding

    @app.get("/v1/onboarding")
    def onboarding(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """First-day checklist computed from real state: what is done, what is next."""
        return _onboarding(store)

    @app.get("/v1/packs")
    def packs_list(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Industry presets and the one chosen for this business."""
        from . import packs as PK
        return {"packs": PK.listing(), "current": PK.current(store)}

    @app.put("/v1/packs/{pack_id}")
    def packs_choose(pack_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        from . import packs as PK
        try:
            return PK.apply(store, pack_id, "seller")
        except ValueError:
            raise HTTPException(status_code=404, detail="unknown industry pack")

    def _question_items(store: TenantStore, today: date) -> list:
        sup = store.get_supplier()
        out = []
        for r in store.list_invoices(include_paid=False):
            v = invoice_view(r, sup, today, rates)
            c = v["clock"]
            out.append({"id": r["id"], "number": r["invoice_number"], "buyer": r["buyer_name"], "buyer_id": r["buyer_id"], "outstanding": v["outstanding"], "overdue_days": c["overdue_days"],
                        "days_remaining": c["days_remaining"], "interest": c["interest"], "covered": c["covered"], "status": r["status"], "promised": r.get("promised_date")})
        return out
    app.state.question_items = _question_items

    @app.get("/v1/ask")
    def ask(q: str = Query(max_length=300), prev: str = Query(default="", max_length=300), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Plain-language questions answered from fixed read-only intents over this business's invoices, with the invoices cited (see questions.py)."""
        from .questions import answer
        return answer(q, _question_items(store, today_fn()), prev or None)

    def _bench_metrics(store: TenantStore):
        from . import analytics as A, benchmarks as B
        today, sup = today_fn(), store.get_supplier()
        views = [invoice_view(r, sup, today, rates) for r in store.list_invoices(include_paid=True)]
        return B.business_metrics([v for v in views if v["status"] != "PAID"], A.dso(views, today))

    def _benchmarks(store: TenantStore) -> Dict[str, Any]:
        from . import benchmarks as B, packs as PK
        shared = store.get_setting("benchmark_share") == "1"
        pk = PK.current(store)
        data = B.collect(control, _bench_metrics, state_path=(os.path.join(data_dir, "benchmark_release.json") if B.release_mode() == "monthly" else None)) if shared and pk else {"k": B.K, "published": {}, "held_back": []}
        grp = data["published"].get(pk["id"]) if pk else None
        return {"sharing": shared, "industry": pk["name"] if pk else None, "k": B.K, "group": ({"businesses": grp["businesses"]} if grp else None),
                "comparison": B.compare(_bench_metrics(store), grp) if shared and grp else [],
                "note": None if shared and grp else ("Turn on sharing and choose an industry preset to compare." if not (shared and pk) else f"Not enough businesses share in your industry yet (at least {B.K} are needed before anything is shown).")}
    app.state.benchmarks = _benchmarks

    @app.get("/v1/benchmarks")
    def benchmarks(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Your collection numbers against your industry's median and quartiles; shown only to businesses that share theirs, and only when 10 or more do."""
        return _benchmarks(store)

    @app.put("/v1/benchmarks/sharing")
    def benchmarks_sharing(enabled: bool, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        store.set_setting("benchmark_share", "1" if enabled else "0")
        store.audit("seller", "settings.benchmark_share", "on" if enabled else "off")
        from . import benchmarks as B
        B._cache["data"] = None
        return {"sharing": enabled}

    def _treds_items(store: TenantStore, today: date) -> list:
        sup = store.get_supplier()
        problems = {a["invoice_id"] for a in store.list_anomalies() if a["kind"].startswith("EWB_")}
        out = []
        for r in store.list_invoices(include_paid=False):
            if r["outstanding_paise"] <= 0:
                continue
            v = invoice_view(r, sup, today, rates)
            if v["outstanding"] <= 0:                  # matched or recorded as paid, not yet in Tally: nothing left to discount
                continue
            buyer = store.get_buyer(r["buyer_id"]) or {}
            out.append({"id": r["id"], "invoice_number": r["invoice_number"], "buyer": r["buyer_name"], "buyer_gstin": buyer.get("gstin"), "invoice_date": r["invoice_date"], "delivery_date": r.get("delivery_date"),
                        "due_date": v["clock"]["due_date"], "outstanding": v["outstanding"], "amount": v["amount"], "status": r["status"], "acceptance_date": r.get("acceptance_date"),
                        "evidence_kinds": sorted({e["kind"] for e in store.list_evidence(r["id"])}), "open_problems": r["id"] in problems})
        return out
    app.state.treds_items = _treds_items

    @app.get("/v1/treds/eligibility")
    def treds_eligibility(min_amount: float = Query(default=10000.0, ge=0), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Which open invoices look ready for a TReDS platform and why the rest are not. Not verified against any platform."""
        from . import treds as TR
        sup = store.get_supplier() or {}
        res = [{"invoice": i["invoice_number"], "invoice_id": i["id"], "buyer": i["buyer"], "outstanding": i["outstanding"], **TR.assess(i, sup, today_fn(), min_amount=min_amount)} for i in _treds_items(store, today_fn())]
        return {"eligible": sum(r["eligible"] for r in res), "total": len(res), "invoices": res}

    @app.get("/v1/treds/package.zip")
    def treds_package(min_amount: float = Query(default=10000.0, ge=0), store: TenantStore = Depends(tenant)) -> Response:
        from . import treds as TR
        store.audit("seller", "treds.package", f"min {min_amount:g}")
        return Response(TR.package(_treds_items(store, today_fn()), store.get_supplier() or {}, today_fn(), min_amount=min_amount), media_type="application/zip",
                        headers={**security_headers(), "Content-Disposition": 'attachment; filename="treds-package.zip"'})

    @app.get("/v1/predictions")
    def predictions(as_of: Optional[BoundedDate] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """When each open invoice is likely to be paid, from the buyer's own payment history (see predict.py)."""
        return _predictions(store, as_of or today_fn())

    def _worklist(store: TenantStore, today: date, limit: int = 15) -> Dict[str, Any]:
        from datetime import time as _time
        from . import worklist as W
        from . import disputes as DP
        from .cadence_plan import plan
        supplier = store.get_supplier()
        now_local = datetime.combine(today, _time(10, 30))                  # a normal sending hour, so quiet hours do not hide a due step
        items = []
        from . import predict as PR
        model, _, _ = _payment_model(store, today)
        ps = _promise_stats(store, today)
        from .buyer_record import latest_contacts
        contacts = latest_contacts(store)
        for r in store.list_invoices(include_paid=False):
            res = evaluate_row(r, supplier, today, rates)
            if res.outstanding <= 0:
                continue
            pr = PR.predict(model, r["buyer_id"], res.overdue_days)
            opted = bool(r.get("opt_in_at")) and not r.get("opted_out_at")
            promised = date.fromisoformat(r["promised_date"]) if r.get("promised_date") else None
            dec = plan(res, [e["step"] for e in store.events_for_steps(r["id"])], opted_in=opted, now=now_local, paused=bool(r["paused"]), disputed=r["status"] == "DISPUTED", promised_date=promised)
            fye = evaluate_row(r, supplier, financial_year_end(today), rates)
            items.append({"invoice": f"{r['buyer_name']} / {r['invoice_number']}", "invoice_id": r["id"], "buyer_id": r["buyer_id"], "buyer": r["buyer_name"], "outstanding": res.outstanding, "overdue_days": res.overdue_days,
                          "days_remaining": res.days_remaining, "daily_interest": (res.outstanding * res.annual_interest_rate_pct / 100 / 365) if res.covered and res.is_overdue else 0.0,
                          "covered": res.covered, "status": r["status"], "promised_date": promised, "opted_in": opted, "today": today, "year_end_risk": res.covered and fye.is_overdue and not res.is_overdue,
                          "dispute_days": DP.age_days(store.events_for_invoice(r["id"]), now_fn()) if r["status"] == "DISPUTED" else None,
                          "dispute_files": sum(1 for x in store.list_evidence(r["id"]) if x["kind"] == "BUYER") if r["status"] == "DISPUTED" else 0,
                          "decision": {"action": dec.action, "step": dec.step, "reason": dec.reason}, **contacts.get(r["buyer_id"], {}),
                          "pattern": f"usually pays about {pr.expected_late_days} days after the due date (from {pr.buyer_obs} past invoices)" if pr.buyer_obs >= 3 and pr.expected_late_days >= 10 else "",
                          "promise_note": (f"kept {ps[r['buyer_id']]['kept']} of {ps[r['buyer_id']]['kept'] + ps[r['buyer_id']]['broken']} past promises" if r["buyer_id"] in ps and ps[r["buyer_id"]]["kept"] + ps[r["buyer_id"]]["broken"] >= 2 else "")})
        return W.build(items, limit)
    app.state.worklist = _worklist

    def _digest(store: TenantStore, today: date) -> Dict[str, Any]:
        from . import digest as DG
        supplier = store.get_supplier()
        views = [invoice_view(r, supplier, today, rates) for r in store.list_invoices(include_paid=False)]
        from . import disputes as DP
        ages = [a for a in (DP.age_days(store.events_for_invoice(v["id"]), now_fn()) for v in views if v["status"] == "DISPUTED") if a is not None]
        return DG.build((supplier or {}).get("business_name") or "Your business", today, _worklist(store, today, 5), views, len(store.list_approvals("pending")), len(store.list_anomalies()), public_base_url, dispute_ages=ages, privacy_due=sum(1 for r in store.list_privacy_requests("open") if r["due_at"][:10] <= (today + timedelta(days=3)).isoformat()))
    app.state.digest = _digest

    @app.get("/v1/digest")
    def digest(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Today's digest as it would be emailed (subject, text, totals)."""
        return {**_digest(store, today_fn()), "enabled": store.get_setting("digest_enabled") == "1"}

    @app.put("/v1/digest")
    def digest_switch(enabled: bool, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        store.set_setting("digest_enabled", "1" if enabled else "0")
        store.audit("seller", "settings.digest", "on" if enabled else "off")
        return {"enabled": enabled}

    @app.get("/v1/receivables.csv")
    def receivables_csv(store: TenantStore = Depends(tenant)) -> Response:
        """Every open invoice as a spreadsheet-ready CSV."""
        from . import digest as DG
        supplier = store.get_supplier()
        return Response(DG.receivables_csv([invoice_view(r, supplier, today_fn(), rates) for r in store.list_invoices(include_paid=False)]), media_type="text/csv",
                        headers={**security_headers(), "Content-Disposition": 'attachment; filename="receivables.csv"'})

    # ---------------- Tally voucher files for the accountant to import by hand (see tally_vouchers.py): off unless DUECLOCK_TALLY_EXPORT=1
    def _tally_on() -> None:
        from . import tally_vouchers as TV
        if not TV.enabled(os.environ):
            raise HTTPException(status_code=404, detail="Tally voucher files are switched off (set DUECLOCK_TALLY_EXPORT=1 to enable them)")

    def _tally_rows(store: TenantStore, as_of: date) -> List[Dict[str, Any]]:
        from . import tally_vouchers as TV
        supplier = store.get_supplier()
        return TV.propose([invoice_view(r, supplier, as_of, rates) for r in store.list_invoices(include_paid=False)], store.tally_exported_paise(), as_of.isoformat())

    @app.get("/v1/tally/interest-vouchers/preview")
    def tally_preview(as_of: Optional[BoundedDate] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Dry run: the interest vouchers that WOULD be proposed, nothing recorded and nothing written anywhere."""
        _tally_on()
        rows = _tally_rows(store, as_of or today_fn())
        return {"as_of": (as_of or today_fn()).isoformat(), "vouchers": [{**r, "amount": r["amount_paise"] / 100} for r in rows], "total": sum(r["amount_paise"] for r in rows) / 100,
                "note": "Computed for review. Import on a test company first; whether and how to book interest is for your accountant."}

    @app.post("/v1/tally/interest-vouchers")
    def tally_create(body: TallyBatchIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Record a batch and return its id; download the file from /v1/tally/batches/{id}/vouchers.xml. Needs confirm=true (the preview is the dry run)."""
        from . import tally_vouchers as TV
        _tally_on()
        try:
            TV.check_names(body.company, body.debit_ledger, body.credit_ledger)
        except ValueError as ex:
            raise HTTPException(status_code=422, detail=str(ex))
        if not body.confirm:
            raise HTTPException(status_code=422, detail="confirm must be true; read /v1/tally/interest-vouchers/preview first")
        as_of = body.as_of or today_fn()
        rows = _tally_rows(store, as_of)
        if not rows:
            raise HTTPException(status_code=409, detail="no new interest to hand over")
        bid_hint = uuid.uuid4().hex
        rows = [{**r, "remote_id": TV.remote_id(bid_hint, r["invoice_id"])} for r in rows]
        bid = store.add_tally_batch("interest", as_of.isoformat(), body.company, body.debit_ledger, body.credit_ledger, rows, "api", bid_hint)
        return {"batch_id": bid, "vouchers": len(rows), "total": sum(r["amount_paise"] for r in rows) / 100, "file": f"/v1/tally/batches/{bid}/vouchers.xml"}

    @app.get("/v1/tally/batches")
    def tally_batches(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        _tally_on()
        return {"batches": [{k: b[k] for k in ("id", "kind", "as_of", "company", "dr_ledger", "cr_ledger", "created_by", "created_at", "reversed_at", "vouchers")} | {"total": b["total_paise"] / 100} for b in store.list_tally_batches()]}

    def _tally_file(store: TenantStore, batch_id: str, reverse: bool) -> Response:
        from . import tally_vouchers as TV
        b = store.get_tally_batch(batch_id)
        if b is None:
            raise HTTPException(status_code=404, detail="no such batch")
        name = ("reverse-" if reverse else "") + f"dueclock-{batch_id[:8]}.xml"
        return Response((TV.reverse_xml(b) if reverse else TV.create_xml(b)).encode("utf-8"), media_type="application/xml", headers={**security_headers(), "Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/v1/tally/batches/{batch_id}/vouchers.xml")
    def tally_file(batch_id: str, store: TenantStore = Depends(tenant)) -> Response:
        _tally_on()
        return _tally_file(store, batch_id, False)

    @app.post("/v1/tally/batches/{batch_id}/reverse")
    def tally_reverse(batch_id: str, store: TenantStore = Depends(tenant)) -> Response:
        """Marks the batch reversed (its interest is proposed again next time) and returns the file that deletes exactly its vouchers. Import it only if the batch was imported."""
        _tally_on()
        if store.get_tally_batch(batch_id) is None:
            raise HTTPException(status_code=404, detail="no such batch")
        store.reverse_tally_batch(batch_id, "api")
        return _tally_file(store, batch_id, True)

    @app.get("/v1/disputes/summary")
    def disputes_summary(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """How many disputes were raised, how they ended, how long they took and what is still open: counts and days only."""
        return _dispute_stats(store)

    @app.get("/v1/worklist")
    def worklist(limit: int = Query(default=15, ge=1, le=100), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Who to chase today, in order, with the reason for each."""
        return _worklist(store, today_fn(), limit)

    @app.get("/v1/anomalies")
    def list_anomalies(status: str = Query(default="open", pattern="^(open|dismissed)$"), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Data-quality findings on what Tally sent (changed amounts, reversed payments, duplicates, back-dated entries). Prompts to look, not verdicts."""
        from .anomalies import KINDS
        return {"anomalies": [{**a, "meaning": KINDS.get(a["kind"], "")} for a in store.list_anomalies(status)]}

    @app.post("/v1/anomalies/{anomaly_id}/dismiss")
    def dismiss_anomaly(anomaly_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if not store.dismiss_anomaly(anomaly_id, "api"):
            raise HTTPException(status_code=404, detail="no open finding with that id")
        return {"status": "dismissed"}

    @app.get("/v1/analytics")
    def analytics(as_of: Optional[BoundedDate] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Ageing, DSO, buyer concentration, buyer league table and the year-end (Section 43B(h)) position of every open invoice."""
        return _analytics(store, as_of or today_fn())

    # ---------------- outbound webhooks (see webhooks.py)
    @app.post("/v1/webhook-endpoints")
    def create_webhook(body: WebhookIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Register a URL to receive signed events. The secret is shown once; verify each call with X-DueClock-Signature."""
        from . import webhooks as W
        if not store.flag("webhooks"):
            raise HTTPException(status_code=404, detail="webhooks are not enabled for this account")
        bad = [x for x in body.events if x not in W.EVENTS and x != "*"]
        why = W.validate_url(body.url)
        if bad or why or len(store.list_webhook_endpoints()) >= 10:
            raise HTTPException(status_code=422, detail=why or (f"unknown events: {', '.join(bad)}; known: {', '.join(W.EVENTS)}" if bad else "at most 10 endpoints"))
        out = store.add_webhook_endpoint(body.url, body.events)
        store.audit("api", "webhook.create", f"{out['id']} {body.url}")
        return out

    @app.get("/v1/webhook-endpoints")
    def list_webhooks(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        from . import webhooks as W
        return {"endpoints": store.list_webhook_endpoints(), "events": list(W.EVENTS)}

    @app.delete("/v1/webhook-endpoints/{endpoint_id}")
    def delete_webhook(endpoint_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if not store.delete_webhook_endpoint(endpoint_id):
            raise HTTPException(status_code=404, detail="endpoint not found")
        store.audit("api", "webhook.delete", endpoint_id)
        return {"status": "deleted"}

    @app.post("/v1/webhook-endpoints/test")
    def test_webhook(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Queue a webhook.test event to every endpoint subscribed to it (or to all events)."""
        return {"queued": store.emit("webhook.test", {"message": "hello from DueClock"})}

    @app.post("/v1/webhook-deliveries/run")
    def run_webhooks(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Deliver due events now (the scheduler does this hourly)."""
        from . import webhooks as W
        return W.deliver_due(store, now_fn())

    @app.get("/v1/webhook-deliveries")
    def webhook_deliveries(status: Optional[str] = Query(default=None, pattern="^(pending|sent|dead)$"), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        return {"deliveries": store.list_webhook_deliveries(status)}

    @app.get("/v1/reminders/optimiser")
    def optimiser_report(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Does sending at each buyer's learned hour help? Compares the buyers who follow it with the buyers who keep the fixed schedule (see sendtime.py)."""
        from . import sendtime as ST
        if not store.flag("send_time_optimiser"):
            raise HTTPException(status_code=404, detail="the send-time optimiser is not enabled for this account")
        return {"enabled": store.get_setting("optimise_send_time") == "1", **ST.compare(store.read_history())}

    @app.put("/v1/reminders/optimiser")
    def optimiser_switch(on: bool = Query(...), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        store.set_setting("optimise_send_time", "1" if on else "0")
        store.audit("api", "settings.optimise_send_time", "on" if on else "off")
        return {"enabled": on}

    @app.get("/v1/flags")
    def list_flags(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Which optional features are on for this customer, and why (own override, environment, staged rollout or default)."""
        return {"flags": store.flag_report()}

    @app.put("/v1/flags/{name}")
    def put_flag(name: str, state: str = Query(..., pattern="^(on|off|default)$"), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        try:
            store.set_flag(name, state)
        except ValueError:
            raise HTTPException(status_code=404, detail="unknown flag")
        return {"flags": store.flag_report()}

    @app.get("/v1/migrations")
    def migration_status(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        from . import migrations
        return migrations.status(store.db)

    @app.get("/v1/audit/export")
    def audit_export(format: str = Query(default="json", pattern="^(json|csv)$"), store: TenantStore = Depends(tenant)):
        """Every audit entry with its chain hashes (for auditors). Verify the chain with /v1/audit/verify. In CSV, text that a spreadsheet would read as a formula gets a leading quote: recompute hashes from the JSON form."""
        rows = store.audit_export()
        if format == "json":
            return {"entries": rows, "chain": store.audit_verify()}
        import csv, io
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["seq", "at", "actor", "action", "detail", "prev_hash", "entry_hash"])
        for r in rows:
            w.writerow([r["seq"], r["at"], csv_cell(r["actor"]), r["action"], csv_cell(r["detail"]), r["prev_hash"], r["entry_hash"]])
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="audit.csv"'})

    @app.get("/v1/export/all.zip")
    def export_all(x_api_key: Optional[str] = Header(default=None)):
        """One zip of CSVs with everything the business owns (invoices, buyers incl. contacts, adjustments, bank credits, buyer events, audit log). Needs the full company key."""
        found = control.authenticate_scoped(x_api_key, now_fn().isoformat(timespec="seconds"))
        if found is None:
            raise HTTPException(status_code=401, detail="invalid, expired, revoked or missing API key")
        ctx, scope = found
        if scope != "full":
            raise HTTPException(status_code=403, detail="the full export needs the company's full key")
        from .export_all import build_zip
        store = control.store_for(ctx)
        store.audit("api", "data.export", "all.zip")
        return Response(build_zip(store, True, today_fn().isoformat()), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="dueclock_export.zip"', "Cache-Control": "no-store"})

    @app.get("/v1/audit/verify")
    def audit_verify(anchor: Optional[str] = None, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Checks the tamper-evident audit chain. Save ``head`` (as SEQ:HASH) somewhere else and pass it back as ?anchor= to detect a cut-back log."""
        from .auditchain import parse_anchor
        try:
            return store.audit_verify(parse_anchor(anchor) if anchor else None)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    @app.get("/v1/connector/ping")
    def ping(x_api_key: Optional[str] = Header(default=None)) -> Dict[str, Any]:
        found = control.authenticate_scoped(x_api_key, now_fn().isoformat(timespec="seconds"))
        if found is None:
            raise HTTPException(status_code=401, detail="invalid, expired, revoked or missing API key")
        ctx = found[0]
        return {"tenant": ctx.name, "server_date": today_fn().isoformat(), "min_connector_version": MIN_CONNECTOR_VERSION}

    @app.post("/v1/connector/sync")
    def sync(body: SyncIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if len(body.records) > MAX_RECORDS:
            raise HTTPException(status_code=413, detail=f"max {MAX_RECORDS} records per sync")
        return ingest_sync(store, body.model_dump(), today_fn())

    @app.get("/v1/invoices")
    def list_invoices(as_of: Optional[BoundedDate] = Query(default=None), include_paid: bool = False, limit: Optional[int] = Query(default=None, ge=1, le=1000),
                      cursor: Optional[str] = Query(default=None, max_length=200), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """All invoices, or ``limit`` of them (oldest first) with ``next_cursor`` to continue (T-122). The answer carries an ETag; send it back as If-None-Match and an unchanged answer is a 304 with no body (T-123)."""
        day = as_of or today_fn()
        sup = store.get_supplier()
        from . import paging
        rows, nxt = paging.page(store.list_invoices(include_paid), lambda r: (str(r["invoice_date"]), str(r["invoice_number"])), limit, cursor)
        items = [invoice_view(r, sup, day, rates) for r in rows]
        out = {"as_of": day.isoformat(), "count": len(items), "invoices": items}
        if limit is not None or cursor:
            out["next_cursor"] = nxt
        return out

    cert_secret = token_secret or load_secret(data_dir)

    def certify(store: TenantStore, row: Dict[str, Any], as_of: date) -> Dict[str, Any]:
        facts, sup = facts_from_row(row, store.get_supplier())
        return _cert.build(f"{row['buyer_name']} / {row['invoice_number']}", facts, sup, as_of, rates, _rulings_mod.current(), cert_secret)
    app.state.certify = certify

    @app.get("/v1/invoices/{invoice_id}/certificate")
    def invoice_certificate(invoice_id: str, as_of: Optional[BoundedDate] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Signed, recomputable calculation certificate for one invoice (see certificate.py)."""
        row = store.get_invoice(invoice_id)
        if row is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        return certify(store, row, as_of or today_fn())

    def _store_evidence(store: TenantStore, invoice_id: str, kind: str, filename: str, data: bytes, note: str, actor: str) -> Dict[str, Any]:
        """Shared by the API and the owner screen: validate, store once, audit. Raises ValueError (bad file) or OverflowError (too many)."""
        name, ctype = _ev.validate(kind, filename, data)
        out = store.add_evidence(invoice_id, kind, name, ctype, data, note, actor, _ev.MAX_FILES_PER_INVOICE)
        if kind == "EWAY_BILL" and name.lower().endswith((".json", ".pdf", ".txt")):
            out = {**out, "delivery_proof": _check_ewaybill(store, invoice_id, data, actor, name)}
        elif kind in ("PO", "AGREEMENT", "POD") and name.lower().endswith((".txt", ".pdf")):
            out = {**out, "reading": _read_document(store, invoice_id, out["id"], data, name, actor)}
        return out

    def _read_document(store: TenantStore, invoice_id: str, evidence_id: str, data: bytes, filename: str, actor: str) -> Dict[str, Any]:
        """Read the text of an uploaded paper and queue what was found for review (F-036). Never changes the invoice by itself."""
        from . import extract as EX
        try:
            fields = EX.parse(EX.to_text(data, filename))
        except ValueError as e:
            return {"read": False, "reason": str(e)}
        row = store.get_invoice(invoice_id)
        found = EX.compare(fields, row, store.get_buyer(row["buyer_id"]) or {})
        xid = store.add_extraction(invoice_id, evidence_id, next(f["value"] for f in fields if f["name"] == "document_type"), fields, found, EX.proposal(fields), actor)
        return {"read": True, "extraction_id": xid, "fields": len(fields), "findings": found}

    @app.post("/v1/invoices/{invoice_id}/evidence/{evidence_id}/read")
    def read_evidence(invoice_id: str, evidence_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """(Re)read a stored purchase order, agreement or delivery paper (text or a PDF with a text layer; no OCR)."""
        ev = store.get_evidence(evidence_id)
        if ev is None or ev["invoice_id"] != invoice_id:
            raise HTTPException(status_code=404, detail="no such file on this invoice")
        return _read_document(store, invoice_id, evidence_id, ev["data"], ev["filename"], "api")

    @app.get("/v1/invoices/{invoice_id}/extractions")
    def invoice_extractions(invoice_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if store.get_invoice(invoice_id) is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        return {"extractions": store.list_extractions(invoice_id)}

    @app.post("/v1/extractions/{extraction_id}/decide")
    def decide_extraction(extraction_id: str, apply: bool = Query(default=False), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """apply=true puts the proposed credit days on the buyer as a written agreement (only say yes if the signed agreement exists); apply=false dismisses it."""
        res = store.decide_extraction(extraction_id, apply, "api")
        if res is None:
            raise HTTPException(status_code=409, detail="not found, already decided, or nothing to apply")
        return {"status": res}

    def _check_ewaybill(store: TenantStore, invoice_id: str, data: bytes, actor: str, filename: str = "x.json") -> Dict[str, Any]:
        """Read the dates in an uploaded e-way bill or e-invoice file and compare them with Tally; problems become data checks (F-012)."""
        from . import ewaybill as EW
        try:
            if filename.lower().endswith((".pdf", ".txt")):
                from . import extract as EX
                docs = EW.parse_printed(EX.to_text(data, filename))
            else:
                docs = EW.parse(data.decode("utf-8-sig"))
        except (ValueError, UnicodeDecodeError) as e:
            return {"read": False, "reason": str(e), "findings": []}
        row = store.get_invoice(invoice_id)
        doc = EW.match(docs, row["invoice_number"])
        if doc is None:
            return {"read": True, "matched": False, "reason": f"{len(docs)} document(s) in the file, none with invoice number {row['invoice_number']}", "findings": []}
        buyer = store.get_buyer(row["buyer_id"]) or {}
        found = EW.compare({"invoice_date": row["invoice_date"], "delivery_date": row.get("delivery_date"), "buyer_gstin": buyer.get("gstin")}, doc)
        for f in found:
            if f["code"] in EW.KINDS:
                store.add_anomaly(invoice_id, f["code"], f["text"], hashlib.sha256(f"{f['code']}|{invoice_id}|{doc.ewb_no or doc.doc_no}".encode()).hexdigest()[:24])
        store.audit(actor, "ewaybill.checked", f"{invoice_id} {len(found)} finding(s)")
        return {"read": True, "matched": True, "source": doc.source, "ewb_no": doc.ewb_no, "dispatch_date": (doc.ewb_date or (min(doc.transport_dates) if doc.transport_dates else None)) and (doc.ewb_date or min(doc.transport_dates)).isoformat(),
                "findings": found, "unread_fields": doc.unread}

    app.state.store_evidence = _store_evidence

    def _bundle(store: TenantStore, row: Dict[str, Any]) -> bytes:
        items = [store.get_evidence(x["id"]) for x in store.list_evidence(row["id"])]
        return _ev.build_bundle(f"{row['buyer_name']} / {row['invoice_number']}", items, certify(store, row, today_fn()), store.audit_verify()["head"])
    app.state.evidence_bundle = _bundle

    @app.post("/v1/invoices/{invoice_id}/settlement")
    def settlement(invoice_id: str, body: SettlementIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """What-if: pay in full (optionally waiving interest or giving an early-payment discount) or make a part payment. Nothing is saved."""
        from .settlement import settle
        row = store.get_invoice(invoice_id)
        if row is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        facts, sup = facts_from_row(row, store.get_supplier())
        try:
            return settle(facts, sup, body.as_of or today_fn(), rates, _rulings_mod.current(), pay_on=body.pay_on, pay_amount=body.pay_amount,
                          waive_interest_pct=body.waive_interest_pct, early_discount_pct=body.early_discount_pct)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    def _add_adjustment(store: TenantStore, invoice_id: str, kind: str, on: date, amount: float, note: str, actor: str, refuse_repeat: bool = True) -> None:
        """Shared by the API, the owner screen and the owner's WhatsApp. Raises ValueError for anything invalid. ``refuse_repeat`` is for people, who double-click;
        API callers send an Idempotency-Key instead, and two identical entries from them are two entries."""
        from .adjustments import KINDS
        if store.get_invoice(invoice_id) is None:
            raise LookupError("invoice not found")
        if kind not in KINDS or not 0 < amount <= 1e9 or on > today_fn() or len(store.list_adjustments(invoice_id)) >= 200:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}; amount positive; date not in the future")
        from .adjustments import AlreadyRecorded, entered_just_now
        with store.db.transaction():
            store.lock_for_allocation("", [invoice_id])                        # two requests at once: the second waits, then sees the first
            if refuse_repeat and entered_just_now(store.list_adjustments(invoice_id), kind, on.isoformat(), to_paise(amount), note or "", now_iso()):
                raise AlreadyRecorded("that entry was recorded a moment ago; to record a second one for the same amount, give it a different note")
            billed = store.get_invoice(invoice_id)["amount_paise"]
            entered = sum(int(a["paise"]) for a in store.list_adjustments(invoice_id) if a["source"] == "manual")
            if entered + to_paise(amount) > billed:
                raise ValueError(f"that is more than the bill: {to_rupees(billed - entered):.2f} of it is not yet recorded")
            store.add_adjustment(invoice_id, kind, on.isoformat(), to_paise(amount), "manual", f"manual:{uuid.uuid4().hex[:12]}", False, note)
        store.audit(actor, "adjustment.add", f"{invoice_id} {kind} {amount} on {on}")
    app.state.add_adjustment = _add_adjustment

    @app.post("/v1/invoices/{invoice_id}/adjustments")
    def add_adjustment(invoice_id: str, body: AdjustmentIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Record a dated part payment, credit note, TDS deduction or advance. Interest then follows the balance day by day (adjustments.py)."""
        try:
            _add_adjustment(store, invoice_id, body.kind, body.date, body.amount, body.note, "api", refuse_repeat=False)
        except LookupError:
            raise HTTPException(status_code=404, detail="invoice not found")
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        return {"adjustments": store.list_adjustments(invoice_id)}

    @app.get("/v1/invoices/{invoice_id}/adjustments")
    def list_adjustments(invoice_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if store.get_invoice(invoice_id) is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        return {"adjustments": [{**a, "amount": to_rupees(a["paise"])} for a in store.list_adjustments(invoice_id)]}

    @app.delete("/v1/invoices/{invoice_id}/adjustments/{adjustment_id}")
    def delete_adjustment(invoice_id: str, adjustment_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if not store.delete_adjustment(adjustment_id, invoice_id):
            raise HTTPException(status_code=404, detail="adjustment not found")
        store.audit("api", "adjustment.delete", f"{invoice_id} {adjustment_id}")
        return {"status": "deleted"}

    @app.post("/v1/invoices/{invoice_id}/evidence")
    def add_evidence(invoice_id: str, body: EvidenceIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Attach a file (base64 in JSON, up to 5 MB) to an invoice: proof of delivery, e-way bill, PO, agreement or correspondence."""
        if store.get_invoice(invoice_id) is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        if len(body.content_base64) > _ev.MAX_BYTES * 4 // 3 + 16:
            raise HTTPException(status_code=422, detail=f"file is larger than {_ev.MAX_BYTES // (1024 * 1024)} MB")
        try:
            data = base64.b64decode(body.content_base64, validate=True)
            return _store_evidence(store, invoice_id, body.kind, body.filename, data, body.note, "api")
        except (binascii.Error, ValueError) as e:
            raise HTTPException(status_code=422, detail=str(e) if isinstance(e, ValueError) and not isinstance(e, binascii.Error) else "content_base64 is not valid base64")
        except OverflowError as e:
            raise HTTPException(status_code=409, detail=str(e))

    @app.get("/v1/invoices/{invoice_id}/evidence")
    def list_evidence(invoice_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if store.get_invoice(invoice_id) is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        return {"evidence": store.list_evidence(invoice_id)}

    @app.get("/v1/evidence/{evidence_id}/download")
    def download_evidence(evidence_id: str, store: TenantStore = Depends(tenant)) -> Response:
        row = store.get_evidence(evidence_id)
        if row is None:
            raise HTTPException(status_code=404, detail="evidence not found")
        return Response(row["data"], media_type=row["content_type"], headers={"Content-Disposition": f'attachment; filename="{row["filename"]}"', "X-Content-Type-Options": "nosniff"})

    @app.delete("/v1/evidence/{evidence_id}")
    def delete_evidence(evidence_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if not store.delete_evidence(evidence_id, "api"):
            raise HTTPException(status_code=404, detail="evidence not found")
        return {"status": "deleted"}

    def _filing_pack(store: TenantStore, buyer_id: str) -> bytes:
        from . import filing_pack as FP
        rows = [r for r in store.list_invoices(include_paid=False) if r["buyer_id"] == buyer_id and r["outstanding_paise"] > 0]
        if not rows:
            raise LookupError("no open invoices for this buyer")
        invs = []
        for r in rows:
            cert = certify(store, r, today_fn())
            if not cert["result"]["is_overdue"]:
                continue
            invs.append({"label": f"{r['buyer_name']} / {r['invoice_number']}", "certificate": cert,
                         "evidence": [store.get_evidence(x["id"]) for x in store.list_evidence(r["id"])],
                         "reminders": [{"step": x["step"], "channel": x.get("channel"), "status": x.get("status"), "sent_at": x.get("sent_at")} for x in store.events_for_steps(r["id"])],
                         "activity": [{"at": x["at"], "kind": x["kind"], "detail": json.dumps(x.get("payload") or {})} for x in store.events_for_invoice(r["id"])]})
        if not invs:
            raise LookupError("this buyer has no overdue invoices")
        return FP.build_pack(store.get_supplier(), {"name": rows[0]["buyer_name"]}, invs, _rulings_mod.current().undecided(), store.audit_verify()["head"])
    app.state.filing_pack = _filing_pack

    @app.get("/v1/buyers/{buyer_id}/filing-pack")
    def filing_pack(buyer_id: str, store: TenantStore = Depends(tenant)) -> Response:
        """Zip dossier of a buyer's overdue invoices for a practitioner (NOT the official application form): calculations, evidence, reminders, activity, readiness checklist, hashes."""
        if not store.flag("filing_pack"):
            raise HTTPException(status_code=404, detail="the filing pack is not enabled for this account")
        try:
            data = _filing_pack(store, buyer_id)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e))
        return Response(data, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="filing-pack.zip"'})

    @app.get("/v1/invoices/{invoice_id}/evidence/bundle")
    def evidence_bundle(invoice_id: str, store: TenantStore = Depends(tenant)) -> Response:
        """Zip with every file, a hashed manifest, the calculation certificate and an index; verify offline with `python -m dueclock.core.evidence verify`."""
        row = store.get_invoice(invoice_id)
        if row is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        return Response(_bundle(store, row), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="evidence-bundle.zip"'})

    @app.get("/v1/invoices/{invoice_id}")
    def get_invoice(invoice_id: str, as_of: Optional[BoundedDate] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """One invoice with its clock. The answer carries an ETag; send it back as If-None-Match and an unchanged answer is a 304 with no body (T-123)."""
        row = store.get_invoice(invoice_id)
        if row is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        return invoice_view(row, store.get_supplier(), as_of or today_fn(), rates)

    @app.get("/v1/invoices/{invoice_id}/notice")
    def invoice_notice(invoice_id: str, kind: str = "reminder", tone: str = "polite", deadline_days: int = Query(default=15, ge=7, le=60), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Draft reminder, demand or legal-notice text for one invoice (reproducible; withheld when it fails the safety checks). Nothing is sent."""
        from . import notices as NT
        row = store.get_invoice(invoice_id)
        if row is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        sup = store.get_supplier() or {}
        try:
            out = NT.render(kind, tone, view=invoice_view(row, sup, today_fn(), rates), supplier=sup, today=today_fn(), deadline_days=deadline_days)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        store.audit("seller", "notice.render", f"{invoice_id} {kind}:{tone} {out['sha256'][:12] or 'withheld'}")
        return out

    @app.post("/v1/invoices/{invoice_id}/notice/check")
    def invoice_notice_check(invoice_id: str, body: Dict[str, Any], store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Run the safety checks over text a person edited: returns the violations (empty means it passes)."""
        from . import notices as NT
        row = store.get_invoice(invoice_id)
        if row is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        kind, text = str(body.get("kind", "reminder")), str(body.get("text", ""))[:20000]
        if kind not in NT.KINDS:
            raise HTTPException(status_code=422, detail="unknown kind")
        sup = store.get_supplier() or {}
        v = NT.check_text(text, kind, invoice_view(row, sup, today_fn(), rates), sup, today_fn())
        return {"ok": not v, "violations": v}

    @app.get("/v1/invoices/{invoice_id}/explanation")
    def invoice_explanation(invoice_id: str, as_of: Optional[BoundedDate] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """The clock result in plain sentences, each tied to its rule (F-038)."""
        from .explain import explain
        row = store.get_invoice(invoice_id)
        if row is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        return explain(invoice_view(row, store.get_supplier(), as_of or today_fn(), rates)["clock"])

    @app.get("/v1/gstin/{gstin}")
    def gstin_check(gstin: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Offline GSTIN check: pattern, state code, PAN and check character (F-041). Says nothing about registration status."""
        from .gstin import check
        return check(gstin)

    @app.put("/v1/buyers/{buyer_id}/agreement")
    def set_agreement(buyer_id: str, body: AgreementIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if not store.set_buyer_agreement(buyer_id, body.has_written_agreement, actor="seller", days=min(max(body.agreed_days or 45, 1), 45)):
            raise HTTPException(status_code=404, detail="buyer not found")
        return {"buyer_id": buyer_id, "has_written_agreement": body.has_written_agreement}

    @app.get("/v1/syncs")
    def syncs(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        return {"syncs": store.list_syncs()}

    # ---------------- seller side: buyer links
    @app.post("/v1/invoices/{invoice_id}/link")
    def create_link(invoice_id: str, ttl_days: Optional[int] = Query(default=None, ge=1, le=365), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        row = store.get_invoice(invoice_id)
        if row is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        now = now_fn()
        expires = now + timedelta(days=ttl_days or link_ttl_days)
        link_id = store.create_link(invoice_id, expires.isoformat(timespec="seconds"))
        token = signer.issue(store.tid, link_id, int(expires.timestamp()))
        store.audit("seller", "link.create", invoice_id)
        return {"link_id": link_id, "url": f"{public_base_url}/p/{token}", "expires_at": expires.isoformat(timespec="seconds")}

    @app.get("/v1/invoices/{invoice_id}/links")
    def list_links(invoice_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if store.get_invoice(invoice_id) is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        return {"links": [{k: l[k] for k in ("id", "created_at", "expires_at", "revoked", "view_count", "last_viewed_at")} for l in store.list_links(invoice_id)]}

    @app.delete("/v1/invoices/{invoice_id}/links")
    def revoke_links(invoice_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if store.get_invoice(invoice_id) is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        n = store.revoke_links(invoice_id)
        store.audit("seller", "link.revoke", invoice_id)
        return {"revoked": n}

    @app.get("/v1/invoices/{invoice_id}/events")
    def events(invoice_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if store.get_invoice(invoice_id) is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        return {"events": store.events_for_invoice(invoice_id)}

    @app.put("/v1/invoices/{invoice_id}/dispute")
    def resolve_dispute(invoice_id: str, body: DisputeResolveIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if store.get_invoice(invoice_id) is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        from . import disputes as DP
        try:
            payload = DP.resolution_payload(body.outcome, body.note, body.reply)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        ok = body.resolved and store.resolve_dispute(invoice_id)
        if ok:
            store.add_event(invoice_id, None, "dispute_resolved", payload, at=now_fn().isoformat(timespec="seconds"))
            store.audit("seller", "dispute.resolve", invoice_id)
        return {"resolved": bool(ok)}

    # ---------------- bank credits and matching: see bank_routes.py
    mount_bank_routes(app, auto_confirm_at=auto_confirm_at, now_fn=now_fn, tenant=tenant)

    # ---------------- consent, pause, reminders: see reminder_routes.py
    mount_reminder_routes(app, _add_adjustment=_add_adjustment, _digest=_digest, _question_items=_question_items, _worklist=_worklist, control=control, engine=engine, now_fn=now_fn, public_base_url=public_base_url, rates=rates, signer=signer, sms_webhook_secret=sms_webhook_secret, tenant=tenant, today_fn=today_fn, wa_app_secret=wa_app_secret, wa_verify_token=wa_verify_token)

    # ---------------- public buyer pages: see buyer_routes.py
    mount_buyer_routes(app, cert_secret=cert_secret, control=control, engine=engine, grievance_email=grievance_email, now_fn=now_fn, privacy_url=privacy_url, rates=rates,
                       scan_url=scan_url, show_interest=show_interest, signer=signer, tenant=tenant, today_fn=today_fn)

    mount_scan(app, control, now_fn=now_fn, today_fn=today_fn, rates=rates, secret=token_secret or load_secret(data_dir), privacy_url=privacy_url)
    mount_owner_ui(app, UiContext(control, engine, rates, signer, SessionSigner(token_secret or load_secret(data_dir)), now_fn, today_fn, public_base_url,
                                  invoice_view, tuple(approved_languages), link_ttl_days, certify=certify, store_evidence=_store_evidence, bundle=_bundle, analytics=_analytics, worklist=_worklist, report=_report, clock_curve=_clock_curve, predictions=_predictions, onboarding=_onboarding, promise_stats=_promise_stats, filing_pack=_filing_pack, add_adjustment=_add_adjustment, question_items=_question_items, benchmarks=_benchmarks, treds_items=_treds_items))
    http_extras.outermost(app, "request_id", "baseline_headers", "record_metrics")
    if os.environ.get("DUECLOCK_TRUST_PROXY"):
        app.add_middleware(clientip.ClientAddress, header=clientip.trusted_header(os.environ))      # added last, so it runs before anything counts by address
    return app
