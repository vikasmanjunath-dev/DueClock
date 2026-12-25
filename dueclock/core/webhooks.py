"""Outbound webhooks (F-044): tell the customer's own systems when something happens, signed so they can trust it.

Events are written to an outbox in the same database as the change, then delivered by the scheduler with retries and backoff. Each POST carries
``X-DueClock-Signature: t=<unix time>,v1=<hex HMAC-SHA256 of "<t>.<raw body>" with the endpoint secret>``; receivers should reject old timestamps.
Endpoint URLs are checked against server-side request forgery: https only (unless explicitly allowed), and never a private, loopback or
link-local address, checked again at delivery time.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import socket
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

import httpx

from . import pinned
from .metrics import REGISTRY
EVENTS = ("invoice.created", "invoice.updated", "invoice.paid", "payment.matched", "reminder.sent", "reminder.failed", "buyer.promise", "buyer.dispute", "buyer.received",
          "buyer.reconciliation", "anomaly.detected", "webhook.test")
BACKOFF_MIN = (1, 5, 30, 120, 360, 1440, 1440)
MAX_ATTEMPTS = len(BACKOFF_MIN) + 1
DEACTIVATE_AFTER_DEAD = 20


def sign(secret: str, body: bytes, ts: Optional[int] = None) -> str:
    ts = int(time.time()) if ts is None else ts
    return f"t={ts},v1=" + hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, body: bytes, header: str, tolerance_s: int = 300, now: Optional[int] = None) -> bool:
    """For receivers (and the SDKs): constant-time check plus a replay window."""
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        ts = int(parts["t"])
    except (ValueError, KeyError):
        return False
    if abs((int(time.time()) if now is None else now) - ts) > tolerance_s:
        return False
    return hmac.compare_digest(sign(secret, body, ts), header)


def _resolve(host: str) -> List[str]:
    return [i[4][0] for i in socket.getaddrinfo(host, None)]


def validate_url(url: str, resolver: Callable[[str], List[str]] = _resolve) -> str:
    """Returns '' when the URL is acceptable, else the reason."""
    p = urlparse(url or "")
    allow_http = os.environ.get("DUECLOCK_WEBHOOKS_ALLOW_HTTP") == "1"
    if p.scheme != "https" and not (allow_http and p.scheme == "http"):
        return "the URL must start with https://"
    if not p.hostname or p.username or p.password or len(url) > 500:
        return "the URL is not valid (no credentials in it, 500 characters at most)"
    try:
        addrs = resolver(p.hostname)
    except OSError:
        return "the host name does not resolve"
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return "the URL points at a private or internal address"
    return ""


def deliver_due(store, now: Optional[datetime] = None, client: Optional[httpx.Client] = None, resolver: Callable[[str], List[str]] = _resolve, limit: int = 50,
                budget_s: float = 90.0, clock: Callable[[], float] = time.monotonic) -> Dict[str, int]:
    """Sends outbox rows that are due. One failing endpoint never blocks another: after a timeout or connection failure the endpoint's other rows wait for the next pass,
    and a pass stops starting new deliveries after ``budget_s`` seconds, so a hung receiver cannot hold up the scheduler for a whole customer."""
    own = client is None
    client = client or pinned.client()
    try:
        return _deliver(store, now or datetime.now(timezone.utc), client, resolver, limit, budget_s, clock)
    finally:
        if own:
            client.close()


def _deliver(store, now: datetime, client: httpx.Client, resolver: Callable[[str], List[str]], limit: int, budget_s: float, clock: Callable[[], float]) -> Dict[str, int]:
    out = {"sent": 0, "retry": 0, "dead": 0}
    t0, unreachable = clock(), set()
    for row in store.due_webhooks(now.isoformat(timespec="seconds"), limit):
        if clock() - t0 > budget_s:
            break                                                      # the rest are still due and go out in the next pass
        if row["endpoint_id"] in unreachable:
            continue
        ep = store.get_webhook_endpoint(row["endpoint_id"])
        if ep is None or not ep["active"]:
            store.finish_webhook(row["id"], "dead", row["attempts"], "endpoint removed or disabled", None)
            out["dead"] += 1
            continue
        body = json.dumps({"id": row["event_id"], "type": row["event_type"], "created_at": row["created_at"], "data": json.loads(row["payload"])}, separators=(",", ":")).encode()
        attempts, err, status = row["attempts"] + 1, "", None
        bad, addrs = pinned.check_once(ep["url"], resolver, validate_url)
        if bad:
            err = bad
            REGISTRY.inc("dueclock_webhook_blocked_total")
        else:
            try:
                left = max(1.0, min(10.0, budget_s - (clock() - t0)))        # one attempt never outlasts what is left of the pass
                r = client.post(ep["url"], content=body, timeout=left, extensions={"pin": addrs}, headers={"Content-Type": "application/json", "X-DueClock-Event": row["event_type"], "X-DueClock-Delivery": row["id"],
                                                                      "X-DueClock-Signature": sign(ep["secret"], body)})
                status = r.status_code
                if 200 <= r.status_code < 300:
                    store.finish_webhook(row["id"], "sent", attempts, "", now.isoformat(timespec="seconds"))
                    store.webhook_ok(ep["id"])
                    out["sent"] += 1
                    continue
                err = f"HTTP {r.status_code}"
            except Exception as e:                                         # noqa: BLE001 - a malformed URL or odd receiver must not abort the other deliveries
                err = f"{type(e).__name__}"
                if isinstance(e, (httpx.TimeoutException, httpx.ConnectError)):
                    unreachable.add(row["endpoint_id"])
        from .metrics import REGISTRY as _M
        _M.inc("dueclock_webhook_failures_total")
        if attempts >= MAX_ATTEMPTS or bad:
            store.finish_webhook(row["id"], "dead", attempts, err, None)
            store.webhook_dead(ep["id"], DEACTIVATE_AFTER_DEAD)
            out["dead"] += 1
        else:
            store.finish_webhook(row["id"], "pending", attempts, err, None, (now + timedelta(minutes=BACKOFF_MIN[attempts - 1])).isoformat(timespec="seconds"))
            out["retry"] += 1
    return out
