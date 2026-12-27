"""Consent, pause and reminders (/v1), plus the SMS and WhatsApp delivery-receipt webhooks and the buyer and owner WhatsApp assistants that share their helpers.

Moved out of api.py unchanged (2026-11-30, T-012): ``mount_reminder_routes`` is called from ``create_core_app`` at the place the routes used to be registered, so route order,
behaviour and generated docs are the same. Names it needs from the app are passed in; helpers defined in api.py are imported when it is called.
"""
from __future__ import annotations

import hashlib
import re
import hmac
import json
import os
import time
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from .messaging import normalize_mobile
from .buyer_assistant import opt_out_number
from .i18n import norm_lang
from .language_review import offered_languages
from .channels import CHANNELS, valid_email
from .store import TenantStore
from .schemas import ContactIn, ContactsImportIn, OptInIn, LanguageIn
from .tokens import same


def mount_reminder_routes(app: FastAPI, *, _add_adjustment, _digest, _question_items, _worklist, control, engine, now_fn, public_base_url, rates, signer, sms_webhook_secret, tenant, today_fn, wa_app_secret, wa_verify_token) -> None:
    from . import api as _api
    invoice_view = _api.invoice_view

    # ---------------- consent, pause, reminders
    @app.put("/v1/buyers/{buyer_id}/opt-in")
    def opt_in(buyer_id: str, body: OptInIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if len(body.source.strip()) < 3 or not store.set_opt_in(buyer_id, body.source.strip()[:80], now_fn().isoformat(timespec="seconds")):
            raise HTTPException(status_code=404 if len(body.source.strip()) >= 3 else 422, detail="buyer not found or source missing")
        return {"buyer_id": buyer_id, "opted_in": True}

    @app.delete("/v1/buyers/{buyer_id}/opt-in")
    def opt_out(buyer_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if not opt_out_number(store, normalize_mobile((store.get_buyer(buyer_id) or {}).get("mobile")), now_fn().isoformat(timespec="seconds"), also=buyer_id, actor="seller"):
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
        if not same(hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(), request.headers.get("X-Signature", "")):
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
        if wa_verify_token and q.get("hub.mode") == "subscribe" and same(q.get("hub.verify_token", ""), wa_verify_token):
            return HTMLResponse(q.get("hub.challenge", ""))
        raise HTTPException(status_code=403, detail="verification failed")

    @app.post("/v1/webhooks/whatsapp")
    async def wa_status(request: Request) -> Dict[str, Any]:
        raw = await request.body()
        if not wa_app_secret:
            raise HTTPException(status_code=403, detail="webhook not configured")
        want = "sha256=" + hmac.new(wa_app_secret.encode(), raw, hashlib.sha256).hexdigest()
        if not same(want, request.headers.get("X-Hub-Signature-256", "")):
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
                    if status in rank and ev["status"] != "failed" and rank[status] > rank.get(ev["status"], 0):     # a late receipt never undoes a failure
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
                        mid = str(m.get("id") or "")
                        if mid and not control.claim_inbound(mid):          # delivered again: the first copy was already acted on
                            continue
                        try:
                            _owner_bot_message(m)
                        except Exception:
                            if mid:
                                control.release_inbound(mid)
                            raise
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

    def _unquoted_stop(phone: str, body: str, quoted: Optional[str] = None) -> Optional[str]:
        """STOP typed on its own, quoting nothing: the number is all we have, so every business that has messaged it stops.

        A business with no record of the number keeps only a keyed hash of it (all of them, or just the one quoted), so a record that later gains it starts stopped."""
        from . import buyer_assistant as BA
        if not BA.is_bare_stop(body):
            return None
        sellers = []
        only = control.tenant_for_message(quoted) if quoted else None
        for t in control.list_tenants():
            ctx_t = control.context_by_id(t["id"])
            if ctx_t is None:
                continue
            st = control.store_for(ctx_t)
            at = now_fn().isoformat(timespec="seconds")
            if only in (None, t["id"]) and not st.buyers_with_mobile(phone):
                st.remember_stop(phone, at)
            if BA.opt_out_number(st, phone, at, only_messaged=True):
                sellers.append((st.get_supplier() or {}).get("business_name") or "your supplier")
        return BA.say("en", "stop", seller=", ".join(sellers)) if sellers else None

    def _owner_bot_message(m: Dict[str, Any]) -> None:
        """An inbound WhatsApp text: from a paired owner phone it is a command; a PAIR code binds a phone; anyone else is ignored without a reply."""
        from . import owner_bot as OB
        from .messaging import normalize_mobile
        phone = normalize_mobile("+" + str(m.get("from", "")).lstrip("+"))
        body = (m.get("text") or {}).get("body", "")
        if not phone:
            return
        from . import buyer_assistant as BA
        nowt = time.monotonic()
        hits = [t for t in _bot_seen.get(phone, []) if nowt - t < 3600]
        if len(hits) >= 60 and not BA.is_bare_stop(body):
            _bot_seen[phone] = hits
            return                                                       # more than 60 messages an hour from one number: stop answering (STOP is always heard)
        if phone not in _bot_seen and len(_bot_seen) >= 5000:
            for k in [k for k, v in _bot_seen.items() if not v or nowt - v[-1] >= 3600]:
                del _bot_seen[k]
            while len(_bot_seen) >= 5000:                                # all recent: forget the longest-known numbers, never stop answering
                del _bot_seen[next(iter(_bot_seen))]
        _bot_seen[phone] = hits[-60:] + [nowt]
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
                reply = _buyer_reply(m, phone, body) or _unquoted_stop(phone, body, (m.get("context") or {}).get("id"))
                send = getattr(engine.sender, "send_session_text", None)
                if reply and send is not None:
                    send(to=phone, text=reply)
                return
            st = control.store_for(ctx_t)
            reply = OB.handle(st, body, OB.BotCtx(today_fn(), now_fn(), _question_items, _worklist, _digest, _add_adjustment))
        send = getattr(engine.sender, "send_session_text", None)
        if reply and send is not None:
            send(to=phone.lstrip("+"), text=reply)
