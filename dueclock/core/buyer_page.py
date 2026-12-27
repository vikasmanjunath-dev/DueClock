"""Buyer page: one server-rendered HTML page per invoice. No login, no JavaScript, no images, no external requests.

Budget: under 50 KB (the real page is a few KB). Everything dynamic is HTML-escaped. Legal wording follows
the Claims sheet: computed for CA review, never a threat or a promise of outcome.
"""
from __future__ import annotations

import contextvars

import base64
import hashlib
import re
from dataclasses import dataclass
from datetime import date
from html import escape as e

from .site_info import contact_line
from .money import rupees_sign
from .clock import ist_today
from .i18n import LANGS, LANG_NAMES, norm_lang, reason_label, t
from .store import ist_date
from .theme import BASE_CSS, ROOT_CSS
from .polish import name_tables, readable_dates
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlencode

BIG: "contextvars.ContextVar" = contextvars.ContextVar("buyer_big", default=False)      # per request: the buyer chose larger text
MAX_PAGE_BYTES = 50_000
PROMISE_MAX_DAYS = 60
DISPUTE_REASONS = ("Goods not received", "Quality issue", "Wrong amount", "Already paid", "Other")
_VPA = re.compile(r"^[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9]{1,63}$")

CSS = ROOT_CSS + BASE_CSS + (
    ".qr{display:block;width:200px;height:200px;max-width:100%;margin:var(--s2) auto}.qrbox{background:#fff;color:#111;text-align:center}"
    ".sr{position:absolute;left:-9999px}.blk6{display:block;margin:6px 0}.blk10{display:block;margin:10px 0}.wauto{width:auto}"
    "body{font:100%/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;overflow-wrap:break-word}a,h1,h2,h3,td,code,li{overflow-wrap:anywhere}th{overflow-wrap:normal}"      # long invoice numbers and names must not push the page sideways
    "main{max-width:560px;margin:0 auto;padding:var(--s4)}h1{font-size:var(--t4);margin:var(--s2) 0;letter-spacing:-.01em}h2{font-size:var(--t3);margin:0 0 var(--s2)}"
    ".c{background:var(--surface);border:1px solid var(--line);border-radius:var(--r2);padding:var(--s4);margin:var(--s3) 0}"
    ".amt{font-size:var(--t5);font-weight:700;font-variant-numeric:tabular-nums;overflow-wrap:normal}.st{font-weight:600}.warn{border-color:var(--warn-line);background:var(--warn-bg)}.ok{border-color:var(--ok-line);background:var(--ok-bg)}"
    "table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}td,th{padding:var(--s1) 0;vertical-align:top;text-align:left}td:first-child,th[scope=row]{color:var(--muted);width:42%}th[scope=row]{font-weight:400}"
    "a.b,button{display:block;width:100%;min-height:var(--tap);text-align:center;background:var(--accent);color:var(--on-accent);border:0;border-radius:var(--r1);"
    "padding:var(--s3);font:inherit;font-weight:600;text-decoration:none;margin-top:var(--s2)}"
    "input,select,textarea{width:100%;margin:var(--s1) 0}"
    "label{font-weight:600}small,.s{color:var(--muted);font-size:var(--t2)}footer{color:var(--muted);font-size:var(--t2);margin:var(--s4) 0}"
    "a.b.alt,button.alt{background:var(--surface);color:var(--accent);border:1px solid var(--accent)}"
    ".lg{font-size:var(--t2);color:var(--muted);margin:var(--s1) 0}.lg a{display:inline-block;padding:var(--s1) 0}"
)
CSS_HASH = "sha256-" + base64.b64encode(hashlib.sha256(CSS.encode()).digest()).decode()


def security_headers() -> Dict[str, str]:
    return {
        "Content-Security-Policy": f"default-src 'none'; style-src '{CSS_HASH}'; img-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "X-Robots-Tag": "noindex, nofollow",
        "X-Frame-Options": "DENY",
    }


def inr(x: float) -> str:
    return rupees_sign(x)


def fmt_date(d: date, lang: str = "en") -> str:
    from .i18n import month_abbr
    return f"{d.day} {month_abbr(lang, d.month)} {d.year}"


def valid_vpa(vpa: Optional[str]) -> bool:
    return bool(vpa and _VPA.match(vpa))


def upi_link(vpa: str, payee: str, amount: float, note: str, ref: str = "") -> Optional[str]:
    """UPI deep link to the seller's own account. We never hold or move money. ``ref`` (DCxxxxxx) lets the bank credit be matched to this invoice."""
    if not valid_vpa(vpa) or amount <= 0:
        return None
    q = {"pa": vpa, "pn": payee[:60], "am": f"{amount:.2f}", "cu": "INR"}
    if ref:
        q["tr"] = ref
    q["tn"] = (f"{note} {ref}".strip() if ref else note)[:50]
    return "upi://pay?" + urlencode(q, quote_via=quote)


@dataclass
class PageData:
    token: str
    today: date
    seller_name: str
    invoice_number: str
    invoice_date: date
    amount: float
    outstanding: float
    due_date: date
    days_remaining: int
    overdue_days: int
    status: str                         # OPEN | PAID | DISPUTED
    statutory_ok: bool
    fy_label: str
    fy_end_year: int
    interest: Optional[float] = None
    upi_vpa: Optional[str] = None
    promised_date: Optional[date] = None
    scan_url: str = "/exposure-scan"
    privacy_url: str = "/privacy"
    grievance_email: str = "support@dueclock.example"
    notice: str = ""
    lang: str = "en"
    payref: str = ""
    received_date: Optional[date] = None
    dispute_on: Optional[date] = None          # when the buyer raised the latest dispute, its reason, and when the supplier closed it
    dispute_reason: str = ""
    dispute_closed: Optional[date] = None
    dispute_outcome: str = ""                  # how the supplier closed it, and anything they wrote for the buyer
    dispute_reply: str = ""
    languages: tuple = LANGS          # languages offered in the bar (production: reviewed ones only)
    terms_offer: bool = False         # the seller has proposed credit terms for the buyer to accept


def _describe(title: str, desc: str) -> str:
    """Link-preview text, only for pages with nothing private on them."""
    if not desc:
        return ""
    return (f'<meta name="description" content="{e(desc, quote=True)}"><meta property="og:title" content="{e(title, quote=True)}">'
            f'<meta property="og:description" content="{e(desc, quote=True)}">')


def _shell(title: str, body: str, lang: str = "en", desc: str = "") -> str:
    return readable_dates(f'<!doctype html><html lang="{norm_lang(lang)}"{' class="big"' if BIG.get() else ''}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="robots" content="noindex,nofollow">{_describe(title, desc)}<link rel="icon" href="/app/icon-192.png"><title>{e(title)}</title><style>{CSS}</style></head><body><a class="skip" href="#main">Skip to the content</a><main id="main">{name_tables(body)}</main></body></html>')


def render_notice_page(title: str, message: str, lang: str = "en", back: str = "") -> str:
    link = f'<p><a href="/p/{e(back)}?lang={e(lang)}">{e(t(lang, "back_inv"))}</a></p>' if back else ""          # a refusal is not a dead end
    return _shell(title, f'<h1>{e(title)}</h1><div class="c">{e(message)}</div>{link}', lang)


def lang_bar(token: str, current: str, languages=LANGS) -> str:
    links = []
    for code in languages:
        name = e(LANG_NAMES[code])
        links.append(f"<b>{name}</b>" if code == current else f'<a href="/p/{e(token)}?lang={code}">{name}</a>')
    big = BIG.get()
    links.append(f'<a href="/p/{e(token)}?lang={current}&amp;size={"normal" if big else "large"}">{"A−" if big else "A+"}<span class="sr"> {"normal text" if big else "larger text"}</span></a>')
    return '<nav class="lg" aria-label="Language and text size">' + " · ".join(links) + "</nav>"


def render_invoice_page(d: PageData) -> str:
    L = norm_lang(d.lang)
    q = f"?lang={L}"                                         # forms keep the chosen language through the redirect
    seller, inv = e(d.seller_name), e(d.invoice_number)
    title = t(L, "title", inv=d.invoice_number, seller=d.seller_name)
    out = [lang_bar(d.token, L, d.languages), f"<h1>{e(title)}</h1>"]
    if d.notice in ("promise", "dispute", "received", "recon", "dispute_file"):
        out.append(f'<div class="c ok" role="status">{e(t(L, "n_" + d.notice))}</div>')

    if d.terms_offer and d.status != "PAID":
        out.append(f'<div class="c"><b>{seller}</b> has proposed payment terms for you to accept. <a href="/p/{e(d.token)}/terms{q}">Review and accept</a></div>')    # English only until the wording is reviewed in each language
    if d.status == "PAID":
        out.append(f'<div class="c ok"><h2>{e(t(L, "settled_h"))}</h2>{e(t(L, "settled_b"))}</div>')
        return _shell(title, "".join(out) + _footer(d), L)

    due = fmt_date(d.due_date, L)
    if d.overdue_days > 0:
        timing = e(t(L, "overdue_1" if d.overdue_days == 1 else "overdue_n", due=due, n=d.overdue_days))
    elif d.days_remaining == 0:
        timing = e(t(L, "today", due=due))
    else:
        timing = e(t(L, "future_1" if d.days_remaining == 1 else "future_n", due=due, n=d.days_remaining))
    box = "c warn" if d.overdue_days > 0 else "c"
    out.append(f'<div class="{box}"><div class="amt">{e(inr(d.outstanding))}</div><div class="st">{timing}</div></div>')

    rows = [(t(L, "r_supplier"), seller), (t(L, "r_number"), inv), (t(L, "r_date"), e(fmt_date(d.invoice_date, L))), (t(L, "r_amount"), e(inr(d.amount)))]
    if d.outstanding < d.amount:
        rows.append((t(L, "r_balance"), e(inr(d.outstanding))))
    out.append('<div class="c"><table>' + "".join(f'<tr><th scope="row">{e(a)}</th><td>{b}</td></tr>' for a, b in rows) + "</table></div>")

    if d.statutory_ok:
        if d.overdue_days > 0:
            gone = d.today > date(d.fy_end_year, 3, 31)                      # do not speak of a 31 March that has passed as if it were ahead
            msg = e(t(L, "tax_past" if gone else "tax_over", year=d.fy_end_year, fy=d.fy_label))
        else:
            msg = e(t(L, "tax_future", due=due, fy=d.fy_label))
        extra = ""
        if d.interest is not None and d.interest > 0:
            extra = f"<br>{e(t(L, 'interest', amt=inr(d.interest)))}"
        out.append(f'<div class="c warn"><h2>{e(t(L, "tax_h"))}</h2>{msg}{extra}<br><small>{e(t(L, "tax_note"))}</small></div>')

    out.append(f'<p class="s"><a href="/p/{e(d.token)}/statement{q}">{e(t(L, "stmt_link"))}</a> · <a href="/p/{e(d.token)}/privacy{q}">{e(t(L, "priv_link"))}</a></p>')
    link = upi_link(d.upi_vpa or "", d.seller_name, d.outstanding, f"Inv {d.invoice_number}", d.payref)
    if link:
        from .upi import qr_svg
        out.append(f'<div class="c"><h2>{e(t(L, "pay_h"))}</h2><a class="b" href="{e(link, quote=True)}">{e(t(L, "pay_btn", amt=inr(d.outstanding)))}</a>'
                   f'<p class="s">{e(t(L, "pay_note", seller=d.seller_name, vpa=d.upi_vpa or ""))}</p>'
                   f'<p class="s">{e(t(L, "scan_note"))}</p><div class="qrbox">{qr_svg(link, t(L, "scan_note"))}</div></div>')
    else:
        out.append(f'<div class="c"><h2>{e(t(L, "pay_h"))}</h2>{e(t(L, "pay_ask", seller=d.seller_name))}</div>')

    if d.status == "DISPUTED":
        more = f'<p class="s">{e(t(L, "dispute_status", date=fmt_date(d.dispute_on, L), reason=reason_label(L, d.dispute_reason) if d.dispute_reason in DISPUTE_REASONS else "-"))}</p>' if d.dispute_on else ""
        out.append(f'<div class="c">{e(t(L, "disputed"))}{more}</div>')
        out.append(f'<div class="c"><h2>{e(t(L, "dfile_h"))}</h2><form method="post" action="/p/{e(d.token)}/dispute/file{q}" enctype="multipart/form-data">'
                   f'<label for="df">{e(t(L, "dfile_label"))}</label><input id="df" name="file" type="file" required accept=".pdf,.png,.jpg,.jpeg,.webp,.txt">'
                   f'<label for="dn">{e(t(L, "dispute_notes"))}</label><textarea id="dn" name="note" rows="2" maxlength="300"></textarea>'
                   f'<button class="alt" type="submit">{e(t(L, "dfile_btn"))}</button></form></div>')
    else:
        if d.dispute_on and d.dispute_closed:
            result = f'<p class="s">{e(t(L, "out_" + d.dispute_outcome))}</p>' if d.dispute_outcome in ("paid", "credit_note", "part_settled", "withdrawn", "not_valid") else ""
            said = f'<p class="s">{e(t(L, "supplier_says", text=d.dispute_reply))}</p>' if d.dispute_reply else ""
            out.append(f'<div class="c"><p class="s">{e(t(L, "dispute_closed", date=fmt_date(d.dispute_closed, L)))}</p>{result}{said}</div>')
        pd = f'<p class="s">{e(t(L, "promise_told", date=fmt_date(d.promised_date, L)))}</p>' if d.promised_date else ""
        maxd = date.fromordinal(d.today.toordinal() + PROMISE_MAX_DAYS)
        out.append(f'<div class="c"><h2>{e(t(L, "promise_h"))}</h2>{pd}<form method="post" action="/p/{e(d.token)}/promise{q}">'
                   f'<label for="d">{e(t(L, "promise_label"))}</label><input id="d" name="date" type="date" required '
                   f'min="{(date.fromordinal(d.today.toordinal() + 1)).isoformat()}" max="{maxd.isoformat()}">'
                   f'<button class="alt" type="submit">{e(t(L, "promise_btn"))}</button></form></div>')
        rd = f'<p class="s">{e(t(L, "recv_told", date=fmt_date(d.received_date, L)))}</p>' if d.received_date else ""
        out.append(f'<div class="c"><h2>{e(t(L, "recv_h"))}</h2>{rd}<form method="post" action="/p/{e(d.token)}/received{q}">'
                   f'<label for="rd">{e(t(L, "recv_label"))}</label><input id="rd" name="date" type="date" required min="{d.invoice_date.isoformat()}" max="{d.today.isoformat()}">'
                   f'<button class="alt" type="submit">{e(t(L, "recv_btn"))}</button></form></div>')
        opts = "".join(f'<option value="{e(r, quote=True)}">{e(reason_label(L, r))}</option>' for r in DISPUTE_REASONS)
        out.append(f'<div class="c"><h2>{e(t(L, "dispute_h"))}</h2><form method="post" action="/p/{e(d.token)}/dispute{q}">'
                   f'<label for="r">{e(t(L, "dispute_q"))}</label><select id="r" name="reason" required>{opts}</select>'
                   f'<label for="n">{e(t(L, "dispute_notes"))}</label><textarea id="n" name="note" rows="3" maxlength="500"></textarea>'
                   f'<button class="alt" type="submit">{e(t(L, "dispute_btn"))}</button></form></div>')

    out.append(f'<div class="c"><h2>{e(t(L, "scan_h"))}</h2>{e(t(L, "scan_b"))}'
               f'<a class="b alt" href="{e(d.scan_url, quote=True)}">{e(t(L, "scan_btn"))}</a></div>')
    return _shell(title, "".join(out) + _footer(d), L)


def _footer(d: PageData) -> str:
    L = norm_lang(d.lang)
    privacy = f'<a href="{e(d.privacy_url, quote=True)}">{e(t(L, "privacy"))}</a>'
    text = e(t(L, "footer", seller=d.seller_name, privacy="\x00", email=d.grievance_email)).replace("\x00", privacy)
    who = contact_line()                                     # the operator of this installation, when configured
    return f"<footer>{text}<br>{who}</footer>" if who else f"<footer>{text}</footer>"


@dataclass
class StatementRow:
    invoice_number: str
    invoice_date: date
    due_date: date
    outstanding: float
    status: str          # OPEN | OVERDUE | PAID | DISPUTED
    overdue_days: int = 0


@dataclass
class StatementData:
    token: str
    seller_name: str
    buyer_name: str
    rows: List[StatementRow]
    lang: str = "en"
    languages: tuple = LANGS
    notice: str = ""


def statement_csv(rows: List[StatementRow]) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["invoice", "invoice_date", "due_date", "outstanding_inr", "status", "overdue_days"])
    for r in rows:
        w.writerow([_csv_safe(r.invoice_number), r.invoice_date.isoformat(), r.due_date.isoformat(), f"{r.outstanding:.2f}", r.status, r.overdue_days])
    return buf.getvalue()


def _csv_safe(v: str) -> str:
    return "'" + v if v and v[0] in "=+-@\t\r" else v          # no spreadsheet formula injection from an invoice number


def render_statement_page(d: StatementData) -> str:
    L = norm_lang(d.lang)
    q = f"?lang={L}"
    title = f"{t(L, 'stmt_h')}: {d.seller_name}"
    out = [lang_bar(d.token, L, d.languages).replace(f"/p/{e(d.token)}?lang=", f"/p/{e(d.token)}/statement?lang="), f"<h1>{e(title)}</h1>"]
    if d.notice == "recon":
        out.append(f'<div class="c ok" role="status">{e(t(L, "n_recon"))}</div>')
    label = {"OPEN": t(L, "st_open"), "PAID": t(L, "st_paid"), "DISPUTED": t(L, "st_disp")}
    body = "".join(
        f"<tr><td>{e(r.invoice_number)}</td><td>{e(fmt_date(r.invoice_date, L))}</td><td>{e(fmt_date(r.due_date, L))}</td><td>{e(inr(r.outstanding))}</td>"
        f"<td>{e(t(L, 'st_over', n=r.overdue_days) if r.status == 'OVERDUE' else label.get(r.status, r.status))}</td></tr>" for r in d.rows)
    total = sum(r.outstanding for r in d.rows if r.status != "PAID")
    out.append(f'<div class="c"><table><tr><th>{e(t(L, "stmt_inv"))}</th><th>{e(t(L, "stmt_date"))}</th><th>{e(t(L, "stmt_due"))}</th><th>{e(t(L, "stmt_out"))}</th><th>{e(t(L, "stmt_status"))}</th></tr>{body}</table>'
               f'<p class="amt">{e(t(L, "stmt_total"))}: {e(inr(total))}</p>'
               f'<p class="s"><a href="/p/{e(d.token)}/statement.csv{q}">{e(t(L, "stmt_csv"))}</a> · <a href="/p/{e(d.token)}{q}">{e(t(L, "stmt_back"))}</a></p></div>')
    out.append(f'<div class="c"><h2>{e(t(L, "recon_h"))}</h2><form method="post" action="/p/{e(d.token)}/recon{q}"><label for="rn">{e(t(L, "recon_label"))}</label>'
               f'<input id="rn" name="note" maxlength="300"><button type="submit">{e(t(L, "recon_btn"))}</button></form></div>')
    return _shell(title, "".join(out) + _footer(PageData(token=d.token, today=ist_today(), seller_name=d.seller_name, invoice_number="", invoice_date=ist_today(), amount=0, outstanding=0,
                                                         due_date=ist_today(), days_remaining=0, overdue_days=0, status="OPEN", statutory_ok=False, fy_label="", fy_end_year=0, lang=L)), L)


def render_privacy_page(token: str, seller: str, lang: str = "en", languages: tuple = LANGS, notice: str = "") -> str:
    L = norm_lang(lang)
    q = f"?lang={L}"
    title = t(L, "priv_h")
    out = [lang_bar(token, L, languages).replace(f"/p/{e(token)}?lang=", f"/p/{e(token)}/privacy?lang="), f"<h1>{e(title)}</h1>"]
    if notice in ("priv", "priv_withdraw", "priv_verified"):
        out.append(f'<div class="c ok" role="status">{e(t(L, "n_" + notice))}</div>')
    opts = "".join(f'<label class="blk6"><input type="radio" name="kind" value="{k}" required> {e(t(L, "priv_" + k))}</label>' for k in ("access", "correction", "erasure", "withdraw"))
    out.append(f'<div class="c"><p>{e(t(L, "priv_intro", seller=seller))}</p><form method="post" action="/p/{e(token)}/privacy{q}">{opts}'
               f'<label for="pn">{e(t(L, "priv_note"))}</label><input id="pn" name="note" maxlength="500"><button type="submit">{e(t(L, "priv_btn"))}</button></form>'
               f'<p class="s"><a href="/p/{e(token)}{q}">{e(t(L, "stmt_back"))}</a></p></div>')
    return _shell(title, "".join(out) + _footer(PageData(token=token, today=ist_today(), seller_name=seller, invoice_number="", invoice_date=ist_today(), amount=0, outstanding=0,
                                                         due_date=ist_today(), days_remaining=0, overdue_days=0, status="OPEN", statutory_ok=False, fy_label="", fy_end_year=0, lang=L)), L)


def render_privacy_verify_page(token: str, rid: str, last4: str, seller: str, lang: str = "en", languages: tuple = LANGS, error: bool = False) -> str:
    """Asks the person who made a privacy request for the code sent to the buyer's phone on file (never shows the number, only its last four digits)."""
    L = norm_lang(lang)
    q = f"?lang={L}"
    title = t(L, "priv_verify_h")
    err = f'<div class="c" role="alert">{e(t(L, "priv_code_bad"))}</div>' if error else ""
    out = [lang_bar(token, L, languages).replace(f"/p/{e(token)}?lang=", f"/p/{e(token)}/privacy?lang="), f"<h1>{e(title)}</h1>{err}",
           f'<div class="c"><p>{e(t(L, "priv_verify_b", last4=last4))}</p><form method="post" action="/p/{e(token)}/privacy/verify{q}"><input type="hidden" name="rid" value="{e(rid, quote=True)}">'
           f'<label for="pc">{e(t(L, "priv_code_label"))}</label><input id="pc" name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" required>'
           f'<button type="submit">{e(t(L, "priv_verify_btn"))}</button></form>'
           f'<form method="post" action="/p/{e(token)}/privacy/verify{q}"><input type="hidden" name="rid" value="{e(rid, quote=True)}"><input type="hidden" name="resend" value="1"><button class="alt" type="submit">{e(t(L, "priv_resend_btn"))}</button></form>'
           f'<p class="s"><a href="/p/{e(token)}/privacy{q}&done=priv">{e(t(L, "priv_skip"))}</a></p></div>']
    return _shell(title, "".join(out) + _footer(PageData(token=token, today=ist_today(), seller_name=seller, invoice_number="", invoice_date=ist_today(), amount=0, outstanding=0,
                                                         due_date=ist_today(), days_remaining=0, overdue_days=0, status="OPEN", statutory_ok=False, fy_label="", fy_end_year=0, lang=L)), L)


def render_terms_page(token: str, seller: str, buyer: str, offer: Optional[Dict[str, Any]], accepted: Optional[Dict[str, Any]] = None, error: str = "", lang: str = "en", phone_end: str = "", code_sent: bool = False, name: str = "") -> str:
    """The page where a buyer reads and accepts proposed credit terms. English only: legal wording must be reviewed per language before it is translated."""
    back = f'<p class="s"><a href="/p/{e(token)}?lang={e(lang)}">Back to the invoice</a></p>'
    if accepted:
        body = (f'<h1>Terms accepted</h1><div class="c ok" role="status">Thank you. {e(accepted["accepted_name"])} accepted these terms for {e(buyer)} on {e(ist_date(accepted["accepted_at"]))}. They apply to supplies on or after that date.</div>'
                f'<div class="c"><p translate="no">{e(accepted["text"])}</p></div>{back}')
    elif offer is None:
        body = f'<h1>Payment terms</h1><div class="c">There are no payment terms waiting for your acceptance.</div>{back}'
    else:
        err = f'<div class="c warn" role="alert">{e(error)}</div>' if error else ""
        otp = ""
        if phone_end:
            otp = (f'<div class="c"><p>To confirm it is you, we send a 6-digit code to the phone number ending {e(phone_end)}.</p><form method="post" action="/p/{e(token)}/terms/code?lang={e(lang)}">'
                   f'<button{" class=\"alt\"" if code_sent else ""} type="submit">Send me a code</button></form>' + ('<p role="status">A code was sent. It works for 10 minutes.</p>' if code_sent else "") + '</div>')
        code_field = '<label for="tc">The 6-digit code</label><input id="tc" name="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required>' if phone_end else ""
        body = (f'<h1>Payment terms from {e(seller)}</h1>{err}<div class="c"><p translate="no">{e(offer["text"])}</p></div>{otp}'
                f'<div class="c"><form method="post" action="/p/{e(token)}/terms?lang={e(lang)}"><label for="tn">Your full name</label><input id="tn" name="name" maxlength="120" required autocomplete="name" value="{e(name[:120], quote=True)}">{code_field}'
                f'<label class="blk10"><input type="checkbox" name="agree" value="on" required> I accept these payment terms for the supplies {e(seller)} makes to {e(buyer)} on or after today. '
                f'I am authorised to accept them for {e(buyer)}.</label><p class="s">We record the date and time, your name and a fingerprint of your network address and browser (not the address itself).</p>'
                f'<button type="submit">I accept</button></form></div>{back}')
    return _shell("Payment terms", body, lang)
