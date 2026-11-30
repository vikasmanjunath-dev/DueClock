"""FastAPI router for the core product (/v1). All routes are tenant-scoped by API key (header X-API-Key)."""
from __future__ import annotations

import base64
import binascii
import hashlib
import re
import hmac
import json
import os
import time
import logging
import uuid
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import parse_qs

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from .i18n import norm_lang, t as _tr
from .language_review import offered_languages
from .upi import payref
from .buyer_page import BIG as BUYER_BIG
from .buyer_page import (DISPUTE_REASONS, MAX_PAGE_BYTES, PROMISE_MAX_DAYS, PageData, StatementData, StatementRow, render_invoice_page, render_notice_page,
                         render_statement_page, render_privacy_page, render_privacy_verify_page, render_terms_page, security_headers, statement_csv)
from .clock import financial_year, financial_year_end
from .coverage_doctor import diagnose
from .evaluation import evaluate_row, facts_from_row
from . import certificate as _cert, evidence as _ev, rulings as _rulings_mod
from . import reconcile
from .bank_import import parse_csv, parse_rows
from .ingest import ingest_sync, MAX_RECORDS
from .channels import CHANNELS, channel_senders_from_env, valid_email
from .messaging import MessageSender, sender_from_env
from .rates import RateTable
from .reminders import ReminderEngine
from .store import ControlPlane, TenantContext, TenantStore, to_paise, to_rupees
from .owner_ui import UiContext, mount_owner_ui
from .scan_ui import mount_scan
from .tokens import SessionSigner, TokenSigner, load_secret


MIN_CONNECTOR_VERSION = "0.1.0"


class SupplierIn(BaseModel):
    business_name: str
    gstin: Optional[str] = None
    udyam_number: Optional[str] = None
    category: str = "UNKNOWN"
    activity: str = "UNKNOWN"
    udyam_registration_date: Optional[date] = None
    upi_vpa: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None


class TallyBatchIn(BaseModel):
    company: str
    debit_ledger: str
    credit_ledger: str
    as_of: Optional[date] = None
    confirm: bool = False


class ContactIn(BaseModel):
    email: Optional[str] = None
    preferred_channel: Optional[str] = None
    consent_channels: List[str] = []


class SettlementIn(BaseModel):
    as_of: Optional[date] = None
    pay_on: Optional[date] = None
    pay_amount: Optional[float] = None
    waive_interest_pct: float = 0.0
    early_discount_pct: float = 0.0


class WebhookIn(BaseModel):
    url: str
    events: List[str] = []


class AdjustmentIn(BaseModel):
    kind: str
    date: date
    amount: float
    note: str = ""


class EvidenceIn(BaseModel):
    kind: str
    filename: str
    content_base64: str
    note: str = ""


class ImpactIn(BaseModel):
    rates: Optional[List[Dict[str, Any]]] = None          # proposed rate rows: effective_from, bank_rate_pct
    rulings: Optional[Dict[str, str]] = None              # proposed rulings, e.g. {"rate_policy": "through_period"}
    as_of: Optional[date] = None


class AgreementIn(BaseModel):
    has_written_agreement: bool
    agreed_days: Optional[int] = None


class ContactsImportIn(BaseModel):
    text: str = Field(max_length=500_000)                         # CSV: buyer name, mobile, email
    apply: bool = False                                            # false = preview only
    overwrite: bool = False                                        # replace numbers and emails already on file


class DisputeResolveIn(BaseModel):
    resolved: bool = True
    outcome: Optional[str] = None            # one of disputes.OUTCOMES; optional so older callers keep working
    note: str = ""


class ImportIn(BaseModel):
    format: str = "csv"                      # csv | rows | pdf
    text: Optional[str] = None
    content_base64: Optional[str] = Field(default=None, max_length=8_000_000)      # pdf: a bank statement with a text layer (no OCR)
    rows: Optional[List[Dict[str, Any]]] = None


class AllocationIn(BaseModel):
    invoice_id: str
    amount: float


class ManualIn(BaseModel):
    allocations: List[AllocationIn]


class OptInIn(BaseModel):
    source: str


class LanguageIn(BaseModel):
    language: str


class SyncIn(BaseModel):
    connector_version: str
    tally_version: Optional[str] = None
    os: Optional[str] = None
    records: List[Dict[str, Any]]


def _d(text: Optional[str]) -> Optional[date]:
    return date.fromisoformat(text) if text else None


def invoice_view(row: Dict[str, Any], supplier: Optional[Dict[str, Any]], as_of: date, rates: RateTable) -> Dict[str, Any]:
    result = evaluate_row(row, supplier, as_of, rates)
    unposted = int(row.get("unposted_paise") or 0)
    effective = max(0, row["outstanding_paise"] - unposted)
    return {
        "id": row["id"], "invoice_number": row["invoice_number"], "invoice_date": row["invoice_date"], "buyer_id": row["buyer_id"],
        "buyer_name": row["buyer_name"], "amount": to_rupees(row["amount_paise"]), "outstanding": to_rupees(effective), "tally_outstanding": to_rupees(row["outstanding_paise"]), "unposted_payments": to_rupees(unposted),
        "status": row["status"], "written_agreement": bool(row["buyer_agreement"]), "clock": result.to_dict(),
        "coverage_doctor": diagnose(result.to_dict(), supplier),
    }


def ist_today(now: Optional[datetime] = None) -> date:
    """Today's date in India (IST). The server's own date is UTC on most hosts, which is a day behind in India from 18:30 to midnight UTC: interest days, due dates, digests and promise limits must follow the Indian calendar."""
    from .reminders import IST
    return (now or datetime.now(timezone.utc)).astimezone(IST).date()


def create_core_app(
    data_dir: Optional[str] = None,
    control_db_url: Optional[str] = None,
    today_fn: Optional[Callable[[], date]] = None,
    rates: Optional[RateTable] = None,
    *,
    now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    public_base_url: Optional[str] = None,
    scan_url: str = "/exposure-scan",
    privacy_url: str = "/privacy",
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
    public_base_url = (public_base_url or os.environ.get("DUECLOCK_PUBLIC_URL", "http://127.0.0.1:8100")).rstrip("/")
    signer = TokenSigner(token_secret or load_secret(data_dir))
    wa_app_secret = wa_app_secret or os.environ.get("DUECLOCK_WA_APP_SECRET")
    wa_verify_token = wa_verify_token or os.environ.get("DUECLOCK_WA_VERIFY_TOKEN")
    rates = rates or RateTable.default()
    control = ControlPlane(data_dir, control_db_url)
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

    rate_per_min = api_rate_per_min if api_rate_per_min is not None else int(os.environ.get("DUECLOCK_API_RATE_PER_MIN", "600"))
    buckets: Dict[str, List[float]] = {}

    @app.middleware("http")
    async def baseline_headers(request: Request, call_next):
        """Defaults for every response (API JSON and CSV downloads included): no content sniffing, no referrer, no device permissions, and HSTS once the site is served over https.
        Pages set stricter values of their own (CSP, frame denial); those are never overridden."""
        resp = await call_next(request)
        h = resp.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()")
        if public_base_url.startswith("https") or request.url.scheme == "https":
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return resp

    public_posts: Dict[str, List[float]] = {}
    PUBLIC_POSTS_PER_WINDOW, PUBLIC_WINDOW_S = 60, 600
    app.state.public_posts = public_posts

    @app.middleware("http")
    async def public_post_limit(request: Request, call_next):
        """At most 60 form submissions per 10 minutes from one address on the public buyer pages (in addition to the per-link limits): slows scripted abuse such as code-sending floods."""
        if request.method == "POST" and request.url.path.startswith("/p/"):
            now = now_fn().timestamp()
            ip = request.client.host if request.client else "-"
            recent = [t for t in public_posts.get(ip, []) if t > now - PUBLIC_WINDOW_S]
            if len(recent) >= PUBLIC_POSTS_PER_WINDOW:
                public_posts[ip] = recent
                return JSONResponse({"detail": "too many requests, try again later"}, status_code=429, headers={"Retry-After": str(int(PUBLIC_WINDOW_S - (now - recent[0])) + 1)})
            public_posts[ip] = recent + [now]
            if len(public_posts) > 10000:                                  # bounded memory: forget addresses that have been quiet for a whole window
                for k in [k for k, v in public_posts.items() if not v or v[-1] <= now - PUBLIC_WINDOW_S]:
                    public_posts.pop(k, None)
        return await call_next(request)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        """Anything unexpected: log it once with a short reference and answer with a generic message (never a stack trace, file path or customer data)."""
        ref = uuid.uuid4().hex[:10]
        logging.getLogger("dueclock.api").error("unhandled error ref=%s %s %s: %s", ref, request.method, request.url.path, type(exc).__name__, exc_info=exc)
        body = {"detail": "internal error", "reference": ref}
        if request.url.path.startswith(("/app", "/p/")) and "text/html" in request.headers.get("accept", ""):
            return HTMLResponse(f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>Something went wrong</title></head><body><a href=\"#m\" style=\"position:absolute;left:-999px\">Skip to content</a><main id=\"m\"><h1>Something went wrong</h1><p>We could not complete that. Nothing was lost. If it keeps happening, tell support the reference {ref}.</p></main></body></html>", status_code=500, headers={"Cache-Control": "no-store"})
        return JSONResponse(body, status_code=500, headers={"Cache-Control": "no-store"})

    BODY_LIMITS = (("/p/", 3 * 1024 * 1024), ("/app/", 12 * 1024 * 1024))

    @app.middleware("http")
    async def body_size_limit(request: Request, call_next):
        """Refuse oversized or undeclared-size bodies on the public buyer pages and the owner screen before anything reads them into memory (the API has its own record limits)."""
        if request.method in ("POST", "PUT", "PATCH"):
            for prefix, limit in BODY_LIMITS:
                if request.url.path.startswith(prefix):
                    cl = request.headers.get("content-length")
                    if cl is None and request.headers.get("transfer-encoding"):
                        return JSONResponse({"detail": "a declared Content-Length is required"}, status_code=411)
                    if cl is not None and (not cl.isdigit() or int(cl) > limit):
                        return JSONResponse({"detail": "request body too large"}, status_code=413)
        return await call_next(request)

    @app.middleware("http")
    async def api_rate_limit(request: Request, call_next):
        key = request.headers.get("x-api-key")
        path = request.url.path
        if rate_per_min > 0 and key and path.startswith("/v1/") and not path.startswith(("/v1/webhooks/", "/v1/health", "/v1/ready", "/v1/cron", "/v1/metrics", "/v1/slo")):
            now = time.monotonic()                                  # real elapsed time, immune to the app's (possibly injected) clock
            tokens, last = buckets.get(hashlib.sha256(key.encode()).hexdigest(), [float(rate_per_min), now])
            tokens = min(float(rate_per_min), tokens + (now - last) * rate_per_min / 60.0)
            if tokens < 1.0:
                wait = max(1, int((1.0 - tokens) * 60.0 / rate_per_min) + 1)
                return JSONResponse({"detail": "rate limit exceeded"}, status_code=429, headers={"Retry-After": str(wait)})
            buckets[hashlib.sha256(key.encode()).hexdigest()] = [tokens - 1.0, now]
            if len(buckets) > 5000:                                 # bound memory: drop the stalest
                for k in sorted(buckets, key=lambda k: buckets[k][1])[:1000]:
                    buckets.pop(k, None)
        return await call_next(request)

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

    @app.middleware("http")
    async def idempotency(request: Request, call_next):
        """Idempotency-Key on writes (F-051): a retry of the same request with the same key returns the first answer instead of doing the work twice
        (a double adjustment, a second sync). Same key with a different request is refused; a call still running answers 409. Kept 24 hours, per API key."""
        key = request.headers.get("idempotency-key")
        api_key = request.headers.get("x-api-key")
        if not key or not api_key or request.method not in ("POST", "PUT", "PATCH", "DELETE") or not request.url.path.startswith("/v1/"):
            return await call_next(request)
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
        control.idem_finish(scope, key, resp.status_code, raw.decode("utf-8", "replace"), ctype)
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
        if not hmac.compare_digest((authorization or "").removeprefix("Bearer ").strip(), secret):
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

    @app.get("/v1/health")
    def health() -> Dict[str, Any]:
        return {"status": "ok", "rate_table_confirmed": rates.fully_confirmed}

    @app.get("/v1/cron/reminders")
    def cron_reminders(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
        """Serverless hosts (Vercel) call this on a schedule instead of running the in-process scheduler. Protected by DUECLOCK_CRON_SECRET
        (Vercel sends it as `Authorization: Bearer <CRON_SECRET>`). Safe to call twice: each reminder step is claimed by a UNIQUE row."""
        secret = os.environ.get("DUECLOCK_CRON_SECRET") or os.environ.get("CRON_SECRET")
        if not secret or not hmac.compare_digest((authorization or "").removeprefix("Bearer ").strip(), secret):
            raise HTTPException(status_code=401, detail="cron secret missing or wrong")
        from .scheduler import ReminderScheduler
        return ReminderScheduler(control, engine).run_once()

    @app.get("/v1/ready")
    def ready() -> Any:
        """Readiness for load balancers: is the control database reachable? (/v1/health only says the process is up.)"""
        try:
            control.db.one("SELECT 1 AS x")
        except Exception:                                    # noqa: BLE001
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return {"status": "ready"}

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
        for r in open_rows:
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
    def report(as_of: Optional[date] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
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
    def forecast(as_of: Optional[date] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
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
    def predictions(as_of: Optional[date] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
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
        for r in store.list_invoices(include_paid=False):
            res = evaluate_row(r, supplier, today, rates)
            if res.outstanding <= 0:
                continue
            pr = PR.predict(model, r["buyer_id"], res.overdue_days)
            opted = bool(r.get("opt_in_at")) and not r.get("opted_out_at")
            promised = date.fromisoformat(r["promised_date"]) if r.get("promised_date") else None
            dec = plan(res, [e["step"] for e in store.events_for_steps(r["id"])], opted_in=opted, now=now_local, paused=bool(r["paused"]), disputed=r["status"] == "DISPUTED", promised_date=promised)
            fye = evaluate_row(r, supplier, financial_year_end(today), rates)
            items.append({"invoice": f"{r['buyer_name']} / {r['invoice_number']}", "invoice_id": r["id"], "buyer": r["buyer_name"], "outstanding": res.outstanding, "overdue_days": res.overdue_days,
                          "days_remaining": res.days_remaining, "daily_interest": (res.outstanding * res.annual_interest_rate_pct / 100 / 365) if res.covered and res.is_overdue else 0.0,
                          "covered": res.covered, "status": r["status"], "promised_date": promised, "opted_in": opted, "today": today, "year_end_risk": res.covered and fye.is_overdue and not res.is_overdue,
                          "dispute_days": DP.age_days(store.events_for_invoice(r["id"]), now_fn()) if r["status"] == "DISPUTED" else None,
                          "dispute_files": sum(1 for x in store.list_evidence(r["id"]) if x["kind"] == "BUYER") if r["status"] == "DISPUTED" else 0,
                          "decision": {"action": dec.action, "step": dec.step, "reason": dec.reason},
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
    def tally_preview(as_of: Optional[date] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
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
    def analytics(as_of: Optional[date] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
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
        """Every audit entry with its chain hashes (for auditors). Verify the chain with /v1/audit/verify."""
        rows = store.audit_export()
        if format == "json":
            return {"entries": rows, "chain": store.audit_verify()}
        import csv, io
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["seq", "at", "actor", "action", "detail", "prev_hash", "entry_hash"])
        for r in rows:
            w.writerow([r["seq"], r["at"], r["actor"], r["action"], r["detail"], r["prev_hash"], r["entry_hash"]])
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="audit.csv"'})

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
    def list_invoices(as_of: Optional[date] = Query(default=None), include_paid: bool = False, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        day = as_of or today_fn()
        sup = store.get_supplier()
        items = [invoice_view(r, sup, day, rates) for r in store.list_invoices(include_paid)]
        return {"as_of": day.isoformat(), "count": len(items), "invoices": items}

    cert_secret = token_secret or load_secret(data_dir)

    def certify(store: TenantStore, row: Dict[str, Any], as_of: date) -> Dict[str, Any]:
        facts, sup = facts_from_row(row, store.get_supplier())
        return _cert.build(f"{row['buyer_name']} / {row['invoice_number']}", facts, sup, as_of, rates, _rulings_mod.current(), cert_secret)
    app.state.certify = certify

    @app.get("/v1/invoices/{invoice_id}/certificate")
    def invoice_certificate(invoice_id: str, as_of: Optional[date] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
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

    def _add_adjustment(store: TenantStore, invoice_id: str, kind: str, on: date, amount: float, note: str, actor: str) -> None:
        """Shared by the API and the owner screen. Raises ValueError for anything invalid."""
        from .adjustments import KINDS
        if store.get_invoice(invoice_id) is None:
            raise LookupError("invoice not found")
        if kind not in KINDS or not 0 < amount <= 1e9 or on > today_fn() or len(store.list_adjustments(invoice_id)) >= 200:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}; amount positive; date not in the future")
        store.add_adjustment(invoice_id, kind, on.isoformat(), to_paise(amount), "manual", f"manual:{uuid.uuid4().hex[:12]}", False, note)
        store.audit(actor, "adjustment.add", f"{invoice_id} {kind} {amount} on {on}")
    app.state.add_adjustment = _add_adjustment

    @app.post("/v1/invoices/{invoice_id}/adjustments")
    def add_adjustment(invoice_id: str, body: AdjustmentIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Record a dated part payment, credit note, TDS deduction or advance. Interest then follows the balance day by day (adjustments.py)."""
        try:
            _add_adjustment(store, invoice_id, body.kind, body.date, body.amount, body.note, "api")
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
    def get_invoice(invoice_id: str, as_of: Optional[date] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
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
    def invoice_explanation(invoice_id: str, as_of: Optional[date] = Query(default=None), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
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
            payload = DP.resolution_payload(body.outcome, body.note)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        ok = body.resolved and store.resolve_dispute(invoice_id)
        if ok:
            store.add_event(invoice_id, None, "dispute_resolved", payload, at=now_fn().isoformat(timespec="seconds"))
            store.audit("seller", "dispute.resolve", invoice_id)
        return {"resolved": bool(ok)}

    # ---------------- bank credits and matching
    def _match_view(m: Dict[str, Any]) -> Dict[str, Any]:
        return {"id": m["id"], "status": m["status"], "score": m["score"], "method": m["method"], "reasons": m["reasons"],
                "confirmed_by": m["confirmed_by"], "allocations": [{"invoice_id": a["invoice_id"], "invoice_number": a.get("invoice_number"), "amount": to_rupees(a["paise"])} for a in m["allocations"]]}

    def _credit_view(store: TenantStore, c: Dict[str, Any]) -> Dict[str, Any]:
        return {"id": c["id"], "date": c["txn_date"], "amount": to_rupees(c["amount_paise"]), "matched": to_rupees(c["matched_paise"]), "status": c["status"],
                "utr": c["utr"], "narration": c["narration"], "payer_name": c["payer_name"], "matches": [_match_view(m) for m in store.matches_for_credit(c["id"]) if m["status"] != "rejected"]}

    def _recon(fn, *a, **k):
        try:
            return fn(*a, **k)
        except reconcile.ReconError as e:
            raise HTTPException(status_code=e.status, detail=str(e))

    @app.post("/v1/credits/import")
    def import_credits(body: ImportIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if body.format == "csv":
            if not body.text:
                raise HTTPException(status_code=422, detail="text required for csv")
            parsed = parse_csv(body.text)
        elif body.format == "rows":
            parsed = parse_rows(body.rows or [], "rows")
        elif body.format == "pdf":
            import base64 as _b64
            from .bank_import import parse_pdf
            try:
                raw = _b64.b64decode(body.content_base64 or "", validate=True)
            except Exception:                                                  # noqa: BLE001
                raise HTTPException(status_code=422, detail="content_base64 must be valid base64")
            if not raw.startswith(b"%PDF") or len(raw) > 5 * 1024 * 1024:
                raise HTTPException(status_code=422, detail="a PDF of at most 5 MB is required")
            parsed = parse_pdf(raw)
        else:
            raise HTTPException(status_code=422, detail="format must be csv, rows or pdf")
        if len(parsed.credits) > MAX_RECORDS:
            raise HTTPException(status_code=413, detail=f"max {MAX_RECORDS} credits per import")
        return reconcile.import_credits(store, parsed, auto_confirm_at=auto_confirm_at)

    @app.get("/v1/credits")
    def list_credits(status: Optional[str] = None, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        return {"credits": [_credit_view(store, c) for c in store.list_credits(status)]}

    @app.get("/v1/credits/{credit_id}")
    def get_credit(credit_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        c = store.get_credit(credit_id)
        if c is None:
            raise HTTPException(status_code=404, detail="credit not found")
        return _credit_view(store, c)

    @app.post("/v1/credits/{credit_id}/suggest")
    def resuggest(credit_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if store.get_credit(credit_id) is None:
            raise HTTPException(status_code=404, detail="credit not found")
        reconcile.suggest_for_credit(store, credit_id)
        return _credit_view(store, store.get_credit(credit_id))

    @app.post("/v1/credits/{credit_id}/manual")
    def manual_match(credit_id: str, body: ManualIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        allocs = [{"invoice_id": a.invoice_id, "paise": to_paise(a.amount)} for a in body.allocations]
        for a in allocs:
            inv = store.get_invoice(a["invoice_id"])
            a["invoice_number"] = inv["invoice_number"] if inv else None
        _recon(reconcile.assign_manually, store, credit_id, allocs, "seller", now_fn().isoformat(timespec="seconds"))
        return _credit_view(store, store.get_credit(credit_id))

    @app.post("/v1/credits/{credit_id}/ignore")
    def ignore(credit_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        _recon(reconcile.ignore_credit, store, credit_id, "seller")
        return {"status": "ignored"}

    @app.post("/v1/matches/{match_id}/confirm")
    def confirm_match(match_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        m = _recon(reconcile.confirm, store, match_id, "seller", now_fn().isoformat(timespec="seconds"))
        return _credit_view(store, store.get_credit(m["credit_id"]))

    @app.post("/v1/matches/{match_id}/reject")
    def reject_match(match_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        m = _recon(reconcile.reject, store, match_id, "seller")
        return _credit_view(store, store.get_credit(m["credit_id"]))

    @app.post("/v1/matches/{match_id}/unconfirm")
    def unconfirm_match(match_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        m = _recon(reconcile.unconfirm, store, match_id, "seller")
        return _credit_view(store, store.get_credit(m["credit_id"]))

    @app.get("/v1/reconciliation/summary")
    def recon_summary(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        return store.reconciliation_summary()

    # ---------------- consent, pause, reminders
    @app.put("/v1/buyers/{buyer_id}/opt-in")
    def opt_in(buyer_id: str, body: OptInIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if len(body.source.strip()) < 3 or not store.set_opt_in(buyer_id, body.source.strip()[:80], now_fn().isoformat(timespec="seconds")):
            raise HTTPException(status_code=404 if len(body.source.strip()) >= 3 else 422, detail="buyer not found or source missing")
        return {"buyer_id": buyer_id, "opted_in": True}

    @app.delete("/v1/buyers/{buyer_id}/opt-in")
    def opt_out(buyer_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if not store.opt_out(buyer_id, now_fn().isoformat(timespec="seconds")):
            raise HTTPException(status_code=404, detail="buyer not found")
        return {"buyer_id": buyer_id, "opted_in": False}

    @app.post("/v1/buyers/contacts/import")
    def import_contacts(body: ContactsImportIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Match a CSV of buyer names with mobile numbers and emails to known buyers. Preview by default; apply only with ``apply: true``. Never opts anyone in to reminders."""
        from . import contacts_import as CI
        p = CI.plan(body.text, store.list_buyer_contacts(), body.overwrite)
        if p["error"]:
            raise HTTPException(status_code=422, detail=p["error"])
        updated = CI.apply(store, p, "api") if body.apply else 0
        return {"applied": body.apply, "updated": updated, "counts": p["counts"], "truncated": p.get("truncated", False),
                "rows": [{k: r[k] for k in ("row", "name", "status", "reason", "changes")} for r in p["rows"]]}

    @app.put("/v1/buyers/{buyer_id}/contact")
    def set_contact(buyer_id: str, body: ContactIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Email address, preferred reminder channel and the channels the buyer agreed to (sms, email). WhatsApp consent is the existing opt-in."""
        bad = [c for c in body.consent_channels if c not in ("sms", "email")]
        if bad or (body.preferred_channel and body.preferred_channel not in CHANNELS) or (body.email and not valid_email(body.email)):
            raise HTTPException(status_code=422, detail="consent_channels: sms, email; preferred_channel: whatsapp, sms, email; email must be a valid address")
        if "email" in body.consent_channels and not body.email:
            raise HTTPException(status_code=422, detail="email consent needs an email address")
        if not store.set_contact(buyer_id, body.email.strip() if body.email else None, body.preferred_channel, sorted(set(body.consent_channels)), "seller"):
            raise HTTPException(status_code=404, detail="buyer not found")
        return {"buyer_id": buyer_id, "email": body.email, "preferred_channel": body.preferred_channel, "consent_channels": sorted(set(body.consent_channels))}

    @app.put("/v1/buyers/{buyer_id}/language")
    def set_language(buyer_id: str, body: LanguageIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if body.language not in ("en", "hi", "kn") or not store.set_language(buyer_id, body.language):
            raise HTTPException(status_code=422, detail="language must be en, hi or kn, and the buyer must exist")
        return {"buyer_id": buyer_id, "language": body.language}

    @app.post("/v1/invoices/{invoice_id}/pause")
    def pause_invoice(invoice_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if not store.set_invoice_paused(invoice_id, True):
            raise HTTPException(status_code=404, detail="invoice not found")
        store.audit("seller", "invoice.pause", invoice_id)
        return {"paused": True}

    @app.post("/v1/invoices/{invoice_id}/resume")
    def resume_invoice(invoice_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if not store.set_invoice_paused(invoice_id, False):
            raise HTTPException(status_code=404, detail="invoice not found")
        store.audit("seller", "invoice.resume", invoice_id)
        return {"paused": False}

    @app.post("/v1/reminders/pause")
    def pause_all(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        store.set_setting("reminders_paused", "1")
        store.audit("seller", "reminders.pause", "")
        return {"paused": True}

    @app.post("/v1/reminders/resume")
    def resume_all(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        store.set_setting("reminders_paused", "0")
        store.audit("seller", "reminders.resume", "")
        return {"paused": False}

    @app.get("/v1/reminders/preview")
    def preview(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        return asdict(engine.run(store, dry_run=True))

    @app.post("/v1/reminders/run")
    def run_reminders(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if engine.sender is None:
            raise HTTPException(status_code=503, detail="no WhatsApp sender configured")
        return asdict(engine.run(store))

    @app.get("/v1/reminders/stats")
    def reminder_stats(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        return store.reminder_stats()

    def _fallback_tried(ev: Dict[str, Any]) -> List[str]:
        try:
            d = json.loads(ev.get("detail") or "{}")
        except ValueError:
            d = {}
        tried = list(d.get("tried") or [])
        return tried if tried else [ev.get("channel") or "whatsapp"]

    # ---------------- SMS delivery receipts (gateway calls this; signed with DUECLOCK_SMS_WEBHOOK_SECRET)
    @app.post("/v1/webhooks/sms")
    async def sms_status(request: Request) -> Dict[str, Any]:
        raw = await request.body()
        secret = sms_webhook_secret or os.environ.get("DUECLOCK_SMS_WEBHOOK_SECRET")
        if not secret:
            raise HTTPException(status_code=403, detail="webhook not configured")
        if not hmac.compare_digest(hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(), request.headers.get("X-Signature", "")):
            raise HTTPException(status_code=403, detail="bad signature")
        try:
            data = json.loads(raw)
            mid, status = str(data["id"]), str(data["status"])
        except (ValueError, KeyError, TypeError):
            raise HTTPException(status_code=400, detail="expected {\"id\": ..., \"status\": \"delivered\"|\"failed\"}")
        tid = control.tenant_for_message(mid)
        ctx = control.context_by_id(tid) if tid else None
        ev = control.store_for(ctx).event_by_provider_id(mid) if ctx else None
        if ev is None:
            return {"updated": 0}
        store = control.store_for(ctx)
        if status == "delivered" and ev["status"] in ("sent", "sending"):
            store.update_event(ev["id"], status="delivered")
            return {"updated": 1}
        if status == "failed" and ev["status"] in ("sent", "delivered"):
            store.update_event(ev["id"], status="failed", error=str(data.get("error", "undeliverable"))[:100], detail=json.dumps({"tried": _fallback_tried(ev), "fallback": "pending"}))
            return {"updated": 1}
        return {"updated": 0}

    # ---------------- WhatsApp delivery webhook (provider calls this; signed)
    @app.get("/v1/webhooks/whatsapp")
    def wa_verify(request: Request):
        q = request.query_params
        if wa_verify_token and q.get("hub.mode") == "subscribe" and hmac.compare_digest(q.get("hub.verify_token", ""), wa_verify_token):
            return HTMLResponse(q.get("hub.challenge", ""))
        raise HTTPException(status_code=403, detail="verification failed")

    @app.post("/v1/webhooks/whatsapp")
    async def wa_status(request: Request) -> Dict[str, Any]:
        raw = await request.body()
        if not wa_app_secret:
            raise HTTPException(status_code=403, detail="webhook not configured")
        want = "sha256=" + hmac.new(wa_app_secret.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(want, request.headers.get("X-Hub-Signature-256", "")):
            raise HTTPException(status_code=403, detail="bad signature")
        try:
            data = json.loads(raw)
        except ValueError:
            raise HTTPException(status_code=400, detail="bad json")
        rank = {"sent": 1, "delivered": 2, "read": 3}
        updated = 0
        for entry in data.get("entry", []):
            for change in entry.get("changes", []):
                for st in change.get("value", {}).get("statuses", []):
                    mid, status = st.get("id"), st.get("status")
                    tid = control.tenant_for_message(mid) if mid else None
                    ctx = control.context_by_id(tid) if tid else None
                    if ctx is None:
                        continue
                    store = control.store_for(ctx)
                    ev = store.event_by_provider_id(mid)
                    if ev is None:
                        continue
                    if status in rank and rank[status] > rank.get(ev["status"], 0):
                        try:
                            ts = datetime.fromtimestamp(int(st.get("timestamp")), tz=timezone.utc).isoformat(timespec="seconds")
                        except (TypeError, ValueError, OSError):
                            ts = now_fn().isoformat(timespec="seconds")
                        extra = {"read_at": ts} if status == "read" else ({"delivered_at": ts} if status == "delivered" else {})
                        store.update_event(ev["id"], status=status, **extra)
                        updated += 1
                    elif status == "failed" and ev["status"] != "read":
                        err = (st.get("errors") or [{}])[0]
                        tried = _fallback_tried(ev)
                        store.update_event(ev["id"], status="failed", error=f"{err.get('code')}: {str(err.get('title', ''))[:100]}",
                                           detail=json.dumps({"tried": tried, "fallback": "pending"}))
                        updated += 1
        for entry in data.get("entry", []):
            for change in entry.get("changes", []):
                for m in change.get("value", {}).get("messages", []):
                    if m.get("type") == "text":
                        _owner_bot_message(m)
        return {"updated": updated}

    _bot_seen: Dict[str, list] = {}

    def _buyer_reply(m: Dict[str, Any], phone: str, body: str) -> Optional[str]:
        """A buyer's reply to one of our reminders (F-024). Only when it quotes a reminder we sent to this very number; otherwise silence."""
        from . import buyer_assistant as BA
        from .messaging import normalize_mobile
        ref = ((m.get("context") or {}).get("id")) or ""
        tid = control.tenant_for_message(ref) if ref else None
        ctx_t = control.context_by_id(tid) if tid else None
        if ctx_t is None:
            return None
        st = control.store_for(ctx_t)
        ev = st.event_by_provider_id(ref)
        row = st.get_invoice(ev["invoice_id"]) if ev else None
        if row is None or normalize_mobile(row.get("buyer_mobile")) != phone:
            return None                                                    # a forwarded message or another person's number: not ours to act on
        sup = st.get_supplier() or {}
        v = invoice_view(row, sup, today_fn(), rates)
        links = [l for l in st.list_links(row["id"]) if not l["revoked"] and l["expires_at"] > now_fn().isoformat(timespec="seconds")]
        if not links:
            st.create_link(row["id"], (now_fn() + timedelta(days=90)).isoformat(timespec="seconds"))
            links = [l for l in st.list_links(row["id"]) if not l["revoked"]]
        l = links[-1]
        url = f"{public_base_url}/p/{signer.issue(st.tid, l['id'], int(datetime.fromisoformat(l['expires_at']).timestamp()))}"
        c = v["clock"]
        out = BA.handle(st, row, body, today=today_fn(), now_iso=now_fn().isoformat(timespec="seconds"), link_url=url, seller=sup.get("business_name") or "your supplier",
                        outstanding=v["outstanding"], due_date=date.fromisoformat(c["due_date"]), overdue_days=c["overdue_days"],
                        lang=(norm_lang(row.get("buyer_language")) if norm_lang(row.get("buyer_language")) in offered_languages() else "en"))
        st.audit("buyer", "assistant.reply", f"{row['id']} {BA.classify(body, today_fn())[0]}")
        return out

    def _owner_bot_message(m: Dict[str, Any]) -> None:
        """An inbound WhatsApp text: from a paired owner phone it is a command; a PAIR code binds a phone; anyone else is ignored without a reply."""
        from . import owner_bot as OB
        from .messaging import normalize_mobile
        phone = normalize_mobile("+" + str(m.get("from", "")).lstrip("+"))
        body = (m.get("text") or {}).get("body", "")
        if not phone:
            return
        nowt = time.monotonic()
        hits = [t for t in _bot_seen.get(phone, []) if nowt - t < 3600]
        if len(hits) >= 60 or len(_bot_seen) > 5000:
            _bot_seen[phone] = hits
            return                                                       # more than 60 messages an hour from one number: stop answering
        _bot_seen[phone] = hits + [nowt]
        reply = None
        pair = re.fullmatch(r"\s*pair\s+([A-Za-z0-9]{8})\s*", body, re.I)
        if pair:
            tid = control.bot_take_pair(OB.code_hash(pair.group(1), phone), phone)
            if tid:
                st = control.store_for(control.context_by_id(tid))
                st.audit("system", "bot.paired", phone[-4:].rjust(len(phone), "*"))
                reply = "Paired. Send HELP to see what you can do."
            else:
                return
        else:
            tid = control.bot_tenant(phone)
            ctx_t = control.context_by_id(tid) if tid else None
            if ctx_t is None:
                reply = _buyer_reply(m, phone, body)
                send = getattr(engine.sender, "send_session_text", None)
                if reply and send is not None:
                    send(to=phone, text=reply)
                return
            st = control.store_for(ctx_t)
            reply = OB.handle(st, body, OB.BotCtx(today_fn(), now_fn(), _question_items, _worklist, _digest, _add_adjustment))
        send = getattr(engine.sender, "send_session_text", None)
        if reply and send is not None:
            send(to=phone.lstrip("+"), text=reply)

    # ---------------- public buyer page (capability links, no login)
    def _public_ctx(token: str):
        claims = signer.verify(token, int(now_fn().timestamp()))
        if claims is None:
            return None
        ctx = control.context_by_id(claims.tenant_id)
        if ctx is None:
            return None
        store = control.store_for(ctx)
        link = store.get_link(claims.link_id)
        if link is None or link["revoked"] or link["expires_at"] <= now_fn().isoformat(timespec="seconds"):
            return None
        row = store.get_invoice(link["invoice_id"])
        return (store, link, row) if row else None

    def _html(body: str, status: int = 200) -> HTMLResponse:
        assert len(body.encode()) < MAX_PAGE_BYTES
        return HTMLResponse(body, status_code=status, headers=security_headers())

    def _lang(request: Request, row: Optional[Dict[str, Any]] = None) -> str:
        """?lang= wins (the buyer's own choice from the language bar), else the language saved for this buyer, else English."""
        q = request.query_params.get("lang")
        lang = norm_lang(q if q else (row or {}).get("buyer_language"))
        return lang if lang in offered_languages() else "en"          # production shows only reviewed languages

    def _not_valid(lang: str = "en") -> HTMLResponse:
        return _html(render_notice_page(_tr(lang, "bad_link_t"), _tr(lang, "bad_link_b"), lang), 404)

    def _grievance(store: TenantStore) -> str:
        email = store.get_setting("grievance_email")
        if not email:
            return grievance_email
        name = store.get_setting("grievance_name")
        return f"{name}, {email}" if name else email

    def _page(store: TenantStore, row: Dict[str, Any], token: str, notice: str = "", lang: str = "en") -> str:
        sup = store.get_supplier()
        today = today_fn()
        view = invoice_view(row, sup, today, rates)
        clock = view["clock"]
        blocked = {"REGISTERED_AFTER_SUPPLY", "SUPPLIER_PROFILE_INCOMPLETE"} & set(clock["review_flags"])
        status = "PAID" if row["status"] == "PAID" or view["outstanding"] <= 0 else ("DISPUTED" if row["status"] == "DISPUTED" else "OPEN")
        d_on, d_reason, d_closed = None, "", None
        for ev in store.events_for_invoice(row["id"]):
            if ev["kind"] == "dispute":
                d_on, d_reason, d_closed = date.fromisoformat(ev["at"][:10]), (ev["payload"] or {}).get("reason", ""), None
            elif ev["kind"] == "dispute_resolved" and d_on:
                d_closed = date.fromisoformat(ev["at"][:10])
        due = date.fromisoformat(clock["due_date"])
        fy_end = financial_year_end(due)
        return render_invoice_page(PageData(
            token=token, today=today, seller_name=(sup or {}).get("business_name") or "your supplier", invoice_number=row["invoice_number"],
            invoice_date=date.fromisoformat(row["invoice_date"]), amount=view["amount"], outstanding=view["outstanding"], due_date=due,
            days_remaining=clock["days_remaining"], overdue_days=clock["overdue_days"], status=status,
            statutory_ok=bool(clock["covered"]) and not blocked, fy_label=financial_year(due), fy_end_year=fy_end.year,
            interest=clock["interest"] if show_interest else None, upi_vpa=(sup or {}).get("upi_vpa"),
            promised_date=date.fromisoformat(row["promised_date"]) if row.get("promised_date") else None,
            scan_url=scan_url, privacy_url=privacy_url, grievance_email=_grievance(store), notice=notice, lang=lang, languages=offered_languages(), payref=payref(store.tid, row["id"]),
            received_date=date.fromisoformat(row["acceptance_date"]) if row.get("acceptance_date") else None,
            terms_offer=store.open_terms_offer(row["buyer_id"]) is not None, dispute_on=d_on, dispute_reason=d_reason, dispute_closed=d_closed))

    @app.get("/p/{token}", response_class=HTMLResponse)
    def buyer_page(token: str, request: Request, done: str = "") -> HTMLResponse:
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        store.touch_link(link["id"])
        store.add_event(row["id"], link["id"], "view", {}, at=now_fn().isoformat(timespec="seconds"))
        return _html(_page(store, row, token, done if done in ("promise", "dispute", "received", "dispute_file") else "", _lang(request, row)))

    async def _form(request: Request) -> Dict[str, str]:
        raw = (await request.body())[:4000].decode("utf-8", "ignore")
        return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}

    def _limited(store: TenantStore, link_id: str) -> bool:
        since = (now_fn() - timedelta(hours=1)).isoformat(timespec="seconds")
        return store.count_events(link_id, ["promise", "dispute", "received", "recon", "dispute_file"], since) >= 5

    @app.post("/p/{token}/received")
    async def buyer_received(token: str, request: Request):
        """The buyer confirms the day the goods arrived. Stored as the acceptance date (evidence); it changes the clock only if a reviewer rules Q1 'use_acceptance'."""
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        lang = _lang(request, row)
        if row["status"] == "PAID":
            return RedirectResponse(f"/p/{token}?lang={lang}", status_code=303)
        if _limited(store, link["id"]):
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang), 429)
        form = await _form(request)
        try:
            d = date.fromisoformat(form.get("date", ""))
        except ValueError:
            return _html(render_notice_page(_tr(lang, "bad_date_t"), _tr(lang, "bad_recv"), lang), 400)
        if not (date.fromisoformat(row["invoice_date"]) <= d <= today_fn()):
            return _html(render_notice_page(_tr(lang, "bad_date_t"), _tr(lang, "bad_recv"), lang), 400)
        store.set_acceptance(row["id"], d.isoformat())
        store.add_event(row["id"], link["id"], "received", {"date": d.isoformat()}, at=now_fn().isoformat(timespec="seconds"))
        return RedirectResponse(f"/p/{token}?done=received&lang={lang}", status_code=303)

    def _statement_rows(store: TenantStore, row: Dict[str, Any]) -> List[StatementRow]:
        supplier, today = store.get_supplier(), today_fn()
        cutoff = (now_fn() - timedelta(days=90)).isoformat(timespec="seconds")
        out = []
        for r in store.list_invoices(include_paid=True):
            if r["buyer_id"] != row["buyer_id"]:
                continue
            paid = r["status"] == "PAID" or r["outstanding_paise"] <= 0
            if paid and (r.get("updated_at") or "") < cutoff:
                continue
            c = evaluate_row(r, supplier, today, rates)
            status = "PAID" if paid else ("DISPUTED" if r["status"] == "DISPUTED" else ("OVERDUE" if c.is_overdue else "OPEN"))
            out.append(StatementRow(r["invoice_number"], date.fromisoformat(r["invoice_date"]), c.due_date, 0.0 if paid else to_rupees(max(0, r["outstanding_paise"] - int(r.get("unposted_paise") or 0))), status, c.overdue_days))
        return out

    @app.get("/p/{token}/statement", response_class=HTMLResponse)
    def buyer_statement(token: str, request: Request, done: str = "") -> HTMLResponse:
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        lang = _lang(request, row)
        sup = store.get_supplier()
        return _html(render_statement_page(StatementData(token, (sup or {}).get("business_name") or "your supplier", row["buyer_name"], _statement_rows(store, row), lang, offered_languages(), "recon" if done == "recon" else "")))

    @app.get("/p/{token}/statement.csv")
    def buyer_statement_csv(token: str, request: Request):
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        return Response(statement_csv(_statement_rows(store, row)), media_type="text/csv", headers={**security_headers(), "Content-Disposition": 'attachment; filename="statement.csv"'})

    @app.get("/p/{token}/privacy", response_class=HTMLResponse)
    def buyer_privacy(token: str, request: Request, done: str = "") -> HTMLResponse:
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        sup = store.get_supplier()
        return _html(render_privacy_page(token, (sup or {}).get("business_name") or "your supplier", _lang(request, row), offered_languages(), done if done in ("priv", "priv_withdraw", "priv_verified") else ""))

    @app.post("/p/{token}/privacy")
    async def buyer_privacy_post(token: str, request: Request):
        """A buyer's data-protection request: access, correction, erasure, or stop reminders. 'Stop reminders' takes effect at once; the others wait for the owner (30 days)."""
        from .privacy import REQUEST_KINDS
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        lang = _lang(request, row)
        form = await _form(request)
        kind = form.get("kind", "")
        if kind not in REQUEST_KINDS:
            return RedirectResponse(f"/p/{token}/privacy?lang={lang}", status_code=303)
        if len(store.list_privacy_requests("open")) >= 500 or _limited(store, link["id"]):
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang), 429)
        rid = store.add_privacy_request(row["buyer_id"], kind, form.get("note", ""))
        store.add_event(row["id"], link["id"], "recon", {"note": f"privacy request: {kind}"}, at=now_fn().isoformat(timespec="seconds"))
        if kind == "withdraw":
            store.opt_out(row["buyer_id"], now_fn().isoformat(timespec="seconds"))
            store.close_privacy_request(rid, "done", "system", "consent withdrawn automatically; no further reminders")
        if kind != "withdraw" and _otp_phone(row):
            _send_privacy_code(store, row, rid)
            return RedirectResponse(f"/p/{token}/privacy/verify?rid={rid}&lang={lang}", status_code=303)
        return RedirectResponse(f"/p/{token}/privacy?done={'priv_withdraw' if kind == 'withdraw' else 'priv'}&lang={lang}", status_code=303)

    def _send_privacy_code(store: TenantStore, row: Dict[str, Any], rid: str) -> bool:
        """One-time code to the buyer's phone on file for a privacy request (same limits as the terms code: 1/min, 3/hour, 5 tries, 10 minutes)."""
        phone = _otp_phone(row)
        if phone is None:
            return False
        code, _why = store.otp_issue("privacy:" + rid, phone[-4:], now_fn())
        if code is None:
            return False
        sup = (store.get_supplier() or {}).get("business_name") or "your supplier"
        text = f"{code} is your code to confirm your data request to {sup}. It works for 10 minutes. Do not share it."
        try:
            if "sms" in engine.channel_senders:
                ok = engine.channel_senders["sms"].send_text(to=phone, text=text, template_key="privacy_code").ok
            else:
                ok = engine.sender.send_template(to=phone, template="dueclock_code", language="en", body_vars=[code], button_suffix=None).ok
        except Exception:                                                          # noqa: BLE001 - a provider failure must not show as a server error page
            ok = False
        store.audit("buyer", "privacy.code_sent" if ok else "privacy.code_failed", f"{rid} phone ending {phone[-4:]}")
        return ok

    @app.get("/p/{token}/privacy/verify", response_class=HTMLResponse)
    def buyer_privacy_verify(token: str, request: Request, rid: str = "", err: str = "") -> HTMLResponse:
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        lang, req, phone = _lang(request, row), store.get_privacy_request(rid), _otp_phone(row)
        if req is None or req["buyer_id"] != row["buyer_id"] or req["status"] != "open" or req.get("verified_last4") or phone is None:
            return RedirectResponse(f"/p/{token}/privacy?lang={lang}", status_code=303)
        return _html(render_privacy_verify_page(token, rid, phone[-4:], (store.get_supplier() or {}).get("business_name") or "your supplier", lang, offered_languages(), error=err == "1"))

    @app.post("/p/{token}/privacy/verify")
    async def buyer_privacy_verify_post(token: str, request: Request):
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        lang = _lang(request, row)
        if _limited(store, link["id"]):
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang), 429)
        form = await _form(request)
        rid = form.get("rid", "")
        req, phone = store.get_privacy_request(rid), _otp_phone(row)
        if req is None or req["buyer_id"] != row["buyer_id"] or req["status"] != "open" or phone is None:
            return RedirectResponse(f"/p/{token}/privacy?lang={lang}", status_code=303)
        store.add_event(row["id"], link["id"], "recon", {"note": "privacy code step"}, at=now_fn().isoformat(timespec="seconds"))
        if form.get("resend"):
            _send_privacy_code(store, row, rid)
            return RedirectResponse(f"/p/{token}/privacy/verify?rid={rid}&lang={lang}", status_code=303)
        last4 = store.otp_check("privacy:" + rid, "".join(ch for ch in form.get("code", "") if ch.isdigit())[:6], now_fn())
        if last4 is None:
            return RedirectResponse(f"/p/{token}/privacy/verify?rid={rid}&err=1&lang={lang}", status_code=303)
        store.privacy_verify(rid, last4)
        return RedirectResponse(f"/p/{token}/privacy?done=priv_verified&lang={lang}", status_code=303)

    def _fingerprints(store: TenantStore, request: Request) -> tuple:
        ip = request.client.host if request.client else ""
        ua = request.headers.get("user-agent", "")[:300]
        mk = lambda kind, v: hmac.new(cert_secret, f"{kind}|{store.tid}|{v}".encode(), hashlib.sha256).hexdigest()[:32]
        return mk("ip", ip), mk("ua", ua)

    @app.get("/p/{token}/terms", response_class=HTMLResponse)
    def buyer_terms(token: str, request: Request, ok: str = "") -> HTMLResponse:
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        offer = store.open_terms_offer(row["buyer_id"])
        done = next((t for t in store.list_terms(row["buyer_id"]) if t["status"] == "accepted"), None) if ok and offer is None else None
        return _html(render_terms_page(token, (store.get_supplier() or {}).get("business_name") or "your supplier", row["buyer_name"], offer, done, lang=_lang(request, row),
                                       phone_end=(_otp_phone(row) or "")[-4:] if offer else "", code_sent=request.query_params.get("sent") == "1"))

    def _otp_phone(row: Dict[str, Any]) -> Optional[str]:
        """The buyer's phone for the confirmation code, when there is one on file AND a way to send to it; otherwise acceptance works without a code and says so in the evidence."""
        from .messaging import normalize_mobile
        phone = normalize_mobile(row.get("buyer_mobile"))
        return phone if phone and (engine.sender is not None or "sms" in engine.channel_senders) else None

    @app.post("/p/{token}/terms/code")
    async def buyer_terms_code(token: str, request: Request):
        """Send a one-time code to the buyer's phone on file. The page never shows the number, only its last four digits."""
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        lang = _lang(request, row)
        if _limited(store, link["id"]):
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang), 429)
        offer, phone = store.open_terms_offer(row["buyer_id"]), _otp_phone(row)
        sup = (store.get_supplier() or {}).get("business_name") or "your supplier"
        if offer is None or phone is None:
            return RedirectResponse(f"/p/{token}/terms?lang={lang}", status_code=303)
        code, why = store.otp_issue(offer["id"], phone[-4:], now_fn())
        if code is None:
            msg = "Please wait a minute before asking for another code." if why == "wait" else "Too many codes were sent. Please try again in an hour or ask the seller."
            return _html(render_terms_page(token, sup, row["buyer_name"], offer, error=msg, lang=lang, phone_end=phone[-4:]), 429)
        text = f"{code} is your code to accept payment terms from {sup}. It works for 10 minutes. Do not share it."
        try:
            if "sms" in engine.channel_senders:
                ok = engine.channel_senders["sms"].send_text(to=phone, text=text, template_key="terms_code").ok
            else:
                ok = engine.sender.send_template(to=phone, template="dueclock_code", language="en", body_vars=[code], button_suffix=None).ok
        except Exception:                                                          # noqa: BLE001 - a provider failure must not leak as a server error page
            ok = False
        store.audit("buyer", "terms.code_sent" if ok else "terms.code_failed", f"{offer['id']} phone ending {phone[-4:]}")
        if not ok:
            return _html(render_terms_page(token, sup, row["buyer_name"], offer, error="We could not send the code just now. Please try again in a few minutes.", lang=lang, phone_end=phone[-4:]), 502)
        return RedirectResponse(f"/p/{token}/terms?sent=1&lang={lang}", status_code=303)

    @app.post("/p/{token}/terms")
    async def buyer_terms_post(token: str, request: Request):
        """Accept the open offer: needs a name and the tick; recorded with time and fingerprints and becomes the written agreement from today."""
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        lang = _lang(request, row)
        if _limited(store, link["id"]):
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang), 429)
        offer = store.open_terms_offer(row["buyer_id"])
        form = await _form(request)
        sup = (store.get_supplier() or {}).get("business_name") or "your supplier"
        if offer is None:
            return _html(render_terms_page(token, sup, row["buyer_name"], None, lang=lang))
        if form.get("agree") != "on" or len(form.get("name", "").strip()) < 2:
            return _html(render_terms_page(token, sup, row["buyer_name"], offer, error="Please type your name and tick the box to accept.", lang=lang), 400)
        ip_h, ua_h = _fingerprints(store, request)
        phone, last4 = _otp_phone(row), None
        if phone:
            last4 = store.otp_check(offer["id"], form.get("code", ""), now_fn())
            if last4 is None:
                return _html(render_terms_page(token, sup, row["buyer_name"], offer, error="That code is not right or has expired. Ask for a new one.", lang=lang, phone_end=phone[-4:]), 400)
        store.add_event(row["id"], link["id"], "recon", {"note": "accepted payment terms"}, at=now_fn().isoformat(timespec="seconds"))
        if not store.accept_terms(offer["id"], form["name"], ip_h, ua_h, now_fn().isoformat(timespec="seconds"), last4):
            return _html(render_terms_page(token, sup, row["buyer_name"], None, lang=lang))
        return RedirectResponse(f"/p/{token}/terms?ok=1&lang={lang}", status_code=303)

    @app.get("/v1/buyers/{buyer_id}/terms")
    def list_terms(buyer_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if store.get_buyer(buyer_id) is None:
            raise HTTPException(status_code=404, detail="buyer not found")
        return {"terms": [{k: v for k, v in t.items() if k not in ("ip_hash", "ua_hash", "consent_text")} for t in store.list_terms(buyer_id)]}

    @app.post("/v1/buyers/{buyer_id}/terms")
    def offer_terms(buyer_id: str, days: int = Query(ge=1, le=45), note: str = "", store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Propose payment terms (1 to 45 days). The buyer accepts on their invoice link; acceptance becomes the written agreement from that day."""
        oid = store.create_terms_offer(buyer_id, days, note, "seller", (store.get_supplier() or {}).get("business_name") or "the seller")
        if oid is None:
            raise HTTPException(status_code=404, detail="buyer not found")
        return {"offer_id": oid, "status": "offered"}

    @app.get("/v1/terms/{offer_id}/evidence")
    def terms_evidence(offer_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        ev = store.terms_evidence(offer_id)
        if ev is None:
            raise HTTPException(status_code=404, detail="offer not found")
        return ev

    @app.post("/p/{token}/recon")
    async def buyer_recon(token: str, request: Request):
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        lang = _lang(request, row)
        if _limited(store, link["id"]):
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang), 429)
        form = await _form(request)
        store.add_event(row["id"], link["id"], "recon", {"note": form.get("note", "")[:300]}, at=now_fn().isoformat(timespec="seconds"))
        return RedirectResponse(f"/p/{token}/statement?done=recon&lang={lang}", status_code=303)

    @app.post("/p/{token}/promise")
    async def buyer_promise(token: str, request: Request):
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        lang = _lang(request, row)
        if row["status"] in ("PAID", "DISPUTED") or row["outstanding_paise"] <= 0:
            return RedirectResponse(f"/p/{token}?lang={lang}", status_code=303)
        if _limited(store, link["id"]):
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang), 429)
        form = await _form(request)
        today = today_fn()
        try:
            d = date.fromisoformat(form.get("date", ""))
        except ValueError:
            return _html(render_notice_page(_tr(lang, "bad_date_t"), _tr(lang, "bad_date_1"), lang), 400)
        if not (today < d <= today + timedelta(days=PROMISE_MAX_DAYS)):
            return _html(render_notice_page(_tr(lang, "bad_date_t"), _tr(lang, "bad_date_2", n=PROMISE_MAX_DAYS), lang), 400)
        store.set_promise(row["id"], d.isoformat())
        store.add_event(row["id"], link["id"], "promise", {"date": d.isoformat()}, at=now_fn().isoformat(timespec="seconds"))
        return RedirectResponse(f"/p/{token}?done=promise&lang={lang}", status_code=303)

    @app.post("/p/{token}/dispute")
    async def buyer_dispute(token: str, request: Request):
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        lang = _lang(request, row)
        if row["status"] in ("PAID", "DISPUTED") or row["outstanding_paise"] <= 0:
            return RedirectResponse(f"/p/{token}?lang={lang}", status_code=303)
        if _limited(store, link["id"]):
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang), 429)
        form = await _form(request)
        reason = form.get("reason", "")
        if reason not in DISPUTE_REASONS:
            return _html(render_notice_page(_tr(lang, "reason_t"), _tr(lang, "reason_b"), lang), 400)
        store.set_disputed(row["id"])
        store.add_event(row["id"], link["id"], "dispute", {"reason": reason, "note": form.get("note", "")[:500]}, at=now_fn().isoformat(timespec="seconds"))
        return RedirectResponse(f"/p/{token}?done=dispute&lang={lang}", status_code=303)

    BUYER_FILE_TYPES = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".txt")
    BUYER_FILE_MAX, BUYER_FILE_COUNT = 2 * 1024 * 1024, 3

    @app.post("/p/{token}/dispute/file")
    async def buyer_dispute_file(token: str, request: Request) -> Response:
        """The buyer adds a photo or paper to a dispute they raised (F-025): few small files of safe types, only while the dispute is open, stored as evidence for the supplier."""
        found = _public_ctx(token)
        if found is None:
            return _not_valid(_lang(request))
        store, link, row = found
        lang = _lang(request, row)
        bad = lambda: _html(render_notice_page(_tr(lang, "dfile_bad_t"), _tr(lang, "dfile_bad_b"), lang), 400)
        if row["status"] != "DISPUTED":
            return RedirectResponse(f"/p/{token}?lang={lang}", status_code=303)
        if _limited(store, link["id"]):
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang), 429)
        cl = request.headers.get("content-length") or ""
        if not cl.isdigit() or int(cl) > BUYER_FILE_MAX + 65536:          # a chunked upload with no declared size would be spooled to disk unbounded: refuse it
            return bad()
        try:
            async with request.form() as form:                          # closes the spooled upload file when done (it leaked a file handle per upload before)
                up = form.get("file")
                data = await up.read(BUYER_FILE_MAX + 1) if up is not None and hasattr(up, "read") else b""
                name, _ctype = _ev.validate("OTHER", getattr(up, "filename", "") or "", data)
                if not name.lower().endswith(BUYER_FILE_TYPES) or len(data) > BUYER_FILE_MAX:
                    raise ValueError("type or size")
                if sum(1 for x in store.list_evidence(row["id"]) if x["kind"] == "BUYER") >= BUYER_FILE_COUNT:
                    raise OverflowError("too many")
                note = str(form.get("note") or "")[:300]
                ev = store.add_evidence(row["id"], "BUYER", name, _ctype, data, note, "buyer", _ev.MAX_FILES_PER_INVOICE)
        except (ValueError, OverflowError):
            return bad()
        store.add_event(row["id"], link["id"], "dispute_file", {"filename": name, "sha256": ev["sha256"]}, at=now_fn().isoformat(timespec="seconds"))
        return RedirectResponse(f"/p/{token}?done=dispute_file&lang={lang}", status_code=303)

    mount_scan(app, control, now_fn=now_fn, today_fn=today_fn, rates=rates, secret=token_secret or load_secret(data_dir), privacy_url=privacy_url)
    mount_owner_ui(app, UiContext(control, engine, rates, signer, SessionSigner(token_secret or load_secret(data_dir)), now_fn, today_fn, public_base_url,
                                  invoice_view, tuple(approved_languages), link_ttl_days, certify=certify, store_evidence=_store_evidence, bundle=_bundle, analytics=_analytics, worklist=_worklist, report=_report, clock_curve=_clock_curve, predictions=_predictions, onboarding=_onboarding, promise_stats=_promise_stats, filing_pack=_filing_pack, add_adjustment=_add_adjustment, question_items=_question_items, benchmarks=_benchmarks, treds_items=_treds_items))
    return app
