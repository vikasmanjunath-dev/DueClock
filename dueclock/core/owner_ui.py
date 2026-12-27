"""Owner screen routes (/app): sign in with the company access key, then review collections, invoices, payments and settings.

Server-rendered; cookie session (HttpOnly, SameSite=Strict) plus a CSRF token on every POST; login attempts are rate limited.
"""
from __future__ import annotations

import csv
import io
import json
import re
import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from .messaging import normalize_mobile
from .buyer_assistant import opt_out_number
from . import reconcile
from .bank_import import parse_csv
from .cadence_plan import STEPS
from . import rbac
from . import oidc
from .csvsafe import cell as _csv_cell
from .envcfg import number
from .store import SIGNED_IN_ACTOR
from .buyer_record import mount_buyer_record
from .buyers_screen import mount_buyers_screen
from .owner_pages import layout
from .polish import KEPT, keep, keepable, take
from .owner_pages import (TEXT_LARGE, ADVISER_ACTING, ROLE, STEP_NAMES, dashboard_page, invoice_page, login_page, not_found_page, owner_headers, payments_page, settings_page, settlement_page, insights_page, worklist_page, report_page, start_page, users_page, approvals_page, contacts_page, privacy_page, clients_page, ask_page, notice_page, treds_page)
from .buyer_page import fmt_date
from .metrics import REGISTRY
from .http_extras import form_amount
from .store import ControlPlane, TenantStore, to_paise, to_rupees
from .tokens import SessionSigner, TokenSigner, same

FORM_LIMIT = 2_000_000
COOKIE = "dc_session"
SESSION_HOURS = 12
STALE_HOURS = 36
LOGIN_LIMIT, LOGIN_WINDOW_S = 10, 900
ROW_CAP = 200


@dataclass
class UiContext:
    control: ControlPlane
    engine: Any
    rates: Any
    signer: TokenSigner
    sessions: SessionSigner
    now_fn: Callable[[], datetime]
    today_fn: Callable[[], date]
    public_base_url: str
    invoice_view: Callable[..., Dict[str, Any]]
    approved_languages: tuple = ("en",)
    link_ttl_days: int = 90
    certify: Optional[Callable[..., Dict[str, Any]]] = None
    question_items: Optional[Callable[..., Any]] = None
    benchmarks: Optional[Callable[..., Any]] = None
    treds_items: Optional[Callable[..., Any]] = None
    store_evidence: Optional[Callable[..., Dict[str, Any]]] = None
    bundle: Optional[Callable[..., bytes]] = None
    analytics: Optional[Callable[..., Dict[str, Any]]] = None
    worklist: Optional[Callable[..., Dict[str, Any]]] = None
    report: Optional[Callable[..., Dict[str, Any]]] = None
    clock_curve: Optional[Callable[..., Any]] = None
    predictions: Optional[Callable[..., Dict[str, Any]]] = None
    onboarding: Optional[Callable[..., Dict[str, Any]]] = None
    add_adjustment: Optional[Callable[..., None]] = None
    promise_stats: Optional[Callable[..., Dict[str, Any]]] = None
    filing_pack: Optional[Callable[..., bytes]] = None


def _badges(row: Dict[str, Any], v: Dict[str, Any], today: date) -> List[tuple]:
    c, out = v["clock"], []
    if row["status"] == "DISPUTED":
        out.append(("Disputed", "bad"))
    if row.get("promised_date") and row["promised_date"] >= today.isoformat():
        out.append((f"Promise {fmt_date(date.fromisoformat(row['promised_date']))}", "warn"))
    if row["paused"]:
        out.append(("Paused", ""))
    if not (row.get("opt_in_at") and not row.get("opted_out_at")):
        out.append(("No consent", "warn"))
    if not c["covered"]:
        out.append(("Not covered", ""))
    elif c["disallowance_exposure"]:
        out.append(("43B(h) exposure", "warn"))
    if v["unposted_payments"] or v.get("recorded_not_in_tally"):
        out.append(("Paid, awaiting Tally" if v["outstanding"] <= 0 else "Part paid, awaiting Tally", "ok"))
    return out


def _next_step(store: TenantStore, row: Dict[str, Any], c: Dict[str, Any], today: date) -> str:
    if not c["covered"] or c["outstanding"] <= 0:
        return ""
    if row["status"] == "DISPUTED":                                  # say why nothing is going out, instead of naming a step that will not be sent
        return "On hold: disputed"
    if row["paused"]:
        return "Paused for this invoice"
    if row.get("opted_out_at"):
        return "Stopped: consent withdrawn"
    if not row.get("opt_in_at"):
        return "Waiting for consent"
    if (row.get("promised_date") or "") >= today.isoformat():
        return f"On hold until the promised date, {fmt_date(date.fromisoformat(row['promised_date']))}"
    sent = {e["step"] for e in store.events_for_steps(row["id"])}
    due = date.fromisoformat(c["due_date"])
    due_now = [step for step, off in STEPS if step not in sent and due + timedelta(days=off) <= today]
    if due_now:
        return f"{STEP_NAMES[due_now[-1]]}: due now"                 # the sender skips the earlier ones (cadence_plan.plan)
    for step, off in STEPS:
        if step not in sent:
            return f"{STEP_NAMES[step]} on {fmt_date(due + timedelta(days=off))}"
    return "All reminders sent"


def _page_no(request) -> int:
    raw = request.query_params.get("page", "1")
    return int(raw) if raw.isdigit() and len(raw) < 7 else 1


def _matches(row: Dict[str, Any], q: str) -> bool:
    """A buyer name, an invoice number, or an amount as people type it: 920000, 9,20,000 or ₹9,20,000.00."""
    if q.lower() in f'{row["buyer"]} {row["number"]}'.lower():
        return True
    bare = re.sub(r"^(?:rs\.?|inr|₹)\s*", "", q.strip(), flags=re.I).replace(",", "")
    return bool(re.fullmatch(r"\d+(?:\.\d{1,2})?", bare)) and abs(row["outstanding"] - float(bare)) < (0.005 if "." in bare else 1)


def dashboard_data(store: TenantStore, u: UiContext, flt: str, q: str = "", sort: str = "due", page: int = 1, cap: int = 0) -> Dict[str, Any]:
    today, sup = u.today_fn(), store.get_supplier()
    incomplete = sup is None or (sup.get("category") or "UNKNOWN") == "UNKNOWN" or (sup.get("activity") or "UNKNOWN") == "UNKNOWN"
    rows, tiles = [], {"outstanding": 0.0, "overdue_amount": 0.0, "overdue_count": 0, "due7_amount": 0.0, "interest": 0.0, "exposure_count": 0}
    for r in store.list_invoices(include_paid=False):
        v = u.invoice_view(r, sup, today, u.rates)
        c = v["clock"]
        if v["outstanding"] <= 0:
            continue
        b = _badges(r, v, today)
        tiles["outstanding"] += v["outstanding"]
        if c["overdue_days"] > 0:
            tiles["overdue_amount"] += v["outstanding"]; tiles["overdue_count"] += 1
        elif 0 <= c["days_remaining"] <= 7:
            tiles["due7_amount"] += v["outstanding"]
        tiles["interest"] += c["interest"]
        tiles["exposure_count"] += 1 if c["disallowance_exposure"] else 0
        rows.append({"id": r["id"], "number": r["invoice_number"], "buyer": r["buyer_name"], "invoice_date": date.fromisoformat(r["invoice_date"]),
                     "outstanding": v["outstanding"], "due_date": date.fromisoformat(c["due_date"]), "days_remaining": c["days_remaining"],
                     "overdue_days": c["overdue_days"], "badges": b, "next_step": _next_step(store, r, c, today),
                     "disputed": r["status"] == "DISPUTED", "attention": r["status"] == "DISPUTED" or any(t == "No consent" for t, _ in b)})
    rows.sort(key=lambda x: (-x["overdue_days"], x["due_date"]))
    counts = {"all": len(rows), "overdue": sum(1 for r in rows if r["overdue_days"] > 0),
              "due7": sum(1 for r in rows if r["overdue_days"] <= 0 and 0 <= r["days_remaining"] <= 7),
              "disputed": sum(1 for r in rows if r["disputed"]), "attention": sum(1 for r in rows if r["attention"])}
    keep = {"all": lambda r: True, "overdue": lambda r: r["overdue_days"] > 0, "due7": lambda r: r["overdue_days"] <= 0 and 0 <= r["days_remaining"] <= 7,
            "disputed": lambda r: r["disputed"], "attention": lambda r: r["attention"]}[flt if flt in counts else "all"]
    q = " ".join(q.split())[:80]
    sort = sort if sort in ("due", "amount", "buyer") else "due"
    shown = [r for r in rows if keep(r) and _matches(r, q)]
    if sort == "amount":
        shown.sort(key=lambda x: -x["outstanding"])
    elif sort == "buyer":
        shown.sort(key=lambda x: x["buyer"].lower())
    cap = cap or ROW_CAP
    page = max(1, min(page, max(1, -(-len(shown) // cap))))
    last = (store.list_syncs(1) or [None])[0]
    stale = bool(last) and datetime.fromisoformat(last["finished_at"]) < u.now_fn() - timedelta(hours=STALE_HOURS)
    waiting = sum(1 for cr in store.list_credits() if cr["status"] in ("unmatched", "suggested", "partial"))
    return {"as_of": today, "tiles": tiles, "rows": shown[(page - 1) * cap:page * cap], "page": page, "cap": cap, "shown_of": len(shown), "counts": counts, "filter": flt if flt in counts else "all", "q": q, "sort": sort,
            "last_sync": last, "profile_incomplete": incomplete, "stale": stale, "credits_waiting": waiting, "paused": store.get_setting("reminders_paused") == "1", "reminders": store.reminder_stats(),
            "worklist": u.worklist(store, today, 100) if u.worklist else {"items": [], "count": 0}, "anomaly_count": len(store.list_anomalies()), "onboarding": u.onboarding(store) if u.onboarding else None}


def _bot_state(store: TenantStore, u: "UiContext") -> Dict[str, Any]:
    """Pairing status; a freshly made code is shown once and then forgotten."""
    ph = u.control.bot_phone(store.tid)
    raw = store.get_setting("bot_pair_show")
    show = json.loads(raw) if raw else None
    if show:
        store.set_setting("bot_pair_show", "")
    if show and show["expires"] < int(u.now_fn().timestamp()):
        show = None
    return {"phone": ("*" * (len(ph) - 4) + ph[-4:]) if ph else None, "pair": show}


def invoice_data(store: TenantStore, u: UiContext, row: Dict[str, Any]) -> Dict[str, Any]:
    today = u.today_fn()
    v = u.invoice_view(row, store.get_supplier(), today, u.rates)
    link_url = link_exp = None
    views = 0
    for l in reversed(store.list_links(row["id"])):
        if not l["revoked"] and l["expires_at"] > u.now_fn().isoformat(timespec="seconds"):
            tok = u.signer.issue(store.tid, l["id"], int(datetime.fromisoformat(l["expires_at"]).timestamp()))
            link_url, link_exp, views = f"{u.public_base_url}/p/{tok}", l["expires_at"], l["view_count"]
            break
    tl = []
    for e in store.events_for_steps(row["id"]):
        tl.append({"at": e["created_at"] or "", "text": f"Reminder {STEP_NAMES.get(e['step'].split(':')[0], e['step'])}: {e['status']}"})
    for e in store.events_for_invoice(row["id"]):
        p = e["payload"]
        text = {"view": "Buyer opened the link", "promise": f"Buyer promised to pay on {p.get('date')}", "dispute": f"Buyer raised a dispute: {p.get('reason')}", "received": f"Buyer confirmed the goods arrived on {p.get('date')}", "recon": f"Buyer says the statement does not match: {p.get('note') or '(no note)'}",
                "privacy_step": "Buyer used the privacy page", "terms_step": "Buyer accepted the payment terms", "dispute_file": "Buyer sent a file with the dispute",
                "dispute_resolved": __import__("dueclock.core.disputes", fromlist=["label"]).label(p)}.get(e["kind"], e["kind"])
        tl.append({"at": e["at"], "text": text})
    tl.sort(key=lambda x: x["at"], reverse=True)
    return {"today": today, "view": v, "badges": _badges(row, v, today), "opted_in": bool(row.get("opt_in_at") and not row.get("opted_out_at")), "opted_out_at": row.get("opted_out_at"), "paused": bool(row["paused"]),
            "rates_checked": getattr(u.rates, "verified_through", None), "dispute_days": (__import__("dueclock.core.disputes", fromlist=["age_days"]).age_days(store.events_for_invoice(row["id"]), u.now_fn()) if row["status"] == "DISPUTED" else None), "agreement": bool(row["buyer_agreement"]), "tally_days": int(row.get("agreed_credit_days") or 0), "curve": u.clock_curve(store, row, today) if u.clock_curve else None, "prediction": next((p for p in u.predictions(store, today)["predictions"] if p["invoice_id"] == row["id"]), None) if u.predictions else None, "evidence": store.list_evidence(row["id"]), "extractions": store.list_extractions(row["id"]), "adjustments": store.list_adjustments(row["id"]), "promises": (u.promise_stats(store, today).get(row["buyer_id"]) if u.promise_stats else None), "terms": store.list_terms(row["buyer_id"])[:5], "pack": __import__("dueclock.core.packs", fromlist=["current"]).current(store), "agreement_from": row.get("buyer_agreement_from"), "link_url": link_url, "link_expires": link_exp or "", "link_views": views,
            "next_step": _next_step(store, row, v["clock"], today), "timeline": tl[:60]}


def _answer(f: Dict[str, str]) -> Optional[bool]:
    """The owner's answer to "is this money already in Tally?"; None when the form did not ask."""
    return {"yes": True, "no": False}.get(f.get("in_tally", ""))


def credit_view(store: TenantStore, c: Dict[str, Any]) -> Dict[str, Any]:
    ms = [{"also_in_tally_on": reconcile.tally_elsewhere(store, c, m) if m["status"] == "suggested" else [],
           "tally_question": reconcile.tally_question(store, c, m) if m["status"] == "suggested" else None,
           "id": m["id"], "status": m["status"], "score": m["score"], "reasons": m["reasons"],
           "allocations": [{"invoice_number": a.get("invoice_number"), "amount": to_rupees(a["paise"]), "in_tally": to_rupees(a.get("in_tally_paise", 0))}
                           for a in m["allocations"]]}
          for m in store.matches_for_credit(c["id"]) if m["status"] not in ("rejected", "reversed")]
    return {"id": c["id"], "date": c["txn_date"], "amount": to_rupees(c["amount_paise"]), "matched": to_rupees(c["matched_paise"]), "status": c["status"],
            "narration": c["narration"], "matches": ms}


def _days(text: Optional[str]) -> int:
    try:
        return min(max(int(text or 45), 1), 45)
    except ValueError:
        return 45



def _asset_route(body, content_type: str, headers: Dict[str, str]):
    """A route that serves one fixed file. It takes no arguments on purpose: FastAPI reads a handler's parameters, defaults included, from the query string."""
    def serve():
        from fastapi.responses import Response
        return Response(body, media_type=content_type, headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff", **headers})
    return serve


def mount_owner_ui(app: FastAPI, u: UiContext) -> None:
    secure = u.public_base_url.startswith("https")
    attempts: Dict[str, List[float]] = {}

    def html(body: str, status: int = 200) -> HTMLResponse:
        return HTMLResponse(body, status_code=status, headers=owner_headers())

    def back(path: str, msg: str = "", err: str = "") -> RedirectResponse:
        q = f"?msg={msg}" if msg else (f"?err={err}" if err else "")
        return RedirectResponse(path + q, status_code=303)

    def _session_value(tid: str, uid: str, now_s: int) -> str:
        """A signed session for one account, bound to the credential it has now."""
        who_ = f"{tid}:{uid}" if uid else tid
        return u.sessions.issue(f"{who_}~{u.control.credential_stamp(tid, uid)}", now_s + SESSION_HOURS * 3600, now_s)

    def _session(request: Request):
        """(tenant id, user or None, nonce) from the cookie; user is None for a tenant-key sign-in (full owner rights)."""
        tok = u.sessions.verify(request.cookies.get(COOKIE), int(u.now_fn().timestamp()), idle_s=number("DUECLOCK_SESSION_IDLE_MINUTES") * 60)       # idle too long: sign in again
        if tok is None:
            if not getattr(request.state, "expiry_counted", False) and u.sessions.verify(request.cookies.get(COOKIE), 0) is not None:  # our signature, but expired or idle
                request.state.expiry_counted = True                                # _session runs more than once per request
                REGISTRY.inc("dueclock_sessions_expired_total")
            return None
        if u.control.session_ended(tok[1]):                  # signed out: a copy of the cookie is no use either
            return None
        principal, _, stamp = tok[0].partition("~")
        tid, _, uid = principal.partition(":")
        if not same(stamp, u.control.credential_stamp(tid, uid)):       # key rotated or password changed: sign in again
            return None
        user = None
        if uid.startswith("adv_"):                           # an adviser: one sign-in, many client businesses; rights come from the client's grant
            ad = u.control.get_adviser(uid[4:])
            if ad is None or not ad["active"]:
                return None
            if tid == "-":
                return "-", {"id": ad["id"], "email": ad["email"], "name": ad["name"], "role": rbac.CONSOLE_ROLE, "adviser": True}, tok[1]
            role = u.control.get_grant(ad["id"], tid)       # revoked or tenant deactivated: the session stops working at once
            return None if role is None else (tid, {"id": ad["id"], "email": ad["email"], "name": ad["name"], "role": role, "adviser": True}, tok[1])
        if uid:
            user = u.control.get_user(tid, uid)
            if user is None or not user["active"]:
                return None                                  # a disabled user's session stops working at once
        return tid, user, tok[1]

    def auth(request: Request):
        sess = _session(request)
        if sess is None or sess[0] == "-":
            return None
        ctx = u.control.context_by_id(sess[0])
        if ctx is None:
            return None
        request.state.actor = sess[1]["email"] if sess[1] else "owner screen"
        return u.control.store_for(ctx), ctx, u.sessions.csrf(sess[2])

    @app.middleware("http")
    async def role_gate(request: Request, call_next):
        path = request.url.path
        store = None
        if path.startswith("/app") and path != "/app/login":
            sess = _session(request)
            role = (sess[1]["role"] if sess[1] else "owner") if sess else None
            TEXT_LARGE.set(request.cookies.get("dc_size") == "large")
            ROLE.set(role)
            SIGNED_IN_ACTOR.set(sess[1]["email"] if sess and sess[1] else None)
            ADVISER_ACTING.set((sess[1]["name"], sess[1]["email"]) if sess and sess[1] and sess[1].get("adviser") and sess[0] != "-" else None)
            if role == rbac.CONSOLE_ROLE and not rbac.allowed(role, request.method, path) and path != "/app/logout":
                return RedirectResponse("/app/clients", status_code=303)
            if role is not None and not rbac.allowed(role, request.method, path):
                return html(not_found_page().replace("Not found", "Not allowed for your role").replace("<p><a", f"<p>Your role is {role}. Ask an owner if you need this.</p><p><a", 1), 403)
            ctx = u.control.context_by_id(sess[0]) if sess and sess[0] != "-" else None
            store = u.control.store_for(ctx) if ctx else None
            err = request.query_params.get("err", "")
            KEPT.set(take(store, sess[2], int(u.now_fn().timestamp()), path, err) if store and err and request.method == "GET" else None)
        response = await call_next(request)
        typed = getattr(request.state, "typed", None)
        if store and typed is not None and response.status_code == 303:              # refused: hold what was typed for the page it goes to
            target = urlsplit(response.headers.get("location", ""))
            err = parse_qs(target.query).get("err", [""])[0]
            if err:
                field, why = getattr(request.state, "bad_field", (None, None))
                keep(store, sess[2], int(u.now_fn().timestamp()), target.path, err, {"action": path, "values": keepable(typed), "field": field, "why": why})
        replaced = any(h.startswith(COOKIE + "=") for h in response.headers.getlist("set-cookie"))       # account switch or new password
        if path.startswith("/app") and path not in ("/app/login", "/app/logout") and request.cookies.get(COOKIE) and not replaced:
            fresh = u.sessions.touch(request.cookies.get(COOKIE), int(u.now_fn().timestamp()))
            if fresh and response.status_code < 500:                                  # activity keeps the session alive (up to its 12 h limit)
                response.set_cookie(COOKIE, fresh, max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict", secure=secure, path="/app")
        return response

    async def form(request: Request) -> Dict[str, str]:
        body = await request.body()
        if len(body) > FORM_LIMIT:                              # refused whole: cutting it would import part of a statement and report success
            raise HTTPException(status_code=413, detail="that is too much text for one form; split it, or upload the file instead")
        raw = body.decode("utf-8", "ignore")
        request.state.typed = typed = parse_qs(raw, keep_blank_values=True)
        return {k: v[0] for k, v in typed.items()}

    async def guarded(request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        f = await form(request)
        if not same(f.get("csrf", ""), a[2]):
            return html(not_found_page().replace("Not found", "Request not allowed"), 403)
        return a + (f,)

    # ---- login / logout
    @app.get("/app/login", response_class=HTMLResponse)
    def login_form() -> HTMLResponse:
        sso = oidc.Config.from_env(os.environ)
        return html(login_page(sso=sso.name if sso else ""))

    def _sso_cfg():
        return oidc.Config.from_env(os.environ)

    def _sso_fail(msg: str, ip: str, now: float, recent: List[float]):
        attempts[ip] = recent + [now]
        cfg = _sso_cfg()
        r = html(login_page(sso=cfg.name if cfg else "", sso_error=msg), 401)
        r.delete_cookie("dc_oidc", path="/app/oidc")
        return r

    @app.get("/app/oidc/start")
    def oidc_start(request: Request):
        cfg = _sso_cfg()
        if cfg is None:
            return RedirectResponse("/app/login", status_code=303)
        try:
            flow = oidc.new_flow()
            url = oidc.authorize_url(cfg, u.public_base_url + "/app/oidc/callback", flow)
        except Exception:                                    # noqa: BLE001 - provider unreachable or misconfigured
            return html(login_page(sso=cfg.name, sso_error="Single sign-on is not available right now. Use your password or access key."), 502)
        r = RedirectResponse(url, status_code=303)
        r.set_cookie("dc_oidc", u.sessions.issue("|".join(("oidc", flow["state"], flow["nonce"], flow["verifier"])), int(u.now_fn().timestamp()) + 600), max_age=600, httponly=True, samesite="lax", secure=secure, path="/app/oidc")
        return r

    @app.get("/app/oidc/callback")
    def oidc_callback(request: Request):
        ip, now = (request.client.host if request.client else "?"), u.now_fn().timestamp()
        recent = [t for t in attempts.get(ip, []) if t > now - LOGIN_WINDOW_S]
        cfg = _sso_cfg()
        if cfg is None:
            return RedirectResponse("/app/login", status_code=303)
        if len(recent) >= LOGIN_LIMIT:
            return html(login_page(limited=True, sso=cfg.name), 429)
        tok = u.sessions.verify(request.cookies.get("dc_oidc"), int(now))
        parts = tok[0].split("|") if tok else []
        q = request.query_params
        if len(parts) != 4 or parts[0] != "oidc" or not same(parts[1], q.get("state", "")) or q.get("error") or not q.get("code"):
            return _sso_fail("Sign-in was cancelled or expired. Please try again.", ip, now, recent)
        try:
            email = oidc.complete(cfg, u.public_base_url + "/app/oidc/callback", q["code"], {"state": parts[1], "nonce": parts[2], "verifier": parts[3]}, now)
        except Exception:                                    # noqa: BLE001 - any provider or token problem is a refused sign-in
            return _sso_fail("The sign-in could not be verified. Please try again or use your password.", ip, now, recent)
        hit, adv = u.control.sso_user(email), None
        if hit is None:
            adv = u.control.sso_adviser(email)
        if hit is None and adv is None:
            return _sso_fail("You signed in, but there is no DueClock account for that email. Ask the business owner to add you.", ip, now, recent)
        value = _session_value(hit[0].tenant_id, hit[1]["id"], int(now)) if hit else _session_value("-", "adv_" + adv["id"], int(now))
        # a short page rather than a redirect: the session cookie is SameSite=Strict, and a navigation that began at the provider would not carry it
        r = HTMLResponse('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=' + ("/app" if hit else "/app/clients") + '"><title>Signing in</title></head><body><p><a href="' + ("/app" if hit else "/app/clients") + '">Continue</a></p></body></html>', headers=owner_headers())
        r.set_cookie(COOKIE, value, max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict", secure=secure, path="/app")
        r.delete_cookie("dc_oidc", path="/app/oidc")
        return r

    @app.post("/app/login")
    async def login(request: Request):
        ip, now = (request.client.host if request.client else "?"), u.now_fn().timestamp()
        f = await form(request)                                   # before the limit is read: a slow body must not let a burst all pass the same count
        recent = [t for t in attempts.get(ip, []) if t > now - LOGIN_WINDOW_S]
        if len(recent) >= LOGIN_LIMIT:
            return html(login_page(limited=True), 429)
        attempts[ip] = recent + [now]                             # counted before the password is checked; taken back on success
        ctx_user = adviser = None
        sso_cfg = _sso_cfg()
        if f.get("email") and sso_cfg is not None and sso_cfg.enforce:
            return html(login_page(sso=sso_cfg.name, sso_error=f"Your organisation requires signing in with {sso_cfg.name}."), 403)
        if f.get("email"):
            hit = u.control.authenticate_user(f.get("email", ""), f.get("password", ""))
            ctx, ctx_user = (hit if hit else (None, None))
            if ctx is None:
                adviser = u.control.authenticate_adviser(f.get("email", ""), f.get("password", ""))
                if adviser:
                    attempts[ip] = recent
                    r = RedirectResponse("/app/clients", status_code=303)
                    r.set_cookie(COOKIE, _session_value("-", "adv_" + adviser["id"], int(now)), max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict", secure=secure, path="/app")
                    return r
        else:
            ctx = u.control.authenticate(f.get("key", "").strip())
        if ctx is None:
            from .metrics import REGISTRY
            REGISTRY.inc("dueclock_failed_signins_total")
            return html(login_page(error=True), 401)
        attempts[ip] = recent
        r = RedirectResponse("/app", status_code=303)
        r.set_cookie(COOKIE, _session_value(ctx.tenant_id, ctx_user["id"] if ctx_user else "", int(now)), max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict", secure=secure, path="/app")
        return r

    @app.post("/app/logout")
    async def logout(request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        tok = u.sessions.verify(request.cookies.get(COOKIE), int(u.now_fn().timestamp()))
        if tok is not None:
            u.control.end_session(tok[1])
        r = RedirectResponse("/app/login", status_code=303)
        r.delete_cookie(COOKIE, path="/app")
        return r

    # ---- pages
    mount_buyers_screen(app, auth=auth, guarded=guarded, html=html, layout=layout, today_fn=u.today_fn, now_fn=u.now_fn, rates=u.rates, invoice_view=u.invoice_view)

    mount_buyer_record(app, auth=auth, guarded=guarded, html=html, layout=layout, not_found=not_found_page, today_fn=u.today_fn, now_fn=u.now_fn, rates=u.rates, invoice_view=u.invoice_view)

    def page(request: Request, builder, data_fn):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        store, ctx, csrf = a
        q = request.query_params
        return html(builder(data_fn(store), csrf, ctx.name, q.get("msg", ""), q.get("err", "")))

    @app.get("/app/collections.csv")
    async def collections_csv(request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        q = request.query_params
        d = dashboard_data(a[0], u, q.get("filter", "all"), q.get("q", ""), q.get("sort", "due"), 1, 1_000_000)
        a[0].audit(request.state.actor, "collections.export", f"collections.csv ({len(d['rows'])} invoices)")
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["Invoice", "Buyer", "Invoice date", "Outstanding", "Due date", "Days overdue", "Next reminder"])
        for r in d["rows"]:
            w.writerow([_csv_cell(x) for x in (r["number"], r["buyer"], r["invoice_date"].isoformat(), f'{r["outstanding"]:.2f}', r["due_date"].isoformat(), r["overdue_days"], r["next_step"])])
        return Response(out.getvalue(), media_type="text/csv", headers={"content-disposition": 'attachment; filename="collections.csv"', "cache-control": "no-store"})

    @app.get("/app", response_class=HTMLResponse)
    def dashboard(request: Request):
        return page(request, dashboard_page, lambda s: dashboard_data(s, u, request.query_params.get("filter", "all"), request.query_params.get("q", ""), request.query_params.get("sort", "due"), _page_no(request)))

    @app.get("/app/start", response_class=HTMLResponse)
    def start_view(request: Request):
        return page(request, start_page, lambda s: u.onboarding(s))

    # ---- adviser console: the list of client businesses an adviser may act for
    def _adviser(request: Request):
        sess = _session(request)
        return None if sess is None or not (sess[1] and sess[1].get("adviser")) else (sess[1], u.sessions.csrf(sess[2]), sess[2])

    def _issue(adviser_id: str, tid: str, request: Request) -> RedirectResponse:
        r = RedirectResponse("/app" if tid != "-" else "/app/clients", status_code=303)
        r.set_cookie(COOKIE, _session_value(tid, "adv_" + adviser_id, int(u.now_fn().timestamp())), max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict", secure=secure, path="/app")
        return r

    def _client_rows(a):
        rows = []
        for c in u.control.clients_of(a[0]["id"]):
            ctx = u.control.context_by_id(c["tenant_id"])
            if ctx is None:
                continue
            st = u.control.store_for(ctx)
            d = dashboard_data(st, u, "all")
            rows.append({**c, "paused": st.get_setting("reminders_paused") == "1", "outstanding": d["tiles"]["outstanding"], "overdue": d["tiles"]["overdue_amount"], "overdue_count": d["tiles"]["overdue_count"], "data_checks": d["anomaly_count"],
                         "approvals": len(st.list_approvals("pending")), "last_sync": (d["last_sync"] or {}).get("finished_at"), "stale": d["stale"], "setup_done": (d["onboarding"] or {}).get("complete", True)})
        return rows

    @app.get("/app/clients", response_class=HTMLResponse)
    def clients_view(request: Request):
        a = _adviser(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        return html(clients_page(_client_rows(a), a[0], a[1]))

    BULK_MAX = 25

    @app.post("/app/clients/bulk")
    async def clients_bulk(request: Request):
        """Pause or resume reminders for several clients at once. The only bulk action: it sends nothing and changes nothing but the reminder switch, and every client's
        own audit log records it under the adviser's name. Guard-rails: a manager grant is needed for each client, the adviser must tick the confirmation, and 25 clients at most."""
        a = _adviser(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        from urllib.parse import parse_qs as _pq
        f = _pq((await request.body())[:20000].decode("utf-8", "ignore"), keep_blank_values=True)
        one = lambda k: (f.get(k) or [""])[0]
        if not same(one("csrf"), a[1]):
            return html(not_found_page().replace("Not found", "Request not allowed"), 403)
        action, picked = one("action"), list(dict.fromkeys(f.get("tenant") or []))
        note = None
        if action not in ("pause", "resume") or not picked:
            note = "Choose pause or resume and tick at least one client."
        elif one("confirm") != "yes":
            note = "Nothing changed: tick the box to confirm."
        elif len(picked) > BULK_MAX:
            note = f"Nothing changed: at most {BULK_MAX} clients at a time."
        if note is None:
            done, skipped = [], []
            for tid in picked:
                role = u.control.get_grant(a[0]["id"], tid)
                ctx = u.control.context_by_id(tid) if role else None
                if ctx is None or role != "manager":
                    skipped.append(tid)
                    continue
                st = u.control.store_for(ctx)
                st.set_setting("reminders_paused", "1" if action == "pause" else "0")
                st.audit(a[0]["email"], "adviser.bulk", f"reminders {'paused' if action == 'pause' else 'resumed'} (one of {len(picked)} clients, bulk action)")
                done.append(tid)
            note = f"Reminders {'paused' if action == 'pause' else 'resumed'} for {len(done)} client(s)." + (f" {len(skipped)} skipped: a bulk action needs the manager role on that client." if skipped else "")
        else:
            KEPT.set({"action": "/app/clients/bulk", "values": keepable(f), "why": note})
        return html(clients_page(_client_rows(a), a[0], a[1], note))

    @app.get("/app/clients.csv")
    def clients_csv(request: Request):
        """Every client the adviser may act for, one row each, for a firm-wide spreadsheet. Only the numbers the console already shows."""
        a = _adviser(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        import csv as _csv, io as _io
        from fastapi.responses import Response
        buf = _io.StringIO()
        w = _csv.writer(buf)
        w.writerow(["client", "your_role", "outstanding_rs", "overdue_rs", "overdue_invoices", "data_checks", "approvals_waiting", "last_tally_sync", "sync_stale", "setup_finished"])
        for r in _client_rows(a):
            nm = _csv_cell(r["name"])
            w.writerow([nm, r["role"], f"{r['outstanding']:.2f}", f"{r['overdue']:.2f}", r["overdue_count"], r["data_checks"], r["approvals"], r["last_sync"] or "", "yes" if r["stale"] else "no", "yes" if r["setup_done"] else "no"])
        u.control.store_for(u.control.context_by_id(u.control.clients_of(a[0]["id"])[0]["tenant_id"])).audit(a[0]["email"], "adviser.export", "clients.csv") if u.control.clients_of(a[0]["id"]) else None
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="clients.csv"', "Cache-Control": "no-store"})

    @app.get("/app/clients/invoices.csv")
    def clients_invoices_csv(request: Request):
        """Every overdue invoice of every client the adviser may act for, worst first, in one sheet. Each client's own audit log records that its data was exported."""
        a = _adviser(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        import csv as _csv, io as _io
        from fastapi.responses import Response
        rows = []
        for c in u.control.clients_of(a[0]["id"]):
            ctx = u.control.context_by_id(c["tenant_id"])
            if ctx is None:
                continue
            st, sup, n = u.control.store_for(ctx), None, 0
            sup = st.get_supplier()
            for r in st.list_invoices(include_paid=False):
                v = u.invoice_view(r, sup, u.today_fn(), u.rates)
                if v["clock"]["is_overdue"] and v["outstanding"] > 0:
                    rows.append((c["name"], v))
                    n += 1
            st.audit(a[0]["email"], "adviser.export", f"invoices.csv ({n} overdue invoices)")
        rows.sort(key=lambda x: (-x[1]["clock"]["overdue_days"], x[0], x[1]["invoice_number"]))
        cell = lambda t: _csv_cell(str(t))
        buf = _io.StringIO()
        w = _csv.writer(buf)
        w.writerow(["client", "buyer", "invoice", "invoice_date", "due_date", "days_overdue", "outstanding_rs", "interest_rs", "status", "statutory_rule"])
        for name, v in rows:
            w.writerow([cell(name), cell(v["buyer_name"]), cell(v["invoice_number"]), v["invoice_date"], v["clock"]["due_date"], v["clock"]["overdue_days"], f"{v['outstanding']:.2f}", f"{v['clock']['interest']:.2f}", v["status"], v["clock"]["coverage"]])
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="overdue-invoices.csv"', "Cache-Control": "no-store"})

    @app.post("/app/clients/{tenant_id}/open")
    async def clients_open(tenant_id: str, request: Request):
        a = _adviser(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        if not same((await form(request)).get("csrf", ""), a[1]) or u.control.get_grant(a[0]["id"], tenant_id) is None:
            return html(not_found_page().replace("Not found", "Request not allowed"), 403)
        ctx = u.control.context_by_id(tenant_id)
        u.control.store_for(ctx).audit(a[0]["email"], "adviser.open", f"opened as {u.control.get_grant(a[0]['id'], tenant_id)}")
        return _issue(a[0]["id"], tenant_id, request)

    @app.post("/app/clients/leave")
    async def clients_leave(request: Request):
        a = _adviser(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        if not same((await form(request)).get("csrf", ""), a[1]):
            return html(not_found_page().replace("Not found", "Request not allowed"), 403)
        return _issue(a[0]["id"], "-", request)

    @app.post("/app/advisers/grant")
    async def advisers_grant(request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        store, ctx, _, f = g
        try:
            u.control.grant_adviser(ctx.tenant_id, f.get("email", ""), f.get("role", ""), request.state.actor)
        except (ValueError, LookupError):
            return back("/app/users", err="adviser_unknown")
        store.audit(request.state.actor, "adviser.grant", f"{f.get('email', '').strip().lower()} as {f.get('role')}")
        return back("/app/users", "adviser_granted")

    @app.post("/app/advisers/{adviser_id}/revoke")
    async def advisers_revoke(adviser_id: str, request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        if not u.control.revoke_adviser(g[1].tenant_id, adviser_id):
            return html(not_found_page(), 404)
        g[0].audit(request.state.actor, "adviser.revoke", adviser_id)
        return back("/app/users", "adviser_revoked")

    def _dg_people(s):
        from . import digest as _dg
        return _dg.people_ids(s)

    @app.get("/app/users", response_class=HTMLResponse)
    def users_view(request: Request):
        return page(request, users_page, lambda s: {"users": u.control.list_users(s.tid), "roles": rbac.ROLES, "grants": u.control.list_grants(s.tid), "grant_roles": u.control.GRANT_ROLES, "digest_people": _dg_people(s)})

    @app.post("/app/users/{user_id}/digest")
    async def user_digest(user_id: str, request: Request):
        """Switch the daily digest on or off for one team member (it goes to their own sign-in email)."""
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        store, ctx, _, f = g
        person = u.control.get_user(ctx.tenant_id, user_id)
        if person is None:
            return html(not_found_page(), 404)
        from . import digest as _dg
        on = f.get("on") == "yes"
        _dg.set_person(store, user_id, on)
        store.audit(request.state.actor, "user.digest", f"{user_id} {'on' if on else 'off'}")
        return back("/app/users", "saved")

    @app.post("/app/users")
    async def users_create(request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        store, ctx, _, f = g
        try:
            u.control.create_user(ctx.tenant_id, f.get("email", ""), f.get("name", ""), f.get("role", ""), f.get("password", ""))
        except ValueError as e:
            return back("/app/users", err="user_" + ("password" if "password" in str(e) else "invalid"))
        store.audit(request.state.actor, "user.create", f"{f.get('email', '').strip().lower()} as {f.get('role')}")
        return back("/app/users", "user_created")

    @app.post("/app/users/{user_id}/update")
    async def users_update(user_id: str, request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        store, ctx, _, f = g
        me = _session(request)
        try:
            u.control.update_user(ctx.tenant_id, user_id, role=f.get("role") or None, active=(f.get("active") == "yes") if f.get("active") in ("yes", "no") else None, password=f.get("password") or None)
        except LookupError:
            return html(not_found_page(), 404)
        except ValueError as e:
            return back("/app/users", err="user_" + ("password" if "password" in str(e) else "last_owner" if "owner" in str(e) else "invalid"))
        store.audit(request.state.actor, "user.update", f"{user_id} role={f.get('role') or '-'} active={f.get('active') or '-'} password={'changed' if f.get('password') else '-'}")
        done = back("/app/users", "user_updated")
        if f.get("password") and me and me[1] and me[1].get("id") == user_id and not me[1].get("adviser"):       # your own new password keeps you in
            done.set_cookie(COOKIE, _session_value(ctx.tenant_id, user_id, int(u.now_fn().timestamp())), max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict", secure=secure, path="/app")
        return done

    @app.get("/app/privacy", response_class=HTMLResponse)
    def privacy_view(request: Request):
        return page(request, privacy_page, lambda s: {"open": s.list_privacy_requests("open"), "closed": s.list_privacy_requests("done")[-10:] + s.list_privacy_requests("rejected")[-10:]})

    @app.get("/app/privacy/register.csv")
    def privacy_register(request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        from fastapi.responses import Response
        from . import privacy as PV
        a[0].audit(request.state.actor, "privacy.register_export", "csv")
        return Response(PV.register_csv(a[0].list_privacy_requests(None), u.today_fn().isoformat()), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="privacy_register.csv"', "Cache-Control": "no-store"})

    @app.get("/app/privacy/{request_id}/export")
    def privacy_export(request_id: str, request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        rq = next((r for r in a[0].list_privacy_requests(None) if r["id"] == request_id), None)
        if rq is None:
            return html(not_found_page(), 404)
        import json as _j
        from fastapi.responses import Response
        from .privacy import export_buyer
        return Response(_j.dumps(export_buyer(a[0], rq["buyer_id"]), indent=2, default=str), media_type="application/json", headers={"Content-Disposition": 'attachment; filename="buyer-data.json"'})

    @app.post("/app/privacy/{request_id}/erase")
    async def privacy_erase(request_id: str, request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        rq = next((r for r in g[0].list_privacy_requests("open") if r["id"] == request_id), None)
        if rq is None:
            return html(not_found_page(), 404)
        from .privacy import erase_buyer
        res = erase_buyer(g[0], rq["buyer_id"], request.state.actor)
        g[0].close_privacy_request(request_id, "done", request.state.actor, "erased: " + ", ".join(f"{k}={v}" for k, v in res["removed"].items()) + "; kept: " + res["kept"])
        return back("/app/privacy", "privacy_done")

    @app.post("/app/privacy/{request_id}/close")
    async def privacy_close(request_id: str, request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        status = "rejected" if g[3].get("status") == "rejected" else "done"
        outcome = (g[3].get("outcome") or "").strip()
        if status == "rejected" and not outcome:
            return back("/app/privacy", err="privacy_reason")
        return back("/app/privacy", "privacy_done") if g[0].close_privacy_request(request_id, status, request.state.actor, outcome or "handled") else html(not_found_page(), 404)

    @app.get("/app/approvals", response_class=HTMLResponse)
    def approvals_view(request: Request):
        return page(request, approvals_page, lambda s: {"pending": s.list_approvals("pending"), "recent": (s.list_approvals("approved") + s.list_approvals("rejected"))[-10:], "required": s.get_setting("approval_firm_steps") == "1"})

    @app.post("/app/approvals/{approval_id}/decide")
    async def approvals_decide(approval_id: str, request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        try:
            ok = g[0].decide_approval(approval_id, g[3].get("decision") == "approve", request.state.actor)
        except PermissionError:
            return back("/app/approvals", err="self_approval")
        return back("/app/approvals", "approval_done") if ok else html(not_found_page(), 404)

    @app.get("/app/receivables.csv")
    def receivables_csv_view(request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        from fastapi.responses import Response
        from . import digest as DG
        sup = a[0].get_supplier()
        body = DG.receivables_csv([u.invoice_view(r, sup, u.today_fn(), u.rates) for r in a[0].list_invoices(include_paid=False)])
        return Response(body, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="receivables.csv"', "Cache-Control": "no-store"})

    @app.post("/app/settings/bot/pair")
    async def bot_pair(request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        from . import owner_bot as OB
        from .messaging import normalize_mobile
        phone = normalize_mobile(g[3].get("mobile", ""))
        if not phone:
            return back("/app/settings", err="bot_invalid")
        code, exp = OB.new_pair_code(), int(u.now_fn().timestamp()) + OB.PAIR_TTL_MIN * 60
        u.control.bot_new_pair(g[0].tid, OB.code_hash(code, phone), OB.PAIR_TTL_MIN * 60, now=u.now_fn().timestamp())
        g[0].set_setting("bot_pair_show", json.dumps({"code": code, "phone_tail": phone[-4:], "expires": exp}))
        g[0].audit(request.state.actor, "bot.pair_code", phone[-4:])
        return back("/app/settings", "bot_code")

    @app.post("/app/settings/bot/unpair")
    async def bot_unpair(request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        u.control.bot_unbind(g[0].tid)
        g[0].audit(request.state.actor, "bot.unpair", "")
        return back("/app/settings", "bot_unpaired")

    @app.post("/app/settings/pack")
    async def pack_choose(request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        from . import packs as PK
        try:
            PK.apply(g[0], g[3].get("pack", ""), request.state.actor)
        except ValueError:
            return back("/app/settings", err="pack_unknown")
        return back("/app/settings", "pack_saved")

    @app.post("/app/settings/digest")
    async def digest_switch(request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        on = g[3].get("on") == "yes"
        if on and not (g[0].get_supplier() or {}).get("email"):
            return back("/app/settings", err="digest_no_email")
        weekly = g[3].get("which") == "weekly"
        g[0].set_setting("weekly_enabled" if weekly else "digest_enabled", "1" if on else "0")
        g[0].audit(request.state.actor, "settings.weekly" if weekly else "settings.digest", "on" if on else "off")
        return back("/app/settings", "saved")

    @app.post("/app/settings/grievance")
    async def grievance_save(request: Request):
        """Who a buyer should write to about their personal data (shown in the footer of every buyer page). Empty email returns to the default address."""
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        from .channels import valid_email
        name, email = (g[3].get("name") or "").strip()[:80], (g[3].get("email") or "").strip()[:120]
        if email and not valid_email(email) or name and not email:
            return back("/app/settings", err="grievance_bad")
        g[0].set_setting("grievance_name", name)
        g[0].set_setting("grievance_email", email)
        g[0].audit(request.state.actor, "settings.grievance", f"{name or '-'} {email or 'default'}")
        return back("/app/settings", "saved")

    @app.post("/app/settings/approvals")
    async def approvals_switch(request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        on = g[3].get("on") == "yes"
        g[0].set_setting("approval_firm_steps", "1" if on else "0")
        g[0].audit(request.state.actor, "settings.approval_firm_steps", "on" if on else "off")
        return back("/app/approvals", "saved")

    @app.get("/app/export.zip")
    def export_zip(request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        from fastapi.responses import Response
        from .export_all import build_zip
        a[0].audit(request.state.actor, "data.export", "all.zip")
        return Response(build_zip(a[0], True, u.today_fn().isoformat()), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="dueclock_export.zip"', "Cache-Control": "no-store"})

    @app.get("/app/audit.csv")
    def audit_csv(request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        import csv, io
        from fastapi.responses import Response
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["seq", "at", "actor", "action", "detail", "prev_hash", "entry_hash"])
        for r in a[0].audit_export():
            w.writerow([r["seq"], r["at"], _csv_cell(r["actor"]), r["action"], _csv_cell(r["detail"]), r["prev_hash"], r["entry_hash"]])
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="audit.csv"'})

    @app.get("/app/report", response_class=HTMLResponse)
    def report_view(request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        return html(report_page(u.report(a[0], u.today_fn(), a[1].name), a[2], a[1].name))

    @app.get("/app/worklist", response_class=HTMLResponse)
    def worklist_page_view(request: Request):
        return page(request, worklist_page, lambda s: u.worklist(s, u.today_fn(), 50))

    @app.post("/app/anomalies/{anomaly_id}/dismiss")
    async def anomaly_dismiss(anomaly_id: str, request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        if not g[0].dismiss_anomaly(anomaly_id, "owner screen"):
            return html(not_found_page(), 404)
        return back("/app/insights", "dismissed")

    @app.get("/app/prefs", include_in_schema=False)
    def prefs(request: Request):
        """Larger text on or off, remembered in a cookie. Only returns to a path inside the owner screen."""
        nxt = request.query_params.get("next", "/app")
        r = RedirectResponse(nxt if nxt.startswith("/app") and not nxt.startswith("//") and "\\" not in nxt and "\n" not in nxt else "/app", status_code=303)
        r.set_cookie("dc_size", "large" if request.query_params.get("size") == "large" else "normal", max_age=365 * 86400, httponly=True, samesite="strict", secure=secure, path="/app")
        return r

    from . import pwa as _pwa
    for _path, (_body, _ctype, _hdr) in _pwa.assets().items():
        app.add_api_route(_path, _asset_route(_body, _ctype, _hdr), methods=["GET"], include_in_schema=False)

    @app.get("/app/treds", response_class=HTMLResponse)
    def treds_view(request: Request):
        from . import treds as TR
        def data(s):
            sup = s.get_supplier() or {}
            return {"rows": [{**i, **TR.assess(i, sup, u.today_fn())} for i in u.treds_items(s, u.today_fn())]}
        return page(request, treds_page, data)

    @app.get("/app/treds.zip")
    def treds_zip(request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        from fastapi.responses import Response
        from . import treds as TR
        a[0].audit(request.state.actor, "treds.package", "owner screen")
        return Response(TR.package(u.treds_items(a[0], u.today_fn()), a[0].get_supplier() or {}, u.today_fn()), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="treds-package.zip"', "Cache-Control": "no-store"})

    @app.get("/app/ask", response_class=HTMLResponse)
    def ask_view(request: Request):
        from .questions import answer, EXAMPLES
        q = (request.query_params.get("q") or "")[:300]
        prev = (request.query_params.get("prev") or "")[:300]
        return page(request, ask_page, lambda s: {"q": q, "examples": EXAMPLES, "result": answer(q, u.question_items(s, u.today_fn()), prev or None) if q.strip() else None})

    @app.get("/app/contacts", response_class=HTMLResponse)
    def contacts_view(request: Request):
        return page(request, contacts_page, lambda s: {"plan": None, "text": "", "overwrite": False, "updated": None})

    @app.post("/app/contacts")
    async def contacts_post(request: Request):
        """Paste a CSV of buyer names, mobiles and emails: preview what would change, then apply. Consent to reminders is a separate step."""
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        store, ctx, csrf, f = g
        from . import contacts_import as CI
        text, overwrite = f.get("text", ""), f.get("overwrite") == "yes"
        p = CI.plan(text, store.list_buyer_contacts(), overwrite)
        updated = None
        if f.get("action") == "apply" and not p["error"]:
            updated = CI.apply(store, p, request.state.actor)
        return html(contacts_page({"plan": p, "text": text, "overwrite": overwrite, "updated": updated}, csrf, ctx.name))

    @app.get("/app/insights", response_class=HTMLResponse)
    def insights(request: Request):
        return page(request, insights_page, lambda s: {**u.analytics(s, u.today_fn()), "bench": u.benchmarks(s) if u.benchmarks else None,
                                                  "trend": s.snapshots((u.today_fn() - timedelta(days=180)).isoformat())})

    @app.post("/app/settings/benchmarks")
    async def benchmarks_switch(request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        on = g[3].get("on") == "yes"
        g[0].set_setting("benchmark_share", "1" if on else "0")
        g[0].audit(request.state.actor, "settings.benchmark_share", "on" if on else "off")
        from . import benchmarks as B
        B._cache["data"] = None
        return back("/app/insights", "saved")

    @app.get("/app/insights.csv")
    def insights_csv(request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        import csv, io
        from fastapi.responses import Response
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["buyer", "invoices", "outstanding_inr", "overdue_inr", "max_overdue_days", "avg_overdue_days", "interest_inr"])
        for r in u.analytics(a[0], u.today_fn())["league"]:
            w.writerow([_csv_cell(r["buyer"]), r["invoices"], r["outstanding"], r["overdue"], r["max_overdue_days"], r["avg_overdue_days"], r["interest"]])
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="buyers.csv"'})

    @app.get("/app/payments", response_class=HTMLResponse)
    def payments(request: Request):
        q = " ".join(request.query_params.get("q", "").split())[:80]

        def data(s):
            views = [credit_view(s, c) for c in sorted(s.list_credits(), key=lambda c: (c["status"] == "matched", c["status"] == "ignored", c["txn_date"]))]
            found = [c for c in views if q.lower() in f'{c["narration"] or ""} {c["amount"]:.2f} {c["date"]}'.lower()]
            return {"summary": s.reconciliation_summary(), "open_invoices": s.matching_invoices(), "tally_receipts": s.invoices_with_unclaimed_receipts(), "credits": found, "total": len(views), "q": q}

        return page(request, payments_page, data)

    def settings_data(s, values=None, errors=None) -> Dict[str, Any]:
        from .validate import coverage_preview
        prof = values if values is not None else (s.get_supplier() or {})
        from . import packs as PK
        pk = PK.current(s)
        if pk and str(prof.get("activity") or "UNKNOWN").upper() == "UNKNOWN":
            prof = {**prof, "activity": pk["activity"]}                       # the chosen preset pre-fills the form; nothing is saved until the owner saves
        return {"reminders": s.reminder_stats(), "digest": s.get_setting("digest_enabled") == "1", "weekly": s.get_setting("weekly_enabled") == "1", "grievance": {"name": s.get_setting("grievance_name") or "", "email": s.get_setting("grievance_email") or ""}, "bot": _bot_state(s, u), "packs": PK.listing(), "pack": pk, "paused": s.get_setting("reminders_paused") == "1", "sender": u.engine.sender is not None,
                "languages": list(u.approved_languages), "preview": __import__("dataclasses").asdict(u.engine.run(s, dry_run=True)), "syncs": s.list_syncs(10),
                "profile": prof, "profile_errors": errors or {}, "profile_preview": coverage_preview(prof, s.list_invoices(include_paid=True)) if prof else coverage_preview({}, [])}

    @app.get("/app/settings", response_class=HTMLResponse)
    def settings(request: Request):
        return page(request, settings_page, settings_data)

    @app.post("/app/settings/business")
    async def save_business(request: Request):
        from .validate import clean_supplier
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        store, ctx, csrf, f = g
        clean, errors = clean_supplier(f, u.today_fn(), strict=True)
        if errors:
            shown = dict(f)                                                   # keep exactly what was typed so nothing is lost
            return html(settings_page(settings_data(store, shown, errors), csrf, ctx.name, "", "fields"), 400)
        store.set_supplier(clean, actor="owner screen")
        return back("/app/settings", "saved")

    @app.get("/app/invoices/{invoice_id}/settlement", response_class=HTMLResponse)
    def settlement_view(invoice_id: str, request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        row = a[0].get_invoice(invoice_id)
        if row is None:
            return html(not_found_page(), 404)
        from .evaluation import facts_from_row
        from .settlement import settle
        from . import rulings as _rl
        q = dict(request.query_params)
        v = u.invoice_view(row, a[0].get_supplier(), u.today_fn(), u.rates)
        from .schemas import SettlementIn
        num = lambda k: q[k].replace(",", "").strip() if q.get(k, "").strip() else None
        try:
            facts, sup = facts_from_row(row, a[0].get_supplier())
            what = SettlementIn(pay_on=q.get("pay_on") or None, pay_amount=num("pay_amount"), waive_interest_pct=num("waive") or 0.0, early_discount_pct=num("discount") or 0.0)     # the same bounds as the API
            res = settle(facts, sup, u.today_fn(), u.rates, _rl.current(), pay_on=what.pay_on, pay_amount=what.pay_amount,
                         waive_interest_pct=what.waive_interest_pct, early_discount_pct=what.early_discount_pct)
            return html(settlement_page(v, res, q, a[1].name))
        except (ValueError, KeyError):
            return html(settlement_page(v, {}, q, a[1].name, "Please check the numbers: percentages 0 to 100, a positive part payment, and a valid date."), 400)

    @app.get("/app/invoices/{invoice_id}/certificate", response_class=HTMLResponse)
    def certificate(invoice_id: str, request: Request, fmt: str = "html"):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        row = a[0].get_invoice(invoice_id)
        if row is None or u.certify is None:
            return html(not_found_page(), 404)
        cert = u.certify(a[0], row, u.today_fn())
        if fmt == "json":
            from fastapi.responses import JSONResponse
            return JSONResponse(cert, headers={"Content-Disposition": 'attachment; filename="certificate.json"'})
        from .certificate import render_html
        return html(render_html(cert))

    @app.post("/app/invoices/{invoice_id}/evidence")
    async def upload_evidence(invoice_id: str, request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        store, _, csrf = a
        fm = await request.form()
        if not same(str(fm.get("csrf", "")), csrf):
            return html(not_found_page().replace("Not found", "Request not allowed"), 403)
        request.state.typed = {k: [v] for k, v in fm.items() if isinstance(v, str)}          # not the file: a browser cannot be given one back
        if store.get_invoice(invoice_id) is None or u.store_evidence is None:
            return html(not_found_page(), 404)
        f = fm.get("file")
        if f is None or not hasattr(f, "read"):
            return back(f"/app/invoices/{invoice_id}", err="invalid")
        data = await f.read(5 * 1024 * 1024 + 1)
        try:
            u.store_evidence(store, invoice_id, str(fm.get("kind", "")), f.filename or "file", data, str(fm.get("note", "")), "owner screen")
        except ValueError:
            return back(f"/app/invoices/{invoice_id}", err="badfile")
        except OverflowError:
            return back(f"/app/invoices/{invoice_id}", err="toomany")
        return back(f"/app/invoices/{invoice_id}", "evidence")

    @app.get("/app/evidence/{evidence_id}/download")
    def evidence_download(evidence_id: str, request: Request):
        a = auth(request)
        row = a and a[0].get_evidence(evidence_id)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        if not row:
            return html(not_found_page(), 404)
        from fastapi.responses import Response
        return Response(row["data"], media_type=row["content_type"], headers={"Content-Disposition": f'attachment; filename="{row["filename"]}"', "X-Content-Type-Options": "nosniff"})

    @app.post("/app/evidence/{evidence_id}/delete")
    async def evidence_delete(evidence_id: str, request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        row = g[0].get_evidence(evidence_id, with_data=False)
        if row is None:
            return html(not_found_page(), 404)
        g[0].delete_evidence(evidence_id, "owner screen")
        return back(f"/app/invoices/{row['invoice_id']}", "evidence_removed")

    @app.get("/app/invoices/{invoice_id}/filing-pack")
    def filing_pack_download(invoice_id: str, request: Request):
        a = auth(request)
        row = a and a[0].get_invoice(invoice_id)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        if row is None or u.filing_pack is None:
            return html(not_found_page(), 404)
        from fastapi.responses import Response
        try:
            data = u.filing_pack(a[0], row["buyer_id"])
        except LookupError:
            return back(f"/app/invoices/{invoice_id}", err="nopack")
        return Response(data, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="filing-pack.zip"'})

    @app.get("/app/invoices/{invoice_id}/evidence/bundle")
    def evidence_bundle_download(invoice_id: str, request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        row = a[0].get_invoice(invoice_id)
        if row is None or u.bundle is None:
            return html(not_found_page(), 404)
        from fastapi.responses import Response
        return Response(u.bundle(a[0], row), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="evidence-bundle.zip"'})

    @app.get("/app/invoices/{invoice_id}", response_class=HTMLResponse)
    def invoice(invoice_id: str, request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        store, ctx, csrf = a
        row = store.get_invoice(invoice_id)
        if row is None:
            return html(not_found_page(), 404)
        q = request.query_params
        return html(invoice_page(invoice_data(store, u, row), csrf, ctx.name, q.get("msg", ""), q.get("err", "")))

    # ---- invoice actions
    async def invoice_action(request: Request, invoice_id: str, fn):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        store, _, _, f = g
        row = store.get_invoice(invoice_id)
        if row is None:
            return html(not_found_page(), 404)
        res = fn(store, row, f)
        return back(f"/app/invoices/{invoice_id}", *(res if isinstance(res, tuple) else (res,)))

    def _notice_ctx(store, invoice_id):
        row = store.get_invoice(invoice_id)
        if row is None:
            return None
        sup = store.get_supplier() or {}
        return row, sup, u.invoice_view(row, sup, u.today_fn(), u.rates)

    @app.api_route("/app/invoices/{invoice_id}/notice", methods=["GET", "POST"], response_class=HTMLResponse, include_in_schema=False)
    async def notice_view(invoice_id: str, request: Request):
        """Draft notices for one invoice: pick a kind and tone, read, edit, run the safety checks, download. Nothing is sent from here."""
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        store, ctx, csrf = a
        got = _notice_ctx(store, invoice_id)
        if got is None:
            return html(not_found_page(), 404)
        from . import notices as NT
        row, sup, view = got
        q = request.query_params
        kind = q.get("kind", "reminder") if q.get("kind") in NT.KINDS else "reminder"
        tone = q.get("tone") if q.get("tone") in NT.TONES[kind] else NT.TONES[kind][0]
        edited = None
        problems = None
        if request.method == "POST":
            f = await form(request)
            if not same(f.get("csrf", ""), csrf):
                return html(not_found_page().replace("Not found", "Request not allowed"), 403)
            edited = f.get("text", "")[:20000]
            problems = NT.check_text(edited, kind, view, sup, u.today_fn())
            if f.get("download") == "pdf" and not problems:
                from fastapi.responses import Response
                from . import pdfwrite as PW
                st = NT.render(kind, tone, view=view, supplier=sup, today=u.today_fn())["status"]
                lh = [sup.get("business_name") or "[Seller name]"] + [x for x in (("GSTIN " + sup["gstin"]) if sup.get("gstin") else "", ("Udyam " + sup["udyam_number"]) if sup.get("udyam_number") else "", sup.get("email") or "") if x]
                pdf = PW.render(lh, NT.KINDS[kind], edited, ("DRAFT: this wording has not been reviewed by a lawyer. " if st != "approved" else "") + f"Prepared with DueClock on {u.today_fn().isoformat()} for invoice {view['invoice_number']}. DueClock does not send notices.")
                store.audit(request.state.actor, "notice.export", f"{invoice_id} {kind}:{tone} pdf {PW.sha256(pdf)[:12]}")
                return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="notice-{kind}.pdf"', "Cache-Control": "no-store"})
            if f.get("download") and not problems:
                from fastapi.responses import Response
                store.audit(request.state.actor, "notice.export", f"{invoice_id} {kind}:{tone} edited")
                return Response(edited, media_type="text/plain; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="notice-{kind}.txt"', "Cache-Control": "no-store"})
        out = NT.render(kind, tone, view=view, supplier=sup, today=u.today_fn())
        store.audit(request.state.actor, "notice.render", f"{invoice_id} {kind}:{tone} {out['sha256'][:12] or 'withheld'}")
        return html(notice_page(invoice_id, view, out, edited, problems, csrf, ctx.name))

    @app.post("/app/invoices/{invoice_id}/terms")
    async def act_terms_offer(invoice_id: str, request: Request):
        def fn(s, r, f):
            try:
                days = int(f.get("days", ""))
            except ValueError:
                days = 0
            if not 1 <= days <= 45:                                   # unlike the clamped agreement form, a number outside the law's range is refused, not silently changed
                return ("", "invalid_days")
            if s.create_terms_offer(r["buyer_id"], days, f.get("note", ""), request.state.actor, (s.get_supplier() or {}).get("business_name") or "the seller") is None:
                return ("", "invalid")
            return "terms_offered"
        return await invoice_action(request, invoice_id, fn)

    @app.post("/app/invoices/{invoice_id}/terms/withdraw")
    async def act_terms_withdraw(invoice_id: str, request: Request):
        return await invoice_action(request, invoice_id, lambda s, r, f: ("terms_withdrawn" if s.withdraw_terms(r["buyer_id"], request.state.actor) else ("", "conflict")))

    @app.get("/app/invoices/{invoice_id}/terms/{offer_id}/evidence")
    def terms_evidence_view(invoice_id: str, offer_id: str, request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        from fastapi.responses import Response
        row, ev = a[0].get_invoice(invoice_id), a[0].terms_evidence(offer_id)
        if row is None or ev is None or ev["buyer_id"] != row["buyer_id"]:
            return html(not_found_page(), 404)
        return Response(json.dumps(ev, indent=2), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="terms-{offer_id[:8]}.json"', "Cache-Control": "no-store"})

    @app.post("/app/invoices/{invoice_id}/agreement")
    async def act_agreement(invoice_id: str, request: Request):
        return await invoice_action(request, invoice_id, lambda s, r, f: (s.set_buyer_agreement(r["buyer_id"], f.get("value") == "yes", "owner screen", _days(f.get("days"))), "agreement")[1])

    @app.post("/app/invoices/{invoice_id}/extractions/{extraction_id}/decide")
    async def act_extraction(invoice_id: str, extraction_id: str, request: Request):
        def fn(s, r, f):
            x = s.get_extraction(extraction_id)
            if x is None or x["invoice_id"] != r["id"]:
                return ("", "doc_gone")
            res = s.decide_extraction(extraction_id, f.get("decision") == "apply", request.state.actor)
            return {"applied": "doc_applied", "dismissed": "doc_dismissed"}.get(res or "", ("", "doc_gone"))
        return await invoice_action(request, invoice_id, fn)

    @app.post("/app/invoices/{invoice_id}/adjustments")
    async def act_adjustment(invoice_id: str, request: Request):
        def fn(s, r, f):
            try:
                on = date.fromisoformat(f.get("date", ""))
            except ValueError:
                return ("", "invalid_date")
            if on > u.today_fn():
                return ("", "invalid_date")
            try:
                amount = form_amount(f.get("amount"))
            except ValueError:
                return ("", "invalid_amount")
            if not 0 < amount <= 1e9:
                return ("", "invalid_amount")
            try:
                u.add_adjustment(s, invoice_id, f.get("kind", ""), on, amount, (f.get("note") or "")[:200], "owner screen")
            except (ValueError, LookupError) as ex:
                from .adjustments import AlreadyRecorded
                return ("", "already_recorded" if isinstance(ex, AlreadyRecorded) else "invalid")
            return "adjustment"
        return await invoice_action(request, invoice_id, fn)

    @app.post("/app/invoices/{invoice_id}/adjustments/{adjustment_id}/delete")
    async def act_adjustment_delete(invoice_id: str, adjustment_id: str, request: Request):
        def fn(s, r, f):
            if not s.delete_adjustment(adjustment_id, invoice_id):
                return ("", "conflict")
            s.audit("owner screen", "adjustment.delete", f"{invoice_id} {adjustment_id}")
            return "adjustment_removed"
        return await invoice_action(request, invoice_id, fn)

    @app.post("/app/invoices/{invoice_id}/optin")
    async def act_optin(invoice_id: str, request: Request):
        def fn(s, r, f):
            if f.get("opt") == "no":
                opt_out_number(s, normalize_mobile(r.get("buyer_mobile")), u.now_fn().isoformat(timespec="seconds"), also=r["buyer_id"], actor="seller"); return "optout"
            if f.get("confirm") != "on":
                return ("", "consent")
            from .channels import valid_email
            extra = [c for c in ("sms", "email") if f.get("ch_" + c) == "on"]
            email = (f.get("email") or "").strip() or None
            if (email and not valid_email(email)) or ("email" in extra and not email):
                return ("", "invalid_email")                             # check before recording anything
            s.set_opt_in(r["buyer_id"], "owner screen: seller confirms the buyer agreed", u.now_fn().isoformat(timespec="seconds"))
            if extra or email or f.get("preferred") in ("sms", "email"):
                s.set_contact(r["buyer_id"], email, f.get("preferred") if f.get("preferred") in ("sms", "email") else None, extra, "owner screen")
            return "optin"
        return await invoice_action(request, invoice_id, fn)

    @app.post("/app/invoices/{invoice_id}/pause")
    async def act_pause(invoice_id: str, request: Request):
        return await invoice_action(request, invoice_id, lambda s, r, f: (s.set_invoice_paused(r["id"], f.get("value") == "yes"), "saved")[1])

    @app.post("/app/invoices/{invoice_id}/link")
    async def act_link(invoice_id: str, request: Request):
        def fn(s, r, f):
            s.create_link(r["id"], (u.now_fn() + timedelta(days=u.link_ttl_days)).isoformat(timespec="seconds")); s.audit("owner screen", "link.create", r["id"]); return "link"
        return await invoice_action(request, invoice_id, fn)

    @app.post("/app/invoices/{invoice_id}/link/revoke")
    async def act_revoke(invoice_id: str, request: Request):
        return await invoice_action(request, invoice_id, lambda s, r, f: (s.revoke_links(r["id"]), s.audit("owner screen", "link.revoke", r["id"]), "revoked")[2])

    @app.post("/app/invoices/{invoice_id}/dispute/resolve")
    async def act_resolve(invoice_id: str, request: Request):
        def fn(s, r, f):
            from . import disputes as DP
            try:
                payload = DP.resolution_payload(f.get("outcome") or None, f.get("note", ""), f.get("reply", ""))
            except ValueError:
                return ("", "invalid")
            if s.resolve_dispute(r["id"]):
                s.add_event(r["id"], None, "dispute_resolved", payload, at=u.now_fn().isoformat(timespec="seconds")); s.audit("owner screen", "dispute.resolve", f"{r['id']} {payload.get('outcome') or 'no outcome recorded'}")
            return "resolved"
        return await invoice_action(request, invoice_id, fn)

    # ---- payments actions
    async def pay_action(request: Request, fn, ok_msg: str):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        store, _, _, f = g
        try:
            done = fn(store, f)
        except reconcile.ReconError as e:
            if "exceeds" in str(e):
                return back("/app/payments", err="over_assigned")
            return back("/app/payments", err="invalid" if e.status == 422 else "conflict")
        except ValueError:
            return back("/app/payments", err="invalid")
        if ok_msg == "imported":
            return imported(done)
        return back("/app/payments", ok_msg)

    def imported(r: Dict[str, Any]) -> RedirectResponse:
        """Say what a statement import really did."""
        if r["imported"]:
            return back("/app/payments", "imported_part" if r["errors"] else "imported")
        if r["duplicates"]:
            return back("/app/payments", "imported_before")
        return back("/app/payments", err="nothing_imported")

    @app.post("/app/credits/import")
    async def act_import(request: Request):
        return await pay_action(request, lambda s, f: reconcile.import_credits(s, parse_csv(f.get("text", ""))), "imported")

    @app.post("/app/credits/import-pdf")
    async def act_import_pdf(request: Request):
        """A bank statement PDF (with a text layer) uploaded from the payments page. Credits are read, debits ignored; rows it cannot classify are listed, not guessed."""
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        store, _ctx, csrf = a
        request.state.typed = {}                                                   # only a file to send, but the reason still belongs beside its form
        try:
            async with request.form() as fm:
                if not same(str(fm.get("csrf", "")), csrf):
                    return html(not_found_page().replace("Not found", "Request not allowed"), 403)
                up = fm.get("file")
                data = await up.read(5 * 1024 * 1024 + 1) if up is not None and hasattr(up, "read") else b""
        except Exception:                                                          # noqa: BLE001 - a malformed upload is a user error, not a server error
            return back("/app/payments", err="invalid")
        if not data.startswith(b"%PDF") or len(data) > 5 * 1024 * 1024:
            return back("/app/payments", err="invalid")
        from .bank_import import parse_pdf
        parsed = parse_pdf(data)
        if parsed.errors and not parsed.credits:
            return back("/app/payments", err="invalid")
        try:
            done = reconcile.import_credits(store, parsed)
        except reconcile.ReconError as e:
            return back("/app/payments", err="invalid" if e.status == 422 else "conflict")
        store.audit(request.state.actor, "credits.import_pdf", f"{len(parsed.credits)} credit(s), {parsed.ignored_debits} debit(s) ignored, {len(parsed.errors)} row(s) not read")
        return imported(done)

    @app.post("/app/matches/{match_id}/{verb}")
    async def act_match(match_id: str, verb: str, request: Request):
        fns = {"confirm": (lambda s, f: reconcile.confirm(s, match_id, "owner screen", u.now_fn().isoformat(timespec="seconds"), _answer(f)), "confirmed"),
               "reject": (lambda s, f: reconcile.reject(s, match_id, "owner screen"), "rejected"),
               "unconfirm": (lambda s, f: reconcile.unconfirm(s, match_id, "owner screen"), "undone")}
        if verb not in fns:
            return html(not_found_page(), 404)
        return await pay_action(request, *fns[verb])

    @app.post("/app/credits/{credit_id}/manual")
    async def act_manual(credit_id: str, request: Request):
        def fn(s, f):
            amount = form_amount(f.get("amount"))
            inv = s.get_invoice(f.get("invoice_id", ""))
            if inv is None:
                raise reconcile.ReconError("invoice not found", 422)
            reconcile.assign_manually(s, credit_id, [{"invoice_id": inv["id"], "invoice_number": inv["invoice_number"], "paise": to_paise(amount)}], "owner screen", u.now_fn().isoformat(timespec="seconds"), _answer(f))
        return await pay_action(request, fn, "manual")

    @app.post("/app/credits/{credit_id}/ignore")
    async def act_ignore(credit_id: str, request: Request):
        return await pay_action(request, lambda s, f: reconcile.ignore_credit(s, credit_id, "owner screen"), "ignored")

    # ---- settings
    @app.post("/app/settings/reminders")
    async def act_reminders(request: Request):
        g = await guarded(request)
        if isinstance(g, (HTMLResponse, RedirectResponse)):
            return g
        store, _, _, f = g
        pause = f.get("value") == "pause"
        store.set_setting("reminders_paused", "1" if pause else "0")
        store.audit("owner screen", "reminders.pause" if pause else "reminders.resume", "")
        return back("/app/settings", "paused" if pause else "resumed")
