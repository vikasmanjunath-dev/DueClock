"""Public buyer pages (capability links, no login): invoice, statement, privacy, terms, promise, dispute, received-confirmation and the related /v1 terms endpoints.

Moved out of api.py unchanged (2026-11-30, T-012 first slice): ``mount_buyer_routes`` is called from ``create_core_app`` at the place the routes used to be registered,
so route order, behaviour and generated docs are the same. The names it needs from the app are passed in; helpers defined in api.py are imported when it is called.
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from .i18n import norm_lang, t as _tr
from .language_review import offered_languages
from .store import ist_date
from .upi import payref
from .buyer_assistant import opt_out_number
from .messaging import normalize_mobile
from .buyer_page import DISPUTE_REASONS, MAX_PAGE_BYTES, PROMISE_MAX_DAYS, PageData, StatementData, StatementRow, render_invoice_page, render_notice_page, render_statement_page, render_privacy_page, render_privacy_verify_page, render_terms_page, security_headers, statement_csv
from .clock import financial_year, financial_year_end
from .evaluation import evaluate_row, owed_and_records
from . import evidence as _ev
from .store import TenantStore, to_rupees


def mount_buyer_routes(app: FastAPI, *, cert_secret, control, engine, grievance_email, now_fn, privacy_url, rates, scan_url, show_interest, signer, tenant, today_fn) -> None:
    from . import api as _api
    invoice_view = _api.invoice_view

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
        d_on, d_reason, d_closed, d_how = None, "", None, {}
        for ev in store.events_for_invoice(row["id"]):
            if ev["kind"] == "dispute":
                d_on, d_reason, d_closed, d_how = date.fromisoformat(ist_date(ev["at"])), (ev["payload"] or {}).get("reason", ""), None, {}
            elif ev["kind"] == "dispute_resolved" and d_on:
                d_closed, d_how = date.fromisoformat(ist_date(ev["at"])), ev["payload"] or {}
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
            terms_offer=store.open_terms_offer(row["buyer_id"]) is not None, dispute_on=d_on, dispute_reason=d_reason, dispute_closed=d_closed,
            dispute_outcome=d_how.get("outcome", ""), dispute_reply=d_how.get("reply", "")))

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
        return store.count_events(link_id, ["promise", "dispute", "received", "recon", "dispute_file", "privacy_step", "terms_step"], since) >= 5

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
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang, token), 429)
        form = await _form(request)
        try:
            d = date.fromisoformat(form.get("date", ""))
        except ValueError:
            return _html(render_notice_page(_tr(lang, "bad_date_t"), _tr(lang, "bad_recv"), lang, token), 400)
        if not (date.fromisoformat(row["invoice_date"]) <= d <= today_fn()):
            return _html(render_notice_page(_tr(lang, "bad_date_t"), _tr(lang, "bad_recv"), lang, token), 400)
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
            out.append(StatementRow(r["invoice_number"], date.fromisoformat(r["invoice_date"]), c.due_date, 0.0 if paid else to_rupees(owed_and_records(r)[0]), status, c.overdue_days))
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
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang, token), 429)
        rid = store.add_privacy_request(row["buyer_id"], kind, form.get("note", ""))
        store.add_event(row["id"], link["id"], "privacy_step", {"note": f"privacy request: {kind}"}, at=now_fn().isoformat(timespec="seconds"))
        if kind == "withdraw":
            opt_out_number(store, normalize_mobile(row.get("buyer_mobile")), now_fn().isoformat(timespec="seconds"), also=row["buyer_id"])     # every record with this number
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
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang, token), 429)
        form = await _form(request)
        rid = form.get("rid", "")
        req, phone = store.get_privacy_request(rid), _otp_phone(row)
        if req is None or req["buyer_id"] != row["buyer_id"] or req["status"] != "open" or phone is None:
            return RedirectResponse(f"/p/{token}/privacy?lang={lang}", status_code=303)
        store.add_event(row["id"], link["id"], "privacy_step", {"note": "privacy code step"}, at=now_fn().isoformat(timespec="seconds"))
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
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang, token), 429)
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
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang, token), 429)
        offer = store.open_terms_offer(row["buyer_id"])
        form = await _form(request)
        sup = (store.get_supplier() or {}).get("business_name") or "your supplier"
        if offer is None:
            return _html(render_terms_page(token, sup, row["buyer_name"], None, lang=lang))
        if form.get("agree") != "on" or len(form.get("name", "").strip()) < 2:
            return _html(render_terms_page(token, sup, row["buyer_name"], offer, error="Please type your name and tick the box to accept.", lang=lang, name=form.get("name", "")), 400)
        ip_h, ua_h = _fingerprints(store, request)
        phone, last4 = _otp_phone(row), None
        if phone:
            last4 = store.otp_check(offer["id"], form.get("code", ""), now_fn())
            if last4 is None:
                return _html(render_terms_page(token, sup, row["buyer_name"], offer, error="That code is not right or has expired. Ask for a new one.", lang=lang, phone_end=phone[-4:], name=form["name"]), 400)
        store.add_event(row["id"], link["id"], "terms_step", {"note": "accepted payment terms"}, at=now_fn().isoformat(timespec="seconds"))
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
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang, token), 429)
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
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang, token), 429)
        form = await _form(request)
        today = today_fn()
        try:
            d = date.fromisoformat(form.get("date", ""))
        except ValueError:
            return _html(render_notice_page(_tr(lang, "bad_date_t"), _tr(lang, "bad_date_1"), lang, token), 400)
        if not (today < d <= today + timedelta(days=PROMISE_MAX_DAYS)):
            return _html(render_notice_page(_tr(lang, "bad_date_t"), _tr(lang, "bad_date_2", n=PROMISE_MAX_DAYS), lang, token), 400)
        told = [ev["payload"] for ev in store.events_for_invoice(row["id"]) if ev["kind"] == "promise" and not ev["payload"].get("by_owner")]
        store.set_promise(row["id"], d.isoformat())
        if not told or told[-1].get("date") != d.isoformat():                    # sending the same date again is not a second promise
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
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang, token), 429)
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
            return _html(render_notice_page(_tr(lang, "many_t"), _tr(lang, "many_b"), lang, token), 429)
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
