"""One page per buyer (F03-F06): what they owe, how to reach them, and everything that has happened, with a place to write down a call.

A follow-up is the owner's own note of a call, visit or message. It changes nothing by itself. If a date the buyer named is entered *and* bills are
ticked, that date is recorded as their promise on those bills, which holds reminders until then; the owner is told so next to the boxes.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from html import escape as e
from typing import Any, Callable, Dict, List, Optional

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response

from .buyer_page import StatementRow, fmt_date, statement_csv
from .channels import valid_email
from .messaging import normalize_mobile
from .money import counted, rupees_sign
from .store import ist_date, ist_stamp

KINDS = {"call": "Phone call", "visit": "Visit", "message": "Message", "other": "Other"}
OUTCOMES = {"promised": "Promised to pay", "will_check": "Will check and come back", "no_answer": "No answer", "problem": "Says something is wrong", "note": "Note only"}
PROMISE_MAX_DAYS = 180
REPEAT_SECONDS = 120
NOTE_MAX = 500
TIMELINE = 60


def _date(raw: str) -> Optional[date]:
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _just_saved(earlier: List[Dict[str, Any]], entry: Dict[str, Any], now: str) -> bool:
    if not earlier or any((earlier[0][k] or "") != (v or "") for k, v in entry.items()):
        return False
    return abs((datetime.fromisoformat(now) - datetime.fromisoformat(earlier[0]["at"])).total_seconds()) < REPEAT_SECONDS


def latest_contacts(store: Any) -> Dict[str, Dict[str, Any]]:
    """For the Today list: each buyer's most recent follow-up, and the call-again date it set (a later follow-up replaces an earlier plan)."""
    out: Dict[str, Dict[str, Any]] = {}
    for f in store.followups():                                             # newest first
        if f["buyer_id"] not in out:
            out[f["buyer_id"]] = {"last_contact": {"on": date.fromisoformat(ist_date(f["at"])), "kind": KINDS.get(f["kind"], f["kind"]).lower(), "outcome": OUTCOMES.get(f["outcome"], f["outcome"]).lower()},
                                  "call_again": date.fromisoformat(f["next_date"]) if f["next_date"] else None}
    return out


def gather(store: Any, buyer_id: str, today: date, rates: Any, invoice_view: Callable) -> Optional[Dict[str, Any]]:
    buyer = store.get_buyer(buyer_id)
    if buyer is None:
        return None
    supplier, bills, happened = store.get_supplier(), [], []
    for r in store.list_invoices(include_paid=True):
        if r["buyer_id"] != buyer_id:
            continue
        v = invoice_view(r, supplier, today, rates)
        if v["outstanding"] > 0:
            bills.append({"id": r["id"], "number": r["invoice_number"], "outstanding": v["outstanding"], "due": date.fromisoformat(v["clock"]["due_date"]),
                          "overdue_days": v["clock"]["overdue_days"], "status": r["status"], "promised": r.get("promised_date"),
                          "raised": date.fromisoformat(r["invoice_date"]), "amount": v["amount"]})
        for ev in store.events_for_invoice(r["id"]):
            text = _buyer_event(r["invoice_number"], ev)
            if text:
                happened.append((ev["at"], text))
        for rem in store.events_for_steps(r["id"]):
            if rem.get("sent_at"):
                happened.append((rem["sent_at"], f"Reminder sent for {r['invoice_number']}"))
    for c in store.consent_history(buyer_id):
        happened.append((c["at"], f"Consent to {c['channel']} messages {c['action']} ({c['source']})"))
    notes = store.followups(buyer_id)
    for f in notes:
        parts = [f"{KINDS.get(f['kind'], f['kind'])}: {OUTCOMES.get(f['outcome'], f['outcome']).lower()}"]
        if f["promised_date"]:
            parts.append(f"date given {fmt_date(date.fromisoformat(f['promised_date']))}" + (f" for {f['invoice_numbers']}" if f["invoice_numbers"] else ""))
        if f["next_date"]:
            parts.append(f"call again on {fmt_date(date.fromisoformat(f['next_date']))}")
        if f["note"]:
            parts.append(f["note"])
        happened.append((f["at"], ". ".join(parts)))
    bills.sort(key=lambda b: (-b["overdue_days"], b["due"], b["number"]))
    happened.sort(key=lambda x: x[0], reverse=True)
    return {"buyer": buyer, "bills": bills, "happened": happened, "notes": notes, "today": today}


def _buyer_event(number: str, ev: Dict[str, Any]) -> str:
    p = ev.get("payload") or {}
    if ev["kind"] == "promise" and not p.get("by_owner"):
        return f"Buyer promised to pay {number} on {fmt_date(date.fromisoformat(p['date']))}" if p.get("date") else f"Buyer promised to pay {number}"
    if ev["kind"] == "dispute":
        return f"Buyer disputed {number}: {p.get('reason', '')}"
    if ev["kind"] == "dispute_resolved":
        return f"Dispute on {number} closed"
    if ev["kind"] == "received":
        return f"Buyer confirmed receiving the goods for {number}"
    return ""


def body(d: Dict[str, Any], csrf: str) -> str:
    b, today = d["buyer"], d["today"]
    bid, hidden = e(b["id"]), f'<input type="hidden" name="csrf" value="{e(csrf)}">'
    owed = sum(x["outstanding"] for x in d["bills"])
    late = sum(x["outstanding"] for x in d["bills"] if x["overdue_days"] > 0)
    agreed = bool(b.get("opt_in_at")) and not b.get("opted_out_at")
    state = (f"Agreed to reminders on {fmt_date(date.fromisoformat(ist_date(b['opt_in_at'])))}." if agreed else
             f"Asked to stop on {fmt_date(date.fromisoformat(ist_date(b['opted_out_at'])))}." if b.get("opted_out_at") else "Has not agreed to reminders yet.")
    consent = (f'<form method="post" action="/app/buyers/{bid}/consent">{hidden}<input type="hidden" name="back" value="record">'
               + ('<input type="hidden" name="opt" value="no"><button class="alt" type="submit">Withdraw consent</button>' if agreed else
                  '<input type="hidden" name="opt" value="yes"><label><input type="checkbox" name="confirm" value="on" required> They agreed to WhatsApp reminders</label><p><button type="submit">Record consent</button></p>')
               + "</form>")
    rows = "".join(f'<tr><td><a href="/app/invoices/{e(x["id"])}">{e(x["number"])}</a></td><td class="n">{e(rupees_sign(x["outstanding"]))}</td><td>{e(fmt_date(x["due"]))}</td>'
                   f'<td>{e(counted(x["overdue_days"], "day") + " late" if x["overdue_days"] > 0 else "not due")}'
                   + (", disputed" if x["status"] == "DISPUTED" else "") + (f", promised for {e(fmt_date(date.fromisoformat(x['promised'])))}" if x["promised"] and x["promised"] >= today.isoformat() else "")
                   + "</td></tr>" for x in d["bills"])
    bills = (f'<div class="c"><h2>Open bills</h2><table class="stack"><thead><tr><th>Invoice</th><th class="n">Outstanding</th><th>Due</th><th>Position</th></tr></thead><tbody>{rows}</tbody></table></div>'
             if rows else '<div class="c"><h2>Open bills</h2><p class="muted">Nothing is owed now.</p></div>')
    boxes = "".join(f'<label><input type="checkbox" name="bill_{e(x["id"])}" value="on"> {e(x["number"])} · {e(rupees_sign(x["outstanding"]))}</label>'
                    for x in d["bills"] if x["status"] != "DISPUTED")
    promise = (f'<fieldset><legend>If they named a payment date</legend><label for="fp">Date they gave</label><input id="fp" type="date" name="promised" min="{today.isoformat()}" max="{(today + timedelta(days=PROMISE_MAX_DAYS)).isoformat()}">'
               f'<p class="muted">Tick the bills it covers. Reminders for those bills wait until that date. A buyer who has agreed to messages also gets one confirming it.</p>{boxes}</fieldset>') if boxes else ""
    record = (f'<div class="c"><h2>Write down a follow-up</h2><form method="post" action="/app/buyers/{bid}/followups">{hidden}'
              '<div class="row"><div><label for="fk">How</label><select id="fk" name="kind">' + "".join(f'<option value="{k}">{v}</option>' for k, v in KINDS.items()) + "</select></div>"
              '<div><label for="fo">What happened</label><select id="fo" name="outcome" required><option value="">Choose…</option>' + "".join(f'<option value="{k}">{v}</option>' for k, v in OUTCOMES.items()) + "</select></div></div>"
              f'<label for="fn">Note (optional)</label><textarea id="fn" name="note" rows="3" maxlength="{NOTE_MAX}"></textarea>{promise}'
              f'<label for="fx">Call again on (optional)</label><input id="fx" type="date" name="next" min="{(today + timedelta(days=1)).isoformat()}">'
              '<p><button type="submit">Save follow-up</button></p></form></div>')
    contact = (f'<div class="c"><h2>How to reach them</h2><p>{state}</p>{consent}<form method="post" action="/app/buyers/{bid}/contact">{hidden}'
               f'<div class="row"><div><label for="cm">Mobile (WhatsApp)</label><input id="cm" name="mobile" inputmode="tel" maxlength="20" value="{e(b.get("mobile") or "")}"></div>'
               f'<div><label for="ce">Email</label><input id="ce" name="email" type="email" maxlength="200" value="{e(b.get("email") or "")}"></div></div>'
               '<p class="muted">Changing the number removes their consent: it was given for the old number.</p><button class="alt" type="submit">Save contact</button></form></div>')
    deletable = "".join(f'<li>{e(fmt_date(date.fromisoformat(ist_date(f["at"]))))} {e(KINDS.get(f["kind"], f["kind"]).lower())}'
                        f'<form method="post" action="/app/buyers/{bid}/followups/{e(f["id"])}/delete" class="inl">{hidden}<button class="alt red" type="submit">Delete note</button></form></li>' for f in d["notes"][:5])
    mistakes = f'<details><summary class="muted">Wrote something wrong? Delete a recent note</summary><ul>{deletable}</ul></details>' if deletable else ""
    lines = "".join(f'<li><span class="muted">{e(ist_stamp(at))}</span> {e(text)}</li>' for at, text in d["happened"][:TIMELINE])
    history = ('<div class="c"><h2>History</h2>' + (f"<ul>{lines}</ul>" if lines else '<p class="muted">Nothing yet.</p>') + mistakes + "</div>")
    number = normalize_mobile(b.get("mobile"))
    reach = (f'<a href="tel:+{e(number)}">Call {e(b["mobile"])}</a> · ' if number else "") + (f'<a href="/app/buyers/{bid}/statement">Statement to send them</a>' if d["bills"] else "")
    return (f'<p><a href="/app/buyers">&larr; Buyers</a></p><h1>{e(b["name"])}</h1><p class="lead{" late" if late else ""}"><b>{e(rupees_sign(owed))}</b> '
            f'<span>{e("owed on " + counted(len(d["bills"]), "bill") + (", " + rupees_sign(late) + " late" if late else ""))}</span></p>' + (f'<p>{reach}</p>' if reach else "") + f'{bills}{record}{contact}{history}')


def statement(d: Dict[str, Any], supplier: Dict[str, Any]) -> str:
    """What this buyer owes, on one sheet to print or save and send. Balances and dates only: interest is a claim the owner makes separately."""
    b, bills, today = d["buyer"], d["bills"], d["today"]
    seller = supplier.get("business_name") or "Your supplier"
    rows = "".join(f'<tr><td>{e(x["number"])}</td><td>{e(fmt_date(x["raised"]))}</td><td>{e(fmt_date(x["due"]))}</td><td class="n">{e(rupees_sign(x["amount"]))}</td>'
                   f'<td class="n">{e(rupees_sign(x["outstanding"]))}</td><td>{e(counted(x["overdue_days"], "day") + " late" if x["overdue_days"] > 0 else "not due")}'
                   f'{", you have raised a problem" if x["status"] == "DISPUTED" else ""}</td></tr>' for x in bills)
    owed, late = sum(x["outstanding"] for x in bills), sum(x["outstanding"] for x in bills if x["overdue_days"] > 0)
    pay = f'<p>You can pay by UPI to <b translate="no">{e(supplier["upi_vpa"])}</b>. Please quote the invoice numbers.</p>' if supplier.get("upi_vpa") else ""
    table = (f'<table class="stack"><thead><tr><th>Invoice</th><th>Date</th><th>Due</th><th class="n">Billed</th><th class="n">Still owed</th><th>Position</th></tr></thead><tbody>{rows}</tbody></table>'
             f'<p><b>Total still owed: {e(rupees_sign(owed))}</b>' + (f", of which {e(rupees_sign(late))} is past its due date" if late else "") + f".</p>{pay}") if rows else "<p>Nothing is owed.</p>"
    return (f'<p class="noprint"><a href="/app/buyers/{e(b["id"])}">&larr; {e(b["name"])}</a> · <a href="/app/buyers/{e(b["id"])}/statement.csv">Download as CSV</a></p>'
            f'<p class="noprint muted">To send it, use your browser\'s Print and choose Save as PDF. DueClock does not send it.</p>'
            f'<h1>Statement of account</h1><p>From <b>{e(seller)}</b> to <b>{e(b["name"])}</b>, as of {e(fmt_date(today))}.</p><div class="c">{table}'
            '<p class="muted">If any of this does not match your records, please tell us.</p></div>')


def mount_buyer_record(app: FastAPI, *, auth: Callable, guarded: Callable, html: Callable, layout: Callable, not_found: Callable, today_fn: Callable, now_fn: Callable,
                       rates: Any, invoice_view: Callable) -> None:
    def to(buyer_id: str, **q: str) -> RedirectResponse:
        tail = "&".join(f"{k}={v}" for k, v in q.items())
        return RedirectResponse(f"/app/buyers/{buyer_id}" + (f"?{tail}" if tail else ""), status_code=303)

    @app.get("/app/buyers/{buyer_id}", include_in_schema=False)
    def record(buyer_id: str, request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        store, ctx, csrf = a
        d = gather(store, buyer_id, today_fn(), rates, invoice_view)
        if d is None:
            return html(not_found(), 404)
        return html(layout(d["buyer"]["name"], body(d, csrf), active="buyers", csrf=csrf, seller=ctx.name,
                           flash=request.query_params.get("msg", ""), err=request.query_params.get("err", "")))

    async def open_for_change(request: Request, buyer_id: str):
        g = await guarded(request)
        if not isinstance(g, tuple):
            return g
        if g[0].get_buyer(buyer_id) is None:
            return html(not_found(), 404)
        return g

    @app.get("/app/buyers/{buyer_id}/statement", include_in_schema=False)
    def print_statement(buyer_id: str, request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        store, ctx, csrf = a
        d = gather(store, buyer_id, today_fn(), rates, invoice_view)
        if d is None:
            return html(not_found(), 404)
        return html(layout("Statement", statement(d, store.get_supplier() or {}), active="buyers", csrf=csrf, seller=ctx.name))

    @app.get("/app/buyers/{buyer_id}/statement.csv", include_in_schema=False)
    def statement_file(buyer_id: str, request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        d = gather(a[0], buyer_id, today_fn(), rates, invoice_view)
        if d is None:
            return html(not_found(), 404)
        rows = [StatementRow(x["number"], x["raised"], x["due"], x["outstanding"], "DISPUTED" if x["status"] == "DISPUTED" else ("OVERDUE" if x["overdue_days"] > 0 else "OPEN"), x["overdue_days"])
                for x in d["bills"]]
        return Response(statement_csv(rows), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="statement.csv"', "Cache-Control": "no-store"})

    @app.post("/app/buyers/{buyer_id}/followups", include_in_schema=False)
    async def add(buyer_id: str, request: Request):
        g = await open_for_change(request, buyer_id)
        if not isinstance(g, tuple):
            return g
        store, _, _, f = g
        kind, outcome = f.get("kind", ""), f.get("outcome", "")
        if kind not in KINDS or outcome not in OUTCOMES:
            return to(buyer_id, err="invalid")
        today, raw, raw_next = today_fn(), f.get("promised", "").strip(), f.get("next", "").strip()
        promised, again = _date(raw), _date(raw_next)
        if (raw and (promised is None or not today <= promised <= today + timedelta(days=PROMISE_MAX_DAYS))) or (raw_next and (again is None or again <= today)):
            if raw_next and (again is None or again <= today):
                request.state.bad_field = ("next", "Not saved: choose a day after today to call again, or leave it empty.")
            else:
                request.state.bad_field = ("promised", f"Not saved: the date they gave must be from today to {PROMISE_MAX_DAYS} days ahead.")
            return to(buyer_id, err="invalid_date")
        ticked = [r for r in (store.get_invoice(k[5:]) for k, v in f.items() if k.startswith("bill_") and v == "on")
                  if r is not None and r["buyer_id"] == buyer_id and r["outstanding_paise"] > 0 and r["status"] not in ("DISPUTED", "PAID")]
        if ticked and promised is None:
            request.state.bad_field = ("promised", "Not saved: you ticked bills, so enter the date they gave.")
            return to(buyer_id, err="invalid_date")
        actor, now = request.state.actor, now_fn().isoformat(timespec="seconds")
        entry = {"kind": kind, "outcome": outcome, "note": f.get("note", "").strip()[:NOTE_MAX], "promised_date": promised.isoformat() if promised else None,
                 "next_date": again.isoformat() if again else None, "invoice_numbers": ", ".join(sorted(r["invoice_number"] for r in ticked))}
        if _just_saved(store.followups(buyer_id), entry, now):                  # a double click or a resent form
            return to(buyer_id, msg="saved")
        store.add_followup(buyer_id, *entry.values(), actor, now)
        for r in ticked:
            store.set_promise(r["id"], promised.isoformat())
            store.add_event(r["id"], None, "promise", {"date": promised.isoformat(), "by_owner": True}, at=now)
        return to(buyer_id, msg="saved")

    @app.post("/app/buyers/{buyer_id}/followups/{followup_id}/delete", include_in_schema=False)
    async def delete(buyer_id: str, followup_id: str, request: Request):
        g = await open_for_change(request, buyer_id)
        if not isinstance(g, tuple):
            return g
        g[0].delete_followup(followup_id, buyer_id, request.state.actor)
        return to(buyer_id, msg="saved")

    @app.post("/app/buyers/{buyer_id}/contact", include_in_schema=False)
    async def contact(buyer_id: str, request: Request):
        g = await open_for_change(request, buyer_id)
        if not isinstance(g, tuple):
            return g
        store, _, _, f = g
        mobile, email = f.get("mobile", "").strip(), f.get("email", "").strip()
        if mobile and not normalize_mobile(mobile):
            return to(buyer_id, err="invalid_mobile")
        if email and not valid_email(email):
            return to(buyer_id, err="invalid_email")
        before = store.get_buyer(buyer_id)
        store.replace_mobile(buyer_id, mobile or None, request.state.actor)
        if email != (before.get("email") or ""):
            channels = [c for c in (before.get("consent_channels") or "").split(",") if c and c != "email"]          # agreement to email was for the old address
            store.set_contact(buyer_id, email or None, before.get("preferred_channel") if before.get("preferred_channel") != "email" else None, channels, request.state.actor)
        return to(buyer_id, msg="saved")
