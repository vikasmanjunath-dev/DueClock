"""The Buyers screen (E07): who owes what, whether each buyer agreed to reminders, and recording or withdrawing that agreement in one place.

Consent is a fact about a buyer, not about an invoice. Recording it always needs the owner's explicit tick for that one buyer; there is deliberately no "agree for all".
"""
from __future__ import annotations

from datetime import date
from html import escape as e
from typing import Any, Callable, Dict, List

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse

from .messaging import normalize_mobile
from .buyer_assistant import opt_out_number
from .buyer_page import fmt_date
from .money import rupees_sign
from .polish import label_cells
from .store import ist_date

SHOWN = 200


def buyer_rows(store: Any, today: date, rates: Any, invoice_view: Callable[..., Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One row per buyer with money open: buyers still to be asked come first, largest overdue amount first."""
    supplier, found = store.get_supplier(), {}
    for r in store.list_invoices(include_paid=False):
        v = invoice_view(r, supplier, today, rates)
        if v["outstanding"] <= 0:
            continue
        b = found.get(r["buyer_id"])
        if b is None:
            b = found[r["buyer_id"]] = {"id": r["buyer_id"], "name": r["buyer_name"], "invoices": 0, "outstanding": 0.0, "overdue": 0.0, "oldest": 0, "first": r["id"],
                                        "mobile": r.get("buyer_mobile") or "", "opt_in_at": r.get("opt_in_at"), "opted_out_at": r.get("opted_out_at")}
        b["invoices"] += 1
        b["outstanding"] += v["outstanding"]
        days = v["clock"]["overdue_days"]
        if days > 0:
            b["overdue"] += v["outstanding"]
        if days > b["oldest"]:
            b["oldest"], b["first"] = days, r["id"]
    agreed = lambda b: bool(b["opt_in_at"] and not b["opted_out_at"])
    return sorted(found.values(), key=lambda b: (agreed(b), -b["overdue"], -b["outstanding"], b["name"].lower()))


def _state(b: Dict[str, Any]) -> str:
    if b["opted_out_at"]:
        return f'<span class="badge bad">Withdrawn {e(fmt_date(date.fromisoformat(ist_date(b["opted_out_at"]))))}</span>'
    if b["opt_in_at"]:
        return f'<span class="badge ok">Agreed {e(fmt_date(date.fromisoformat(ist_date(b["opt_in_at"]))))}</span>'
    return '<span class="badge warn">Not asked yet</span>'


def _action(b: Dict[str, Any], csrf: str) -> str:
    start = f'<form method="post" action="/app/buyers/{e(b["id"])}/consent"><input type="hidden" name="csrf" value="{e(csrf)}">'
    if b["opt_in_at"] and not b["opted_out_at"]:
        return start + '<input type="hidden" name="opt" value="no"><button class="alt" type="submit">Withdraw consent</button></form>'
    box = f"c{b['id'][:12]}"
    return (start + f'<input type="hidden" name="opt" value="yes"><label class="muted" for="{box}"><input id="{box}" type="checkbox" name="confirm" value="on" required> They agreed to WhatsApp reminders</label> '
            '<p><button type="submit">Record consent</button></p></form>')


def body(rows: List[Dict[str, Any]], csrf: str) -> str:
    waiting = [b for b in rows if not (b["opt_in_at"] and not b["opted_out_at"])]
    lead = ("No buyer owes you anything right now. Buyers appear here after a Tally sync." if not rows else
            f"{len(rows)} buyer{'s' if len(rows) != 1 else ''} owe{'s' if len(rows) == 1 else ''} you money. " +
            (f"{len(waiting)} of them {'gets' if len(waiting) == 1 else 'get'} no reminders until their agreement is recorded." if waiting else "All of them have agreed to reminders."))
    lines = []
    for b in rows[:SHOWN]:
        phone = f"WhatsApp number ends {e(b['mobile'][-4:])}" if b["mobile"] else '<a href="/app/settings">No mobile number: add contacts</a>'
        overdue = (f'{e(rupees_sign(b["overdue"]))}<br><span class="muted">oldest {b["oldest"]} day{"s" if b["oldest"] != 1 else ""} late</span>' if b["overdue"] > 0
                   else '<span class="muted">nothing overdue</span>')
        lines.append(f'<tr><td><a href="/app/buyers/{e(b["id"])}">{e(b["name"])}</a><br><span class="muted">{phone}</span></td>'
                     f'<td class="n">{e(rupees_sign(b["outstanding"]))}<br><span class="muted">{b["invoices"]} invoice{"s" if b["invoices"] != 1 else ""}</span></td>'
                     f'<td class="n">{overdue}</td><td>{_state(b)}</td><td>{_action(b, csrf)}</td></tr>')
    more = f'<p class="muted">The first {SHOWN} of {len(rows)} are shown: find others from Collections.</p>' if len(rows) > SHOWN else ""
    table = ('<div class="c"><table class="stack"><thead><tr><th>Buyer</th><th class="n">Outstanding</th><th class="n">Overdue</th><th>Reminders consent</th><th>Change</th></tr></thead>'
             f'<tbody>{"".join(lines)}</tbody></table></div>') if rows else ""
    table = label_cells(table)
    return f'<h1>Buyers</h1><p class="muted">{lead}</p>{table}{more}'


def mount_buyers_screen(app: FastAPI, *, auth: Callable, guarded: Callable, html: Callable, layout: Callable, today_fn: Callable, now_fn: Callable, rates: Any, invoice_view: Callable) -> None:
    @app.get("/app/buyers", include_in_schema=False)
    def buyers(request: Request):
        a = auth(request)
        if a is None:
            return RedirectResponse("/app/login", status_code=303)
        store, ctx, csrf = a
        flash, err = request.query_params.get("msg", ""), request.query_params.get("err", "")
        return html(layout("Buyers", body(buyer_rows(store, today_fn(), rates, invoice_view), csrf), active="buyers", csrf=csrf, seller=ctx.name, flash=flash, err=err))

    @app.post("/app/buyers/{buyer_id}/consent", include_in_schema=False)
    async def consent(buyer_id: str, request: Request):
        g = await guarded(request)
        if not isinstance(g, tuple):
            return g
        store, _, _, f = g
        if store.get_buyer(buyer_id) is None:
            return RedirectResponse("/app/buyers", status_code=303)
        now = now_fn().isoformat(timespec="seconds")
        here = f"/app/buyers/{store.get_buyer(buyer_id)['id']}" if f.get("back") == "record" else "/app/buyers"       # back to the page the button was on
        if f.get("opt") == "no":
            opt_out_number(store, normalize_mobile((store.get_buyer(buyer_id) or {}).get("mobile")), now, also=buyer_id, actor="seller")
            return RedirectResponse(here + "?msg=optout", status_code=303)
        if f.get("confirm") != "on":
            return RedirectResponse(here + "?err=consent", status_code=303)
        store.set_opt_in(buyer_id, "owner screen: seller confirms the buyer agreed", now)
        return RedirectResponse(here + "?msg=optin", status_code=303)
