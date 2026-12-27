"""Minimal DueClock API client (Python 3.9+, needs `httpx`). Single file: copy it into your project.

    from dueclock_client import DueClock, verify_webhook
    dc = DueClock("https://your-server", "dc_...")
    for inv in dc.invoices()["invoices"]: print(inv["invoice_number"], inv["clock"]["interest"])
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Dict, List, Optional

import httpx


class ApiError(Exception):
    def __init__(self, status: int, detail: Any):
        super().__init__(f"HTTP {status}: {detail}")
        self.status, self.detail = status, detail


def _retry_after(value: Optional[str]) -> int:
    """Retry-After may be seconds or an HTTP date; anything unreadable waits one second."""
    try:
        return max(0, min(int(value or 1), 30))
    except ValueError:
        return 1


class DueClock:
    def __init__(self, base_url: str, api_key: str, http: Optional[httpx.Client] = None, retries_on_429: int = 1):
        self.base = base_url.rstrip("/")
        self.key, self.http, self.retries = api_key, http or httpx.Client(timeout=30.0), retries_on_429
        self._seen: Dict[str, Any] = {}              # GET answers that carried an ETag: (tag, body), at most CACHED of them

    CACHED = 100

    def _req(self, method: str, path: str, **kw: Any) -> Any:
        slot = path + "?" + str(sorted((kw.get("params") or {}).items())) if method == "GET" else ""
        known = self._seen.get(slot)
        sent = {"X-API-Key": self.key, **({"If-None-Match": known[0]} if known else {})}
        for attempt in range(self.retries + 1):
            r = self.http.request(method, self.base + path, headers=sent, **kw)
            if r.status_code == 429 and attempt < self.retries:
                time.sleep(_retry_after(r.headers.get("Retry-After")))
                continue
            break
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text[:200]
            raise ApiError(r.status_code, detail)
        if r.status_code == 304 and known:
            return json.loads(known[1])                  # parsed again each time: a caller may change what it was given
        ctype = r.headers.get("content-type", "")
        if not ctype.startswith("application/json"):
            return r.content
        if slot and r.headers.get("etag"):
            self._seen.pop(slot, None)
            self._seen[slot] = (r.headers["etag"], r.text)
            if len(self._seen) > self.CACHED:
                del self._seen[next(iter(self._seen))]
        return r.json()

    # invoices and calculations
    def invoices(self, include_paid: bool = False, as_of: Optional[str] = None) -> Dict[str, Any]:
        return self._req("GET", "/v1/invoices", params={"include_paid": include_paid, **({"as_of": as_of} if as_of else {})})

    def invoice(self, invoice_id: str) -> Dict[str, Any]:
        return self._req("GET", f"/v1/invoices/{invoice_id}")

    def certificate(self, invoice_id: str) -> Dict[str, Any]:
        return self._req("GET", f"/v1/invoices/{invoice_id}/certificate")

    def settlement(self, invoice_id: str, **what_if: Any) -> Dict[str, Any]:
        return self._req("POST", f"/v1/invoices/{invoice_id}/settlement", json=what_if)

    def add_adjustment(self, invoice_id: str, kind: str, date: str, amount: float, note: str = "") -> Dict[str, Any]:
        return self._req("POST", f"/v1/invoices/{invoice_id}/adjustments", json={"kind": kind, "date": date, "amount": amount, "note": note})

    def upload_evidence(self, invoice_id: str, kind: str, filename: str, data: bytes, note: str = "") -> Dict[str, Any]:
        return self._req("POST", f"/v1/invoices/{invoice_id}/evidence", json={"kind": kind, "filename": filename, "content_base64": base64.b64encode(data).decode(), "note": note})

    def evidence_bundle(self, invoice_id: str) -> bytes:
        return self._req("GET", f"/v1/invoices/{invoice_id}/evidence/bundle")

    # insight
    def worklist(self, limit: int = 15) -> Dict[str, Any]:
        return self._req("GET", "/v1/worklist", params={"limit": limit})

    def forecast(self) -> Dict[str, Any]:
        return self._req("GET", "/v1/forecast")

    def analytics(self) -> Dict[str, Any]:
        return self._req("GET", "/v1/analytics")

    # webhooks
    def create_webhook(self, url: str, events: Optional[List[str]] = None) -> Dict[str, Any]:
        return self._req("POST", "/v1/webhook-endpoints", json={"url": url, "events": events or []})

    def webhooks(self) -> Dict[str, Any]:
        return self._req("GET", "/v1/webhook-endpoints")

    def delete_webhook(self, endpoint_id: str) -> Dict[str, Any]:
        return self._req("DELETE", f"/v1/webhook-endpoints/{endpoint_id}")


def verify_webhook(secret: str, body: bytes, signature_header: str, tolerance_s: int = 300, now: Optional[int] = None) -> bool:
    """Check X-DueClock-Signature on the RAW request body (before any JSON parsing) and reject replays."""
    try:
        parts = dict(p.split("=", 1) for p in signature_header.split(","))
        ts = int(parts["t"])
    except (ValueError, KeyError):
        return False
    if abs((int(time.time()) if now is None else now) - ts) > tolerance_s:
        return False
    want = "t=%d,v1=%s" % (ts, hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest())
    return hmac.compare_digest(want.encode(), signature_header.encode("utf-8", "surrogatepass"))       # comparing str raises on non-ASCII
