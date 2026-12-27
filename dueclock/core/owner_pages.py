"""Owner screen pages: pure rendering (data in, HTML out). Server-rendered, no JavaScript, one inline stylesheet.

Everything dynamic is HTML-escaped. Every state-changing form carries a CSRF token.
"""
from __future__ import annotations
from urllib.parse import urlencode

import re
import base64
import hashlib
from datetime import date, datetime, timezone
from html import escape as e
from typing import Any, Dict, Sequence, Tuple

from .buyer_page import fmt_date, inr
from .money import counted, rupees_sign
from .passwords import MIN_LENGTH as PASSWORD_MIN
from .worklist import per_buyer
from .packs import GENERAL_NOTES
from .store import ist_date, ist_stamp
from .theme import BASE_CSS, ROOT_CSS
from .envcfg import number
from .site_info import operator_footer
from .polish import KEPT, refill, confirm_destructive, label_cells, name_tables, only_allowed, readable_dates, section_links, stack_tables

CSS = ROOT_CSS + BASE_CSS + (
    "@media print{header,form,.noprint,button{display:none!important}body{background:#fff;color:#000}.c{border:0;border-bottom:1px solid var(--line)}a{color:#000;text-decoration:none}}"
    ".w100{width:100%}.inl{display:inline}.mt6{margin-top:6px}.nowrap{white-space:nowrap}"
    "body{font:94%/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;overflow-wrap:break-word}a,h1,h2,h3,dd,code,li{overflow-wrap:anywhere}th,td.n{overflow-wrap:normal}td a{overflow-wrap:break-word}td ul{text-align:left;margin:0;padding-left:1.2em}"      # long numbers and names wrap; headings and figures do not break
    "header{background:var(--brand);color:var(--on-brand);padding:var(--s2) var(--s4);display:flex;gap:var(--s1) var(--s4);align-items:center;flex-wrap:wrap}"
    "header b{font-size:var(--t3);margin-right:var(--s2)}header a{color:var(--brand-link);text-decoration:none;display:inline-flex;align-items:center;min-height:var(--tap);white-space:nowrap;border-bottom:2px solid transparent}"
    "@media (hover:hover){header a:hover{color:var(--on-brand)}}header a[aria-current]{color:var(--on-brand);border-bottom-color:var(--on-brand)}header :focus-visible{outline-color:var(--on-brand)}"
    "header form{margin-left:auto}header button.alt{background:transparent;color:var(--on-brand);border-color:var(--brand-link);font-size:var(--t2);font-weight:400}header nav{display:flex;flex-wrap:wrap;align-items:center;flex-basis:100%;gap:var(--s4)}"
    "main a{padding-block:4px}summary{cursor:pointer;padding:var(--s2) 0}.lead{margin:0 0 var(--s3)}.lead b{font-size:var(--t5);font-variant-numeric:tabular-nums;margin-right:var(--s2)}.lead span{color:var(--muted)}.lead.late span{color:var(--danger-text);font-weight:600}"
    "@media (max-width:640px){header nav{font-size:var(--t2);gap:var(--s3)}.who{display:none}}@media (max-width:420px){header nav{gap:var(--s2);justify-content:space-between}}"
    "main{max-width:1000px;margin:0 auto;padding:var(--s4) var(--s3)}h1{font-size:var(--t4);margin:var(--s2) 0 var(--s3);letter-spacing:-.01em}h2{font-size:var(--t3);margin:0 0 var(--s2)}"
    ".c{background:var(--surface);border:1px solid var(--line);border-radius:var(--r2);padding:var(--s3);margin:var(--s3) 0;overflow-x:auto}"
    ".tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:var(--s2)}.t{background:var(--surface);border:1px solid var(--line);border-radius:var(--r2);padding:var(--s3)}"
    ".t b{display:block;font-size:min(var(--t4),4.6vw);font-variant-numeric:tabular-nums;overflow-wrap:normal;white-space:nowrap}.t span{color:var(--muted);font-size:var(--t2)}.t.bad{border-color:var(--danger-line);background:var(--danger-bg)}.t.warn{border-color:var(--warn-line);background:var(--warn-bg)}"
    "table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:var(--s2);border-bottom:1px solid var(--soft);vertical-align:top}th{font-size:var(--t2);color:var(--muted)}@media (hover:hover){tbody tr:hover{background:var(--soft)}}"
    "td.n,th.n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}.badge{display:inline-block;font-size:var(--t1);padding:1px var(--s2);border-radius:var(--r1);background:var(--soft);margin:1px 2px 1px 0}"
    ".badge.bad{background:var(--danger-badge)}.badge.warn{background:var(--warn-badge)}.badge.ok{background:var(--ok-badge)}"
    ".btn,button{display:inline-flex;align-items:center;justify-content:center;min-height:var(--tap);background:var(--accent);color:var(--on-accent);border:0;border-radius:var(--r1);padding:var(--s2) var(--s4);font:inherit;font-weight:600;text-decoration:none}"
    "button.alt,.btn.alt{background:var(--surface);color:var(--accent);border:1px solid var(--accent)}button.red{background:var(--danger)}"
    "input+button,select+button{margin-top:var(--s2)}.row>button{margin-top:0}"
    "textarea{width:100%}label{font-weight:600;display:block;margin:var(--s2) 0 2px}td label,fieldset label:not([for]){font-weight:400}fieldset{border:1px solid var(--line);border-radius:var(--r2);padding:var(--s3);margin:var(--s3) 0}legend{font-weight:600;padding:0 var(--s1)}select,input,textarea{max-width:100%}.row>div{min-width:0}"
    ".flash{background:var(--ok-bg);border:1px solid var(--ok-line);border-radius:var(--r2);padding:var(--s2) var(--s3);margin:var(--s3) 0}.err{background:var(--danger-bg);border-color:var(--danger-line)}"
    ".fe{color:var(--danger-text);font-size:var(--t2);font-weight:600}.pv{margin:var(--s1) 0}.pv.warn{color:var(--warn-text)}.pv.bad{color:var(--danger-text)}.pv.ok{color:var(--ok-text)}.banner{background:var(--warn-bg);border:1px solid var(--warn-line);border-radius:var(--r2);padding:var(--s3);margin:var(--s3) 0}"
    ".muted{color:var(--muted);font-size:var(--t2)}.row{display:flex;flex-wrap:wrap;gap:var(--s2);align-items:end}.filters a{display:inline-block;padding:var(--s2) 0;margin-right:var(--s3)}.filters a.on{font-weight:700;text-decoration:none;color:var(--text)}"
    "code{background:var(--soft);padding:1px var(--s1);border-radius:var(--r1);word-break:break-all}dl{display:grid;grid-template-columns:minmax(0,150px) 1fr;gap:var(--s1) var(--s3);margin:0}dt{color:var(--muted)}dd{margin:0;min-width:0;overflow-wrap:anywhere}"
    "details.confirm summary{color:var(--danger-text);font-weight:600}form[aria-busy] button{opacity:.6;cursor:progress}"
    "@media (max-width:480px){.stack thead{position:absolute;left:-9999px}.stack tr{display:block;padding:var(--s2) 0;border-bottom:1px solid var(--line)}.stack td{display:flow-root;border:0;padding:2px 0;text-align:right}.stack td::before{content:attr(data-label);color:var(--muted);float:left;margin-right:var(--s3)}}"
    "header details.more{position:relative}header details.more summary{color:var(--brand-link);min-height:var(--tap);display:inline-flex;align-items:center;gap:var(--s1);white-space:nowrap;padding:0}header details.more summary.on{color:var(--on-brand);font-weight:700}"
    "header details.more>div{position:absolute;right:0;z-index:5;background:var(--brand);color:var(--brand-link);border:1px solid var(--brand-link);border-radius:var(--r2);padding:var(--s1) var(--s4);display:grid;min-width:11rem}"
    "@media (max-width:640px){header nav{flex-wrap:wrap;overflow:visible}header details.more>div{left:auto}}"
    "@media (min-width:900px){.c:has(>table.stack){overflow:visible}.stack th{position:sticky;top:0;background:var(--surface)}}"
    ".plot{fill:var(--surface)}.axis-line{stroke:var(--field)}.grid-line{stroke:var(--line)}.axis{fill:var(--muted)}.curve{stroke:var(--accent)}.curve2{stroke:var(--danger-text)}svg.chart{display:block;max-width:32rem;height:auto}.today{fill:var(--danger-text)}"
)
CSS_HASH = "sha256-" + base64.b64encode(hashlib.sha256(CSS.encode()).digest()).decode()


def owner_headers() -> Dict[str, str]:
    return {
        "Content-Security-Policy": f"default-src 'none'; style-src '{CSS_HASH}'; script-src 'self'; manifest-src 'self'; img-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "X-Robots-Tag": "noindex",
    }


FLASH = {
    "confirmed": "Match confirmed. Reminders for that invoice have stopped.", "rejected": "Suggestion rejected.", "undone": "Match undone.",
    "manual": "Payment assigned.", "ignored": "Credit ignored.", "imported": "Statement imported.", "imported_part": "Statement imported, but some rows could not be read. Compare the list below with your statement.", "imported_before": "Nothing new: every payment in that statement was imported already.", "saved": "Saved.", "paused": "Reminders paused.",
    "resumed": "Reminders resumed.", "link": "Buyer link created.", "revoked": "Buyer links revoked.", "resolved": "Dispute marked resolved.",
    "adjustment": "Recorded. Interest now follows it.", "adjustment_removed": "Removed.", "evidence": "File added.", "doc_applied": "Credit days recorded as a written agreement.", "doc_dismissed": "Dismissed. Nothing was changed.", "evidence_removed": "File removed.", "adviser_granted": "Adviser can now act for your business.", "adviser_revoked": "Adviser access removed.", "privacy_done": "Request closed.", "user_created": "User added.", "user_updated": "User updated.", "approval_done": "Decision recorded.", "dismissed": "Finding dismissed.", "optin": "Consent recorded.", "optout": "Consent withdrawn. No more reminders to this buyer.", "agreement": "Payment terms updated.", "terms_offered": "Terms proposed. The buyer sees them on their invoice link.", "terms_withdrawn": "Offer withdrawn.", "bot_code": "Pairing code made. It is shown below once.", "bot_unpaired": "Phone removed.", "pack_saved": "Preset chosen. Check the business profile below.",
}
FLASH_ERR = {"nothing_imported": "Nothing was imported. The file needs a header row with date, narration and credit columns, and at least one money-in row.", "over_assigned": "Not assigned: that is more than the payment has left, or more than the invoice still owes.", "already_recorded": "That entry is already recorded. To record a second one for the same amount, add a different note.", "invalid_mobile": "Enter a 10-digit mobile number, with +91 if you like.", "grievance_bad": "Enter a valid email address (and an email if you give a name).", "doc_gone": "That reading was already decided, or has nothing to apply.", "bot_invalid": "Enter the WhatsApp number with country code, for example +91 98450 12345.", "pack_unknown": "Choose one of the listed presets.", "digest_no_email": "Add your business email under Business profile first: the digest goes there.", "adviser_unknown": "No adviser with that email. They need an adviser account from the DueClock operator first, and the role must be manager, accountant or viewer.", "privacy_reason": "Say why when you decline a request (for example, a record the law requires you to keep).", "user_password": "That password is too weak or too short (10+ characters, letters and a digit or symbol).", "user_invalid": "Check the email, name and role.", "user_last_owner": "There must always be one active owner.", "self_approval": "You cannot approve a request you made yourself: ask someone else.", "nopack": "No overdue invoices for this buyer, so there is nothing to put in a filing pack yet.", "badfile": "That file was not accepted: use a pdf, image, txt, csv, json, eml, xlsx or docx up to 5 MB, and pick a kind.", "toomany": "This invoice already has the maximum number of files.", "conflict": "That action could not be done: it conflicts with the current state.", "invalid": "Not saved: a value is not valid. Check that amounts are numbers, dates are filled in and day counts are in range, then submit again.", "consent": "Please tick the consent confirmation.", "invalid_days": "Not saved: the number of days must be from 1 to 45.", "invalid_date": "Not saved: enter a date that is not in the future.", "invalid_amount": "Not saved: enter an amount above zero, for example 25000 or 25000.50.", "invalid_email": "Not saved: enter a valid email address (needed if you choose Email).", "fields": "Please fix the highlighted fields."}
STEP_NAMES = {"S1": "Heads-up", "S2": "Due-day reminder", "S3": "3 days late", "S4": "10 days late", "S5": "30 days late", "P1": "Promise-date follow-up", "S6": "Promise thanks", "S7": "Payment received"}

NAV = (("/app", "Collections", "dash"), ("/app/buyers", "Buyers", "buyers"), ("/app/worklist", "Today", "wl"), ("/app/insights", "Insights", "ins"), ("/app/ask", "Ask", "ask"), ("/app/treds", "TReDS", "treds"), ("/app/report", "Report", "rep"), ("/app/approvals", "Approvals", "apr"), ("/app/privacy", "Privacy", "prv"), ("/app/users", "Team", "usr"), ("/app/payments", "Payments", "pay"), ("/app/settings", "Settings", "set"))
PRIMARY_NAV = ("dash", "buyers", "wl", "pay", "ins")


import contextvars
TEXT_LARGE: "contextvars.ContextVar" = contextvars.ContextVar("text_large", default=False)          # per request: the signed-in person chose larger text
ROLE: "contextvars.ContextVar" = contextvars.ContextVar("role", default=None)                   # set per request from the session
ROLE_NOTE = {"viewer": "Your role is viewer: you can read these pages but not change anything.",
             "accountant": "Your role is accountant: you can record payments, bank matches, adjustments and evidence."}
ADVISER_ACTING: "contextvars.ContextVar" = contextvars.ContextVar("adviser_acting", default=None)     # set per request when an adviser is inside a client


def _day(x: Any) -> str:
    """An ISO date (or date) as the same "1 Jan 2027" form every page uses."""
    return e(fmt_date(x if isinstance(x, date) else date.fromisoformat(str(x)[:10])))


_NUMERIC = re.compile(r"\s*(₹[\d,.]+|\d[\d,.]*%?)\s*")


def _align_numbers(table: str) -> str:
    """Right-aligns a column, heading included, when every body cell in it is an amount or a number."""
    rows = [re.findall(r"<(t[dh])([^>]*)>(.*?)</t[dh]>", r, re.S) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S)]
    body = [r for r in rows if r and all(t == "td" for t, _, _ in r)]
    if not body or not rows[0] or rows[0][0][0] != "th" or any(len(r) != len(rows[0]) for r in body):
        return table
    numeric = {i for i in range(len(rows[0])) if all(_NUMERIC.fullmatch(r[i][2]) for r in body)}

    def row(m: "re.Match[str]") -> str:
        col = iter(range(10 ** 6))
        return re.sub(r"<(t[dh])(?![^>]*class=)([^>]*)>", lambda c: f'<{c.group(1)} class="n"{c.group(2)}>' if next(col) in numeric else c.group(0), m.group(0))

    return re.sub(r"<tr[^>]*>.*?</tr>", row, table, flags=re.S)


def _plain_tables(html: str) -> str:
    """Tables that are lists of rows without header cells are marked presentational, so a screen reader reads them as text instead of announcing a broken data table."""
    return re.sub(r"<table(\s[^>]*)?>(.*?)</table>", lambda m: _align_numbers(m.group(0)) if "<th" in m.group(2) else f'<table role="presentation"{m.group(1) or ""}>{m.group(2)}</table>', html, flags=re.S)


# error code -> id of the one field it is about; the business form marks its own fields
ERR_FIELD = {"consent": "cf", "invalid_days": "td", "invalid_date": "ad", "invalid_amount": "aa", "invalid_email": "em", "grievance_bad": "ge", "bot_invalid": "bm", "pack_unknown": "pk", "adviser_unknown": "ge"}


def _mark_field(body: str, field: str, why: str) -> str:
    """Marks the field, gives it focus, and repeats the reason beside it, where the person now is."""
    tag = re.compile(r'<input\b[^>]*\bid="%s"[^>]*>|<select\b[^>]*\bid="%s"[^>]*>.*?</select>' % (field, field), re.S)
    mark = f'id="{field}" aria-invalid="true" aria-describedby="err_field" autofocus'
    found = tag.search(body)
    if found:                                            # a marked field must not stay folded away
        start = body.rfind("<details", 0, found.start())
        if start > body.rfind("</details>", 0, found.start()):
            body = body[:start] + "<details open" + body[start + len("<details"):]
    return tag.sub(lambda m: m.group(0).replace(f'id="{field}"', mark, 1) + f'<div class="fe" id="err_field">{e(why)}</div>', body, count=1)


def layout(title: str, body: str, *, active: str = "", csrf: str = "", seller: str = "", flash: str = "", err: str = "") -> str:
    nav = ""
    if csrf:
        link = lambda h, t, k: f'<a href="{h}"{" class=on aria-current=page" if k == active else ""}>{t}</a>'
        items = {k: (h, t, k) for h, t, k in NAV}
        links = "".join(link(*items[k]) for k in PRIMARY_NAV)
        more = [x for x in NAV if x[2] not in PRIMARY_NAV]
        links += (f'<details class="more"><summary{" class=on" if any(x[2] == active for x in more) else ""}>More</summary><div>' + "".join(link(*x) for x in more) + "</div></details>")
        nav = (f'<header><b>DueClock</b><a href="/app/prefs?size={'normal' if TEXT_LARGE.get() else 'large'}">{'Normal text' if TEXT_LARGE.get() else 'Larger text'}</a><form method="post" action="/app/logout"><input type="hidden" name="csrf" value="{e(csrf)}">'
               f'<button class="alt" type="submit">Sign out{('<span class="who">&nbsp;(' + e(seller) + ")</span>") if seller else ""}</button></form><nav aria-label="Main">{links}</nav></header>')
    msgs = ""
    acting = ADVISER_ACTING.get()
    if acting and csrf:
        msgs += (f'<div class="flash">You are acting as the adviser {e(acting[0])} for this business. <form method="post" action="/app/clients/leave" class="inl">'
                 f'<input type="hidden" name="csrf" value="{e(csrf)}"><button class="alt" type="submit">Back to all clients</button></form></div>')
    if csrf and ROLE.get() in ROLE_NOTE:
        msgs += f'<p class="muted">{ROLE_NOTE[ROLE.get()]}</p>'
    if flash in FLASH:
        msgs += f'<div class="flash" role="status">{e(FLASH[flash])}</div>'
    kept, filled = KEPT.get(), False
    why = (kept and kept.get("why")) or FLASH_ERR.get(err, "")
    if err in FLASH_ERR:
        msgs += f'<div class="flash err" role="alert" id="err">{e(why)}</div>'
    if kept:                                             # a refused form: what was typed goes back in, with the reason beside it
        body, filled = refill(body, kept, why, err)
    if not filled and err in ERR_FIELD:                  # land on the field, and have it read out with the reason
        body = _mark_field(body, ERR_FIELD[err], why)
    idle = f'<meta name="dc-idle" content="{number("DUECLOCK_SESSION_IDLE_MINUTES")}">' if csrf else ""
    page = (f'<!doctype html><html lang="en"{' class="big"' if TEXT_LARGE.get() else ''}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#0b3a6f" media="(prefers-color-scheme: light)"><meta name="theme-color" content="#0b2647" media="(prefers-color-scheme: dark)"><link rel="manifest" href="/app/manifest.webmanifest"><link rel="icon" href="/app/icon-192.png"><script src="/app/pwa.js" defer></script>'
            f'<meta name="robots" content="noindex">{idle}<title>{e(title)} · DueClock</title><style>{CSS}</style></head><body><a class="skip" href="#main">Skip to the content</a>{nav}<main id="main">{name_tables(stack_tables(_plain_tables(msgs + body)))}</main></body></html>')
    return confirm_destructive(readable_dates(only_allowed(page, ROLE.get() if csrf else None)))


def login_page(error: bool = False, limited: bool = False, sso: str = "", sso_error: str = "") -> str:
    msg = ""
    if limited:
        msg = '<div class="flash err" role="alert">Too many attempts. Please wait a few minutes and try again.</div>'
    elif error:
        msg = '<div class="flash err" role="alert">That access key was not recognised.</div>'
    if sso_error:
        msg = f'<div class="flash err" role="alert">{e(sso_error)}</div>'
    body = (f'<h1>Sign in</h1>{msg}' + (f'<div class="c"><a class="btn" href="/app/oidc/start">Sign in with {e(sso)}</a></div>' if sso else '') + '<div class="c"><form method="post" action="/app/login"><label for="k">Access key</label>'
            '<input id="k" name="key" type="password" autocomplete="current-password" required class="w100"><p class="muted">'
            'The key we gave you for your company. It is never shown again after setup.</p><button type="submit">Sign in</button></form></div>'
            '<div class="c"><form method="post" action="/app/login"><h2>Or sign in with your email</h2><label for="em">Email</label><input id="em" name="email" type="email" autocomplete="username" required class="w100">'
            '<label for="pw">Password</label><input id="pw" name="password" type="password" autocomplete="current-password" required class="w100"><button type="submit">Sign in</button></form></div>'
            '<p class="muted">Lost your password? Ask the owner of your business account to set a new one. Lost the access key? Ask whoever set up your DueClock account for a new one.</p>')
    return layout("Sign in", body + operator_footer())


def _badge(text: str, kind: str = "") -> str:
    return f'<span class="badge {kind}">{e(text)}</span>'


def badges(items: Sequence[Tuple[str, str]]) -> str:
    return "".join(_badge(t, k) for t, k in items)


def _csrf(csrf: str) -> str:
    return f'<input type="hidden" name="csrf" value="{e(csrf)}">'


def dashboard_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    d = dict(d)
    banner = ('<div class="banner" role="status"><b>Finish your business details.</b> Until your category and activity are set, DueClock cannot tell whether the '
              'statutory payment clock applies, so invoices show no interest or 43B(h) warning. <a href="/app/settings#business">Open Settings</a></div>') if d.get("profile_incomplete") else ""
    t = d["tiles"]
    tile = lambda label, value, kind="": f'<div class="t {kind}"><b>{e(value)}</b><span>{e(label)}</span></div>'
    tiles = "".join([
        tile("Outstanding", inr(t["outstanding"])), tile(f"Overdue ({t['overdue_count']})", inr(t["overdue_amount"]), "bad" if t["overdue_count"] else ""),
        tile("Due in 7 days", inr(t["due7_amount"]), "warn" if t["due7_amount"] else ""), tile("Interest accruing", inr(t["interest"])),
        tile("43B(h) exposure (bills)", str(t["exposure_count"]), "warn" if t["exposure_count"] else ""),
    ])
    notes = ""
    if d["paused"]:
        notes += '<div class="flash err">Reminders are paused for your whole company. <a href="/app/settings">Resume in Settings</a>.</div>'
    ls = d["last_sync"]
    if ls is None:
        notes += '<div class="flash err">No Tally sync has arrived yet. Check that the connector is installed and running.</div>'
    elif d["stale"]:
        notes += f'<div class="flash err">The last Tally sync was {e(ist_stamp(ls["finished_at"]))}. The figures below may be out of date.</div>'
    if d["credits_waiting"]:
        notes += f'<div class="flash">{counted(d["credits_waiting"], "bank credit is", "bank credits are")} waiting to be matched. <a href="/app/payments">Review payments</a>.</div>'
    if d.get("anomaly_count"):
        notes += f'<div class="flash">{counted(d["anomaly_count"], "data check from Tally needs", "data checks from Tally need")} a look. <a href="/app/insights">Review in Insights</a>.</div>'
    ob = d.get("onboarding")
    if ob and not ob["complete"]:
        notes += f'<div class="flash">Getting started: {ob["required_done"]} of {ob["required_total"]} essential steps done. <a href="/app/start">Continue setup</a>.</div>'
    wl = d.get("worklist") or {"items": [], "count": 0}
    if wl["items"]:
        notes += ('<div class="c"><h2>Today</h2><ol>' + "".join(f'<li>{_task_link(x)}: {e(x["action"])}</li>' for x in per_buyer(wl["items"])[:3])
                  + f'</ol><p class="muted"><a href="/app/worklist">All {counted(wl["count"], "invoice")} needing attention</a></p></div>')
    f = d["filter"]
    cnt = d["counts"]
    filters = " ".join(f'<a href="/app?filter={k}"{" class=on" if k == f else ""}>{label} ({cnt[k]})</a>' for k, label in
                       (("all", "All open"), ("overdue", "Overdue"), ("due7", "Due in 7 days"), ("disputed", "Disputed"), ("attention", "Needs attention")))
    q, order = d.get("q", ""), d.get("sort", "due")
    search = (f'<form method="get" action="/app" class="row" role="search"><input type="hidden" name="filter" value="{e(f)}"><div><label for="q">Find a buyer, invoice or amount</label>'
              f'<input id="q" name="q" type="search" maxlength="80" value="{e(q)}"></div><div><label for="so">Sort by</label><select id="so" name="sort">'
              + "".join(f'<option value="{k}"{" selected" if k == order else ""}>{t}</option>' for k, t in (("due", "Most overdue"), ("amount", "Largest amount"), ("buyer", "Buyer name")))
              + '</select></div><button class="alt" type="submit">Search invoices</button></form>')
    empty = (f'No invoice matches "{e(q)}". <a href="/app">Clear the search</a>.' if q else
             ('No invoice matches this view. <a href="/app">Show all open invoices</a>.' if cnt["all"] else "No open invoices. They appear after the next Tally sync."))
    rows = []
    for r in d["rows"]:
        status = (f"{r['overdue_days']} day{'s' if r['overdue_days'] != 1 else ''} overdue" if r["overdue_days"] > 0 else
                  ("due today" if r["days_remaining"] == 0 else f"due in {r['days_remaining']} day{'s' if r['days_remaining'] != 1 else ''}"))
        rows.append(f'<tr><td><a href="/app/invoices/{e(r["id"])}">{e(r["number"])}</a><br><span class="muted">{e(fmt_date(r["invoice_date"]))}</span></td>'
                    f'<td>{e(r["buyer"])}</td><td class="n">{e(inr(r["outstanding"]))}</td><td>{e(fmt_date(r["due_date"]))}<br><span class="muted">{e(status)}</span></td>'
                    f'<td>{badges(r["badges"])}</td><td class="muted">{e(r["next_step"])}</td></tr>')
    table = ('<div class="c"><table class="stack"><thead><tr><th>Invoice</th><th>Buyer</th><th class="n">Outstanding</th><th>Due</th><th>Flags</th><th>Next reminder</th></tr></thead><tbody>'
             + ("".join(rows) or '<tr><td colspan="6" class="muted">' + empty + "</td></tr>") + "</tbody></table>"
              + "</div>")
    rem = d["reminders"]
    foot = (f'<p class="muted">Reminders sent: {rem["accepted"]}'
            + (f', opened: {round(rem["open_rate"] * 100)}%' if rem["open_rate"] is not None else "") + '. Computed for your CA to review; not legal advice.</p>')
    table = label_cells(table)
    qs = urlencode({"filter": f, "q": q, "sort": order})
    pages = max(1, -(-d["shown_of"] // d.get("cap", 1)))
    n = d.get("page", 1)
    pager = ("" if pages == 1 else '<nav class="filters" aria-label="Pages">' + (f'<a href="/app?{e(qs)}&amp;page={n - 1}">Previous page</a>' if n > 1 else "")
             + f"<span>Page {n} of {pages}</span>" + (f'<a href="/app?{e(qs)}&amp;page={n + 1}">Next page</a>' if n < pages else "") + "</nav>")
    export = f'<p><a href="/app/collections.csv?{e(qs)}">Download this list as CSV</a></p>' if d["rows"] else ""
    table += pager + export
    meaning = ('<details><summary>What these numbers mean</summary><dl><dt>Outstanding</dt><dd>Unpaid balance of every open invoice.</dd>'
               '<dt>Overdue</dt><dd>The part past its due date, and how many invoices that is.</dd><dt>Due in 7 days</dt><dd>Falls due within a week.</dd>'
               '<dt>Interest accruing</dt><dd>Interest worked out under the MSMED Act up to today, for your CA to review.</dd>'
               '<dt>43B(h) exposure</dt><dd>Bills where the buyer risks losing the tax deduction because of late payment.</dd></dl></details>')
    lead = f'<p class="muted">What buyers owe you and what to do next. As of {e(fmt_date(d["as_of"]))}.</p>'
    body = f'<h1>Collections</h1>{lead}{banner}{notes}<div class="tiles">{tiles}</div>{meaning}<p class="filters">{filters}</p>{search}{table}{foot}'
    return layout("Collections", body, active="dash", csrf=csrf, seller=seller, flash=flash, err=err)


def _yn_form(action: str, csrf: str, name: str, yes: str, no: str, current: bool, label: str) -> str:
    return (f'<form method="post" action="{e(action)}" class="row">{_csrf(csrf)}<span>{e(label)}: <b>{"Yes" if current else "No"}</b></span>'
            f'<button class="alt" name="{name}" value="{"no" if current else "yes"}" type="submit">{e(no if current else yes)}</button></form>')


def _terms_block(d: Dict[str, Any], iid: str, csrf: str) -> str:
    """Propose payment terms for the buyer to accept on their link; shows the state and the evidence of past acceptances (F-027)."""
    rows = ""
    for t in d.get("terms", []):
        ev = f' · <a href="/app/invoices/{iid}/terms/{e(t["id"])}/evidence">evidence (JSON)</a>' if t["status"] == "accepted" else ""
        who = f' by {e(t["accepted_name"])} on {e(ist_date(t["accepted_at"]))}' if t["status"] == "accepted" else ""
        rows += f'<li>{e(str(t["days"]))} days: <b>{e(t["status"])}</b>{who}{ev}</li>'
    open_offer = any(t["status"] == "offered" for t in d.get("terms", []))
    since = f'<p class="muted">An accepted agreement counts for invoices dated {e(d["agreement_from"])} or later; earlier ones stay on the 15-day rule.</p>' if d.get("agreement_from") else ""
    form = (f'<form method="post" action="/app/invoices/{iid}/terms" class="row">{_csrf(csrf)}<div><label for="td">Propose payment terms (days, 1 to 45)</label><input id="td" name="days" type="number" min="1" max="45" value="{min((d.get("pack") or {}).get("terms_days", 30), 45)}" size="4"></div>'
            f'<div><label for="tnote">Note to the buyer (optional)</label><input id="tnote" name="note" maxlength="300"></div><button class="alt" type="submit">Send for acceptance</button></form>')
    wd = f'<form method="post" action="/app/invoices/{iid}/terms/withdraw" class="row">{_csrf(csrf)}<button class="alt red" type="submit">Withdraw the open offer</button></form>' if open_offer else ""
    return f'<h2>Buyer accepts terms online</h2><p class="muted">The buyer reads fixed wording, types their name and ticks to accept. It is recorded with time and fingerprints, and becomes the written agreement from that day.</p>{since}<ul>{rows}</ul>{form}{wd}'


ENOUGH_HISTORY = 5          # paid invoices below which a date and a percentage would only look precise


def _expected(pr: Dict[str, Any]) -> str:
    on = lambda iso: e(fmt_date(date.fromisoformat(iso)))
    lo, hi = pr["range"]
    spread = f" (between {on(lo)} and {on(hi)})" if lo != hi else ""
    return (f'<p><b>Expected payment:</b> around {on(pr["expected_pay_date"])}{spread}; chance of payment within 14 days {round(pr["p_pay_within_14_days"] * 100)}%. '
            f'<span class="muted">{e(_basis(pr))} This is an estimate for planning, not a promise.</span></p>')


def _basis(pr: Dict[str, Any]) -> str:
    """What an expected payment date rests on, in a sentence that reads well when there is little history."""
    mine, total = pr["based_on_buyer_invoices"], pr["based_on_all_invoices"]
    of = lambda n: f"{n} paid invoice{'s' if n != 1 else ''}"
    if not mine:
        return f"This buyer has no payment history yet; the estimate rests on {of(total)} from all buyers."
    return f"Based on {of(mine)} of this buyer and {of(total)} from all buyers."


RULING_LABELS = {"acceptance_date": "when the period starts", "registered_after_supply": "registration after the supply", "registration_missing": "registration date not recorded",
                 "year_end_exposure": "bills across 31 March", "rate_policy": "which bank rate applies", "interest_method": "how interest compounds", "written_agreement": "proof of a written agreement",
                 "dispute_interest": "interest during a dispute", "payment_allocation": "order in which part payments apply", "credit_note_timing": "date a credit note counts from"}


def _ruling(k: str) -> str:
    return RULING_LABELS.get(k, k.replace("_", " "))


def _kind(k: str) -> str:
    return {"PO": "Purchase order", "POD": "Proof of delivery", "EWAY_BILL": "E-way bill"}.get(k, k.replace("_", " ").title())


def _flag(f: str) -> str:
    from .explain import FLAG_TEXT
    return FLAG_TEXT.get(f, f.replace("_", " ").capitalize() + ".")


def invoice_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    v, c = d["view"], d["view"]["clock"]
    iid = e(v["id"])
    status = ("nothing left to collect" if v["outstanding"] <= 0 else
              f'{c["overdue_days"]} day{"s" if c["overdue_days"] != 1 else ""} overdue' if c["overdue_days"] > 0 else
              ("due today" if c["days_remaining"] == 0 else f'due in {c["days_remaining"]} day{"s" if c["days_remaining"] != 1 else ""}'))
    rate_note = f", bank rate table checked to {e(fmt_date(d['rates_checked']))}" if d.get("rates_checked") else ""
    facts = [("Buyer", e(v["buyer_name"])), ("Invoice date", e(fmt_date(date.fromisoformat(v["invoice_date"])))), ("Invoice amount", e(inr(v["amount"]))),
             ("Outstanding", e(inr(v["outstanding"])) + (f' <span class="muted">(Tally shows {e(inr(v["tally_outstanding"]))}; {e(inr(v["unposted_payments"]))} matched to a bank credit, not yet in Tally)</span>' if v["unposted_payments"] else "") + (f' <span class="muted">({e(inr(v["recorded_not_in_tally"]))} recorded by hand, not yet in Tally)</span>' if v.get("recorded_not_in_tally") else "")),
             ("Due date", f'{e(fmt_date(date.fromisoformat(c["due_date"])))} <span class="muted">({e(status)})</span>'),
             ("Statutory rule", e(f'{c["coverage"].replace("_", " ").title()}; {c["effective_days"]} days' + (f' (cap {c["statutory_cap_days"]})' if c["statutory_cap_days"] else ""))),
             ("Interest accrued", e(inr(c["interest"] + (c.get("settled_interest") or 0))) + f' <span class="muted">at {c["annual_interest_rate_pct"]:.2f}% a year{rate_note}</span>' if c["covered"] else "Not applicable"),
             ("Status", badges(d["badges"]) or "Open")]
    dl = "<dl>" + "".join(f"<dt>{k}</dt><dd>{val}</dd>" for k, val in facts) + "</dl>"
    trace = "<ul>" + "".join(f"<li>{e(t)}</li>" for t in c["trace"]) + "</ul>"
    from .explain import explain as _explain
    ex = _explain(c)
    plain = ('<div class="c"><h2>How this was worked out</h2><ol>' + "".join(f'<li><b>{e(x["title"])}.</b> {e(x["text"])}' + (f' <span class="muted">({e(x["rule"])})</span>' if x["rule"] else "") + (f' <span class="muted">[{e(", ".join(x["rule_ids"]))}]</span>' if x.get("rule_ids") else "") + "</li>" for x in ex["steps"]) + "</ol>"
             + ("<h3>Open points</h3><ul>" + "".join(f'<li>{e(f["text"])}</li>' for f in ex["flags"]) + "</ul>" if ex["flags"] else "")
             + '<p class="muted">This describes what the calculation did; it is not tax or legal advice.</p></div>')
    doctor = ""
    findings = [f for f in v.get("coverage_doctor", []) if f["level"] != "ok"]
    if findings:
        doctor = '<h3>Why this rule applies</h3><ul>' + "".join(
            f'<li><b>{e(f["title"])}.</b> {e(f["why"])}' + (f' <span class="muted">{e(f["fix"])}</span>' if f["fix"] else "") + "</li>" for f in findings) + "</ul>"
    pr = d.get("prediction")
    expect = ""
    if pr and pr["method"] != "default" and pr["based_on_all_invoices"] >= ENOUGH_HISTORY:
        expect = _expected(pr)
    elif pr and pr["method"] != "default":
        expect = f'<p class="muted">Too little payment history to estimate a payment date yet: {counted(pr["based_on_all_invoices"], "paid invoice")} so far.</p>'
    elif pr:
        expect = '<p class="muted">No payment history yet, so no expected payment date.</p>'
    pm = d.get("promises")
    if pm and pm["promises"]:
        expect += (f'<p class="muted">Promises by this buyer: {pm["kept"]} kept, {pm["broken"]} broken, {pm["pending"]} still to come. Reliability {round(pm["p_keep"] * 100)}% '
                   f'(softened toward a neutral start while there are few). For your eyes only; the buyer never sees it.</p>')
    chart = ""
    if d.get("curve"):
        from .charts import interest_clock_svg
        pts, today_off, rests = d["curve"]
        chart = (f'<h3>Interest clock</h3>{interest_clock_svg(pts, today_off, rests)}<p class="muted">Interest rises with each monthly rest and continues until the invoice is paid. The dot is today; the line shows the next 60 days.</p>')
    summary = f'<div class="c"><h2>Invoice {e(v["invoice_number"])}</h2>{dl}{expect}{doctor}{chart}<details><summary class="muted">Technical trace</summary>{trace}</details><p><a href="/app/invoices/{iid}/certificate">Calculation certificate (print)</a> · <a href="/app/invoices/{iid}/certificate?fmt=json">download JSON</a> · <a href="/app/invoices/{iid}/settlement">What if (settlement)</a> · <a href="/app/invoices/{iid}/notice">Draft a notice</a></p></div>'
    summary += plain

    consent = ""
    if d["opted_in"]:
        consent = _yn_form(f"/app/invoices/{iid}/optin", csrf, "opt", "Record consent", "Withdraw consent", True, "Buyer has agreed to WhatsApp reminders")
    else:
        consent = (f'<form method="post" action="/app/invoices/{iid}/optin">{_csrf(csrf)}<label><input id="cf" type="checkbox" name="confirm" value="on"> '
                   f'I confirm this buyer has agreed to receive payment reminders on WhatsApp.</label><input type="hidden" name="opt" value="yes">'
                   f'<details><summary class="muted">Also by SMS or email (only if the buyer agreed to those too)</summary>'
                   f'<p><label><input type="checkbox" name="ch_sms" value="on"> SMS</label> <label><input type="checkbox" name="ch_email" value="on"> Email</label></p>'
                   f'<div class="row"><div><label for="em">Email address</label><input id="em" name="email" type="email" maxlength="200" autocomplete="email"></div>'
                   f'<div><label for="pf">Preferred channel</label><select id="pf" name="preferred"><option value="">WhatsApp</option><option value="sms">SMS</option><option value="email">Email</option></select></div></div></details>'
                   f'<p><button type="submit">Record consent</button></p></form>')
    if not d["opted_in"] and d.get("opted_out_at"):
        consent = (f'<p><b>Consent was withdrawn on {e(ist_date(d["opted_out_at"]))}.</b> Record it again only if the buyer has agreed since then.</p>') + consent
    link = ""
    if d["link_url"]:
        link = f'<p>Buyer link (expires {e(ist_date(d["link_expires"]))}; opened {d["link_views"]} time{"s" if d["link_views"] != 1 else ""}):<br><code>{e(d["link_url"])}</code></p>'
    ev_rows = "".join(
        f'<tr><td>{e(_kind(x["kind"]))}</td><td><a href="/app/evidence/{e(x["id"])}/download">{e(x["filename"])}</a> <span class="muted">{x["size"]:,} bytes, {e(ist_date(x["uploaded_at"]))}'
        + (f' · {e(x["note"])}' if x.get("note") else "") + f'</span></td><td><form method="post" action="/app/evidence/{e(x["id"])}/delete" class="row">{_csrf(csrf)}<button class="alt red" type="submit">Remove file</button></form></td></tr>'
        for x in d.get("evidence", []))
    evidence = ('<div class="c"><h2>Evidence</h2>'
                + (f'<table>{ev_rows}</table><p><a href="/app/invoices/{iid}/evidence/bundle">Download evidence bundle (zip)</a> · <a href="/app/invoices/{iid}/filing-pack">Filing pack for this buyer (zip, for a practitioner)</a> <span class="muted">files, hashes and the calculation certificate</span></p>' if ev_rows else f'<p><a href="/app/invoices/{iid}/filing-pack">Filing pack for this buyer (zip, for a practitioner)</a></p><p class="muted">No files yet. Attach proof of delivery, the e-way bill, the purchase order or the agreement: it supports a claim if the buyer disputes.</p>' + (f'<p class="muted">For {e(d["pack"]["name"])}, usually: {e(", ".join(d["pack"]["evidence"]))}.</p>' if d.get("pack") else ""))
                + f'<form method="post" action="/app/invoices/{iid}/evidence" enctype="multipart/form-data">{_csrf(csrf)}'
                '<div class="row"><div><label for="ek">Kind</label><select id="ek" name="kind"><option value="POD">Proof of delivery</option><option value="EWAY_BILL">E-way bill</option><option value="PO">Purchase order</option>'
                '<option value="AGREEMENT">Written agreement</option><option value="CORRESPONDENCE">Correspondence</option><option value="OTHER">Other</option></select></div>'
                '<div><label for="ef">File (up to 5 MB)</label><input id="ef" type="file" name="file" required></div>'
                '<div><label for="en">Note</label><input id="en" name="note" maxlength="300"></div><button class="alt" type="submit">Add file</button></div></form></div>')
    xs = []
    for x in d.get("extractions", []):
        fl = "".join(f'<li>{e(f["text"])}</li>' for f in x["findings"]) or "<li>Nothing differs from Tally.</li>"
        fs = ", ".join(f'{e(f["name"].replace("_", " "))}: {e(str(f["value"]))} <span class="muted">({int(f["confidence"] * 100)}%)</span>' for f in x["fields"] if f["name"] != "document_type")
        act = ""
        if x["status"] == "review":
            p = x["proposal"]
            act = (f'<form method="post" action="/app/invoices/{iid}/extractions/{e(x["id"])}/decide" class="row">{_csrf(csrf)}'
                   + (f'<button type="submit" name="decision" value="apply">Record {p["days"]} credit days as a written agreement</button> <span class="muted">only if the signed agreement exists</span>' if p else "")
                   + '<button class="alt" type="submit" name="decision" value="dismiss">Dismiss</button></form>')
        xs.append(f'<div><h3>{e(x["doc_type"].replace("_", " ").title())} <span class="muted">({e(x["status"])})</span></h3><p class="muted">{fs or "No fields found."}</p><ul>{fl}</ul>{act}</div>')
    papers = f'<div class="c"><h2>Papers read</h2><p class="muted">Read from text. Prompts to look at, never verdicts; nothing changes unless you say so.</p>{"".join(xs)}</div>' if xs else ""
    adj_rows = "".join(
        f'<tr><td>{e(a["kind"].replace("_", " ").title())}</td><td>{e(a["event_date"])}{" <span class=muted>(date is a guess)</span>" if a["approximate"] else ""}</td><td>{e(inr(a["paise"] / 100))}</td>'
        f'<td class="muted">{e(a["source"])}{(" · " + e(a["note"])) if a.get("note") else ""}</td><td><form method="post" action="/app/invoices/{iid}/adjustments/{e(a["id"])}/delete" class="row">{_csrf(csrf)}'
        f'<button class="alt red" type="submit">Remove entry</button></form></td></tr>' for a in d.get("adjustments", []))
    adjustments = ('<div class="c"><h2>Payments and adjustments</h2><p class="muted">Interest follows the balance on the date of each one. Part payments seen in Tally appear with a guessed date: replace them with the real date.</p>'
                   + (f'<table>{adj_rows}</table>' if adj_rows else '<p class="muted">None recorded.</p>')
                   + f'<form method="post" action="/app/invoices/{iid}/adjustments"><div class="row">{_csrf(csrf)}<div><label for="ak">Kind</label><select id="ak" name="kind"><option value="payment">Payment</option>'
                   '<option value="credit_note">Credit note</option><option value="tds">TDS deducted by buyer</option><option value="advance">Advance</option></select></div>'
                   '<div><label for="ad">Date</label><input id="ad" type="date" name="date" max="' + d["today"].isoformat() + '" required></div><div><label for="aa">Amount (Rs)</label><input id="aa" name="amount" inputmode="decimal" required pattern="[0-9][0-9,]*([.][0-9]{1,2})?" title="A number, for example 25000 or 25000.50"></div>'
                   '<div><label for="an2">Note</label><input id="an2" name="note" maxlength="200"></div><button class="alt" type="submit">Add entry</button></div></form></div>')
    controls = (
        '<div class="c"><h2>Written agreement</h2>'
        + (_yn_form(f"/app/invoices/{iid}/agreement", csrf, "value", "", "Mark as not agreed", True, "Written agreement with this buyer")
           if d["agreement"] else
           (f'<p class="muted">Tally shows {d["tally_days"]}-day payment terms for this bill. Tally terms alone are not a written agreement: record it only if you hold one.</p>' if d.get("tally_days") else "")
           + f'<form method="post" action="/app/invoices/{iid}/agreement" class="row">{_csrf(csrf)}<div><label for="dy">Written payment agreement (days agreed, up to 45)</label>'
           f'<input id="dy" name="days" type="number" min="1" max="45" value="{min(d.get("tally_days") or 45, 45)}" size="4"></div><button class="alt" name="value" value="yes" type="submit">Record agreement</button></form>')
        + '</div><div class="c">' + _terms_block(d, iid, csrf)
        + '</div><div class="c"><h2>Reminders</h2>' + consent
        + _yn_form(f"/app/invoices/{iid}/pause", csrf, "value", "Pause reminders", "Resume reminders", d["paused"], "Reminders paused for this invoice")
        + f'<p class="muted">Next reminder: {e(d["next_step"] or "none")}</p></div><div class="c"><h2>Buyer link</h2>' + link
        + f'<form method="post" action="/app/invoices/{iid}/link" class="row">{_csrf(csrf)}<button class="alt" type="submit">Create buyer link</button></form>'
        + (f'<form method="post" action="/app/invoices/{iid}/link/revoke" class="row mt6">{_csrf(csrf)}<button class="alt red" type="submit">Revoke links</button></form>' if d["link_url"] else "")
        + (f'<hr><form method="post" action="/app/invoices/{iid}/dispute/resolve" class="row">{_csrf(csrf)}<span>The buyer disputed this invoice{(" " + str(d["dispute_days"]) + " days ago") if d.get("dispute_days") else ""}. Reminders are on hold until it is resolved.</span>'
                                                                 + '<label for="do">How did it end?</label><select id="do" name="outcome"><option value="">Not recorded</option>' + "".join(f'<option value="{e(k)}">{e(txt.split(":")[0])}</option>' for k, txt in __import__("dueclock.core.disputes", fromlist=["OUTCOMES"]).OUTCOMES.items())
                                                                 + '</select><label for="dn">Note for your records</label><input id="dn" name="note" maxlength="300"><label for="dr">Message to the buyer (they will see this)</label><input id="dr" name="reply" maxlength="300"><button type="submit">Mark dispute resolved</button></form>' if v["status"] == "DISPUTED" else "")
        + '</div>')
    tl = "".join(f'<tr><td class="muted nowrap">{e(ist_stamp(t["at"]))}</td><td>{e(t["text"])}</td></tr>' for t in d["timeline"])
    timeline = f'<div class="c"><h2>History</h2><table><tbody>{tl or "<tr><td class=muted>No activity yet. Reminders and payments appear here.</td></tr>"}</tbody></table></div>'
    body = f'<p><a href="/app">&larr; Collections</a></p><h1>{e(v["buyer_name"])}</h1><p class="lead{" late" if c["overdue_days"] > 0 else ""}"><b>{e(inr(v["outstanding"]))}</b> <span>{e(status)}</span></p><p><a class="btn" href="/app/invoices/{iid}/notice">Draft a notice</a></p>{summary}{controls}{adjustments}{evidence}{papers}{timeline}'
    return layout(f"Invoice {v['invoice_number']}", section_links(body, "</a></p>", skip=1), active="dash", csrf=csrf, seller=seller, flash=flash, err=err)


def payments_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    s = d["summary"]
    cards = []
    for cr in d["credits"]:
        head = (f'<b>{e(inr(cr["amount"]))}</b> on {e(fmt_date(date.fromisoformat(cr["date"])))} '
                f'{_badge(cr["status"], "ok" if cr["status"] == "matched" else ("warn" if cr["status"] in ("suggested", "partial") else ""))}'
                f'<br><span class="muted" translate="no">{e(cr["narration"] or "")}</span>')
        ms = ""
        for m in cr["matches"]:
            allocs = "; ".join(f'{e(a["invoice_number"] or "")} {e(inr(a["amount"]))}'
                               + (f' ({e(inr(a["in_tally"]))} was already in Tally, so not taken off again. If that is wrong, undo and assign it as new money)'
                                  if m["status"] == "confirmed" and a.get("in_tally") else "") for a in m["allocations"])
            reasons = ", ".join(e(r.replace("_", " ").lower().replace("tds", "TDS")) for r in m["reasons"])
            if m["status"] == "suggested":
                q, ask = m.get("tally_question"), ""
                if q:
                    on = lambda flag: " checked" if q["default"] is flag else ""
                    ask = (f'<span class="muted">Tally already shows {e(inr(q["unclaimed_paise"] / 100))} received here that no bank credit is tied to. Is this that money?</span><br>'
                           f'<label><input type="radio" name="in_tally" value="yes"{on(True)}> Yes, already in Tally (do not take it off again)</label> '
                           f'<label><input type="radio" name="in_tally" value="no"{on(False)}> No, new money (take it off the balance)</label><br>')
                if m.get("also_in_tally_on"):
                    ask = f'<span class="muted">Tally also shows this amount already received on {e(", ".join(m["also_in_tally_on"]))}. Check that first.</span><br>' + ask
                act = (f'<form method="post" action="/app/matches/{e(m["id"])}/confirm" class="row inl">{_csrf(csrf)}{ask}<button type="submit">Confirm match</button></form> '
                       f'<form method="post" action="/app/matches/{e(m["id"])}/reject" class="inl">{_csrf(csrf)}<button class="alt" type="submit">Reject match</button></form>')
            elif m["status"] == "confirmed":
                act = (f'{_badge("confirmed", "ok")} <form method="post" action="/app/matches/{e(m["id"])}/unconfirm" class="inl">{_csrf(csrf)}'
                       f'<button class="alt" type="submit">Undo match</button></form>')
            else:
                act = _badge(m["status"])
            ms += f'<p>{allocs} <span class="muted">(confidence {round(m["score"] * 100)}%: {reasons})</span><br>{act}</p>'
        manual = ""
        free = {i["id"]: i for i in d.get("tally_receipts", [])}
        choices = d["open_invoices"] + [i for i in free.values() if i["id"] not in {o["id"] for o in d["open_invoices"]}]
        if cr["status"] in ("unmatched", "suggested", "partial") and choices:
            # nothing is pre-chosen (one press must not credit a bill nobody picked); bills this credit was matched against, and their buyers, come first
            hinted = {a["invoice_number"] for mm in cr["matches"] for a in mm["allocations"]}
            near = {i["buyer_name"] for i in choices if i["invoice_number"] in hinted}
            opts = '<option value="">Choose an invoice</option>' + "".join(f'<option value="{e(i["id"])}">{e(i["invoice_number"])} · {e(i["buyer_name"])} · {e(inr(max(0, i["effective_paise"]) / 100))}'
                                                                         + (f' (in Tally, not tied to a credit: {e(inr(free[i["id"]]["unclaimed_paise"] / 100))})' if i["id"] in free else "") + '</option>'
                                                                         for i in sorted(choices, key=lambda i: i["buyer_name"] not in near))
            ask = (f'<div><label for="it-{e(cr["id"])}">Already in Tally?</label><select id="it-{e(cr["id"])}" name="in_tally"><option value="">Only if the amount matches exactly</option>'
                   '<option value="yes">Yes, do not take it off again</option><option value="no">No, new money</option></select></div>') if free else ""
            manual = (f'<form method="post" action="/app/credits/{e(cr["id"])}/manual" class="row">{_csrf(csrf)}<div><label for="as-{e(cr["id"])}">Assign to invoice</label><select id="as-{e(cr["id"])}" name="invoice_id" required>{opts}</select></div>'
                      f'<div><label for="am-{e(cr["id"])}">Amount (Rs)</label><input id="am-{e(cr["id"])}" inputmode="decimal" name="amount" value="{cr["amount"] - cr["matched"]:.2f}" size="10" pattern="[0-9][0-9,]*([.][0-9]{{1,2}})?" title="A number, for example 25000 or 25000.50"></div>{ask}<button class="alt" type="submit">Assign payment</button></form>'
                      f'<form method="post" action="/app/credits/{e(cr["id"])}/ignore" class="mt6">{_csrf(csrf)}<button class="alt" type="submit">Ignore this credit</button></form>')
        cards.append(f'<div class="c">{head}{ms}{manual}</div>')
    imp = (f'<div class="c"><h2>Import a bank statement</h2><form method="post" action="/app/credits/import">{_csrf(csrf)}<label for="t">Paste the CSV (with the header row)</label>'
           f'<textarea id="t" name="text" rows="5" required></textarea><p><button type="submit">Import and suggest matches</button></p></form>'
           f'<form method="post" action="/app/credits/import-pdf" enctype="multipart/form-data">{_csrf(csrf)}<label for="pf">Or a statement as a PDF (with selectable text; scans cannot be read)</label>'
           f'<input id="pf" name="file" type="file" accept=".pdf,application/pdf" required><p class="muted">Credits are read from the running balance; anything it cannot classify is skipped, never guessed. Check each suggested match as usual.</p>'
           f'<p><button type="submit" class="alt">Import the PDF</button></p></form></div>')
    cr_s = s["credits"]
    sumtxt = ", ".join(f'{v["count"]} {CREDIT_STATES.get(k, k)}' for k, v in sorted(cr_s.items())) or "no credits yet"
    mn = s["matched_not_yet_in_tally"]
    q = d.get("q", "")
    search = (f'<form method="get" action="/app/payments" class="row" role="search"><div><label for="q">Find a credit (narration, amount or date)</label>'
              f'<input id="q" name="q" type="search" maxlength="80" value="{e(q)}"></div><button class="alt" type="submit">Search credits</button></form>') if d.get("total", 0) > 20 or q else ""
    if q and not cards:
        cards = [f'<div class="c">No credit matches "{e(q)}". <a href="/app/payments">Clear the search</a>.</div>']
    body = (f'<h1>Payments</h1><p class="muted">Credits: {e(sumtxt)}. Matched but not yet posted in Tally: {counted(mn["invoices"], "invoice")}, {e(inr(mn["amount"]))}.</p>'
            f'{(search + "".join(cards) + imp) if cards else (imp + search + "<p class=muted>No bank credits imported yet.</p>")}')          # what needs a decision comes before the import box
    return layout("Payments", body, active="pay", csrf=csrf, seller=seller, flash=flash, err=err)


def _field(name: str, label: str, value: Any, errors: Dict[str, str], *, kind: str = "text", hint: str = "", options: Sequence[Tuple[str, str]] = (), maxlength: int = 120) -> str:
    v = "" if value is None else str(value)
    msg = f'<div class="fe" role="alert" id="f_{name}_err">{e(errors[name])}</div>' if name in errors else ""
    if options:
        opts = '<option value="">Choose...</option>' + "".join(f'<option value="{e(k)}"{" selected" if k == v.upper() else ""}>{e(t)}</option>' for k, t in options)
        ctl = f'<select id="f_{name}" name="{name}">{opts}</select>'
    else:
        ctl = f'<input id="f_{name}" name="{name}" type="{kind}" value="{e(v, quote=True)}" maxlength="{maxlength}"' + ({"tel": ' autocomplete="tel"', "email": ' autocomplete="email"'}.get(kind, "")) + (f' aria-invalid="true" aria-describedby="f_{name}_err"' if name in errors else "") + ">"
    return f'<label for="f_{name}">{e(label)}</label>{ctl}{msg}' + (f'<p class="muted">{e(hint)}</p>' if hint and name not in errors else "")


def business_card(d: Dict[str, Any], csrf: str) -> str:
    sv, er = d.get("profile") or {}, d.get("profile_errors") or {}
    cat = (("MICRO", "Micro"), ("SMALL", "Small"), ("MEDIUM", "Medium"), ("LARGE", "Large"))
    act = (("MANUFACTURING", "Manufacturing"), ("SERVICES", "Services"), ("TRADING", "Trading"))
    prev = "".join(f'<li class="pv {e(k)}">{e(t)}</li>' for k, t in d.get("profile_preview", []))
    return (f'<div class="c" id="business"><h2>Your business</h2><p class="muted">This decides whether the statutory payment clock applies to your invoices. '
            f'Take the category and activity from your Udyam certificate.</p>'
            f'<form method="post" action="/app/settings/business">{_csrf(csrf)}'
            + _field("business_name", "Business name (shown to buyers)", sv.get("business_name"), er)
            + _field("category", "Category (Udyam)", sv.get("category"), er, options=cat)
            + _field("activity", "Activity", sv.get("activity"), er, options=act, hint="Traders are outside the MSMED payment rules.")
            + _field("udyam_number", "Udyam registration number", sv.get("udyam_number"), er, hint="UDYAM-KA-03-0012345")
            + _field("udyam_registration_date", "Udyam registration date", sv.get("udyam_registration_date"), er, kind="date", hint="From the certificate. Supplies before this date are flagged for review.")
            + _field("gstin", "GSTIN (optional)", sv.get("gstin"), er, maxlength=15)
            + _field("upi_vpa", "Your UPI ID (for the Pay button)", sv.get("upi_vpa"), er, hint="Buyers pay this account directly; DueClock never holds money.")
            + _field("phone", "Phone (optional)", sv.get("phone"), er, kind="tel", maxlength=20)
            + _field("email", "Email (optional)", sv.get("email"), er, kind="email")
            + '<button type="submit">Save business details</button></form>'
            + (f'<h3>What this means</h3><ul>{prev}</ul>' if prev else "") + '</div>')


def settings_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    rem = d["reminders"]
    paused = d["paused"]
    toggle = (f'<form method="post" action="/app/settings/reminders" class="row">{_csrf(csrf)}<span>Reminders are <b>{"PAUSED" if paused else "on"}</b> for the whole company.</span>'
              f'<button class="{"" if paused else "alt"}" name="value" value="{"resume" if paused else "pause"}" type="submit">{"Resume reminders" if paused else "Pause all reminders"}</button></form>')
    prev = ""
    if d["preview"]["decisions"]:
        prev = "<ul>" + "".join(f'<li>{e(x["buyer"])} · {e(x["invoice"])} · {e(STEP_NAMES.get(x["step"].split(":")[0], x["step"]))}</li>' for x in d["preview"]["decisions"][:20]) + "</ul>"
    else:
        prev = '<p class="muted">Nothing is due to send right now (it depends on the time of day, consent and each invoice\'s schedule).</p>'
    sy = "".join(f'<tr><td>{e(ist_stamp(s_["finished_at"]))}</td><td>{e(s_["status"])}</td><td class="n">{s_["records_received"]}</td><td class="n">{s_["errors"]}</td><td>{e(s_["connector_version"] or "")}</td><td>{e(s_["tally_version"] or "")}</td></tr>' for s_ in d["syncs"])
    dg = ('<div class="c"><h2>Buyer contacts</h2><p class="muted">Many Tally companies have no buyer mobile numbers. <a href="/app/contacts">Paste a CSV of names, mobiles and emails</a> to fill them in (preview first).</p></div>'
          f'<div class="c"><h2>Daily digest</h2><p class="muted">One email a day, after 8 in the morning, to the business email in your profile: what is overdue and who to chase first. '
          f'<a href="/app/receivables.csv">Download receivables as a spreadsheet (CSV)</a>.</p><form method="post" action="/app/settings/digest" class="row">{_csrf(csrf)}'
          f'<input type="hidden" name="on" value="{"no" if d.get("digest") else "yes"}"><span>The digest is <b>{"on" if d.get("digest") else "off"}</b>.</span><button class="alt" type="submit">{"Turn off" if d.get("digest") else "Turn on"}</button></form>'
          f'<form method="post" action="/app/settings/digest" class="row">{_csrf(csrf)}<input type="hidden" name="which" value="weekly"><input type="hidden" name="on" value="{"no" if d.get("weekly") else "yes"}">'
          f'<span>The Monday weekly report (what changed since last week) is <b>{"on" if d.get("weekly") else "off"}</b>.</span><button class="alt" type="submit">{"Turn off" if d.get("weekly") else "Turn on"}</button></form></div>')
    gv = d.get("grievance") or {}
    dg += (f'<div class="c"><h2>Who buyers write to about their data</h2><p class="muted">Shown at the bottom of every page your buyers open, for questions, corrections and deletion requests. Leave the email empty to use DueClock\'s default address.</p>'
           f'<form method="post" action="/app/settings/grievance">{_csrf(csrf)}<label for="gn">Name or role (optional)</label><input id="gn" name="name" maxlength="80" value="{e(gv.get("name", ""), quote=True)}">'
           f'<label for="ge">Email</label><input id="ge" name="email" type="email" autocomplete="email" maxlength="120" value="{e(gv.get("email", ""), quote=True)}"><button class="alt" type="submit">Save contact</button></form></div>')
    bt = d.get("bot") or {}
    bot_card = ('<div class="c"><h2>WhatsApp owner bot</h2><p class="muted">Control DueClock from your own phone: ask who owes you, see who to chase, pause reminders, record a payment (it asks you to confirm). '
                'Only the phone you pair can use it.</p>'
                + (f'<p>Paired phone: <b>{e(bt["phone"])}</b></p><form method="post" action="/app/settings/bot/unpair" class="row">{_csrf(csrf)}<button class="alt red" type="submit">Remove this phone</button></form>' if bt.get("phone") else "")
                + (f'<div class="flash" role="status">From the phone ending {e(bt["pair"]["phone_tail"])}, send this WhatsApp message to the DueClock number within 15 minutes: <b>PAIR {e(bt["pair"]["code"])}</b></div>' if bt.get("pair") else "")
                + f'<form method="post" action="/app/settings/bot/pair" class="row">{_csrf(csrf)}<div><label for="bm">Your WhatsApp number</label><input id="bm" name="mobile" type="tel" autocomplete="tel" required></div>'
                f'<button class="alt" type="submit">{"Pair a different phone" if bt.get("phone") else "Create pairing code"}</button></form></div>')
    pk = d.get("pack")
    pack_card = ('<div class="c"><h2>Industry preset</h2><p class="muted">A starting point, not advice: it pre-fills what you do and the payment terms you offer, and suggests which proofs to keep. '
                 'The legal rules are the same for every industry. Review everything it suggests.</p>'
                 + (f'<p>Chosen: <b>{e(pk["name"])}</b>; typical terms {pk["terms_days"]} days.</p><ul>' + "".join(f"<li>{e(n)}</li>" for n in pk["notes"] + GENERAL_NOTES) + "</ul>" if pk else "")
                 + f'<form method="post" action="/app/settings/pack" class="row">{_csrf(csrf)}<div><label for="pk">Industry</label><select id="pk" name="pack">'
                 + "".join(f'<option value="{e(x["id"])}"{" selected" if pk and pk["id"] == x["id"] else ""}>{e(x["name"])}</option>' for x in d.get("packs", []))
                 + '</select></div><button class="alt" type="submit">Use this preset</button></form></div>')
    body = (f'<h1>Settings</h1>{business_card(d, csrf)}{pack_card}{bot_card}{dg}<div class="c"><h2>Reminders</h2>{toggle}'
            f'<p class="muted">WhatsApp sender: {"configured" if d["sender"] else "not configured (reminders cannot be sent)"}. Languages: {e(", ".join(d["languages"]))}. '
            f'Sent: {rem["accepted"]}{(", opened: " + str(round(rem["open_rate"] * 100)) + "%") if rem["open_rate"] is not None else ""}.</p>'
            f'<h2>Would send now</h2>{prev}</div>'
            f'<div class="c"><h2>Tally syncs</h2><table><thead><tr><th>When</th><th>Status</th><th class="n">Records</th><th class="n">Errors</th><th>Connector</th><th>Tally</th></tr></thead><tbody>'
            f'{sy or "<tr><td colspan=6 class=muted>No syncs yet.</td></tr>"}</tbody></table></div>'
            f'<div class="c"><h2>Your data</h2><p class="muted">One zip of spreadsheets with everything you have here: invoices, buyers with their contacts, adjustments, bank credits, buyer events and the audit log.</p>'
            f'<p><a href="/app/export.zip">Download all my data (zip)</a></p></div>')
    return layout("Settings", section_links(body, "</h1>"), active="set", csrf=csrf, seller=seller, flash=flash, err=err)


def not_found_page() -> str:
    return layout("Not found", '<h1>Not found</h1><p><a href="/app">Back to Collections</a></p>')


def settlement_page(v: Dict[str, Any], res: Dict[str, Any], q: Dict[str, str], seller: str, err: str = "") -> str:
    """What-if page (F-016): a GET form, so nothing is changed by looking."""
    inr_ = lambda x: e(inr(x))
    iid = e(v["id"])
    form = (f'<form method="get" action="/app/invoices/{iid}/settlement" class="row">'
            f'<div><label for="po">Pay on</label><input id="po" type="date" name="pay_on" value="{e(q.get("pay_on", ""))}"></div>'
            f'<div><label for="pa">Part payment (Rs)</label><input id="pa" name="pay_amount" inputmode="decimal" value="{e(q.get("pay_amount", ""))}"></div>'
            f'<div><label for="wi">Waive interest (%)</label><input id="wi" name="waive" inputmode="decimal" value="{e(q.get("waive", ""))}"></div>'
            f'<div><label for="ed">Early-payment discount (%)</label><input id="ed" name="discount" inputmode="decimal" value="{e(q.get("discount", ""))}"></div>'
            '<button type="submit">Calculate offer</button></form>')
    body = f'<p><a href="/app/invoices/{iid}">&larr; Invoice {e(v["invoice_number"])}</a></p><h1>What if: {e(v["buyer_name"])}</h1>{form}'
    if err:
        body += f'<div class="flash err" role="alert">{e(err)}</div>'
    elif res:
        o, fs = res["owed_on_pay_date"], res["full_settlement"]
        body += (f'<div class="c"><h2>If paid in full on {e(res["pay_on"])}</h2><dl><dt>Principal</dt><dd>{inr_(o["principal"])}</dd><dt>Interest owed</dt><dd>{inr_(o["interest"])}</dd>'
                 f'<dt>Interest waived</dt><dd>{inr_(fs["interest_waived"])}</dd><dt>Early-payment discount</dt><dd>{inr_(fs["early_payment_discount"])}</dd>'
                 f'<dt><b>Buyer pays</b></dt><dd><b>{inr_(fs["payable"])}</b></dd><dt>You give up</dt><dd>{inr_(fs["seller_gives_up"])}</dd></dl>'
                 + (f'<p class="muted">{e(fs["note"])}</p>' if fs["note"] else "") + "</div>")
        if "part_payment" in res:
            pp = res["part_payment"]
            rows = "".join(f'<tr><td>{e(k.replace("_", " "))}</td><td>{inr_(x["principal_remaining"])}</td><td>{inr_(x["interest_remaining"])}</td><td>{inr_(x["total_remaining"])}</td></tr>' for k, x in pp["if_applied"].items())
            body += (f'<div class="c"><h2>After a part payment of {inr_(pp["amount"])}</h2><table><tr><th>Applied</th><th>Principal left</th><th>Interest left</th><th>Total left</th></tr>{rows}</table>'
                     f'<p class="muted">{"Rule in force: " + e(pp["applied_rule"]) if res["allocation_ruled"] else "Which rule applies is awaiting a reviewer ruling, so both are shown."}</p></div>')
        if res["review_flags"]:
            from .explain import FLAG_TEXT
            body += '<div class="c"><h2>Open points</h2><ul>' + "".join(f'<li>{e(FLAG_TEXT.get(f, f.replace("_", " ").capitalize()))}</li>' for f in res["review_flags"]) + "</ul></div>"
    return layout("What if", body, active="dash", seller=seller)


def _trend(rows: list) -> str:
    """What is owed and what is late, one point a day, with the change said in words too."""
    if len(rows) < 2:
        return '<div class="c"><h2>Owed and late over time</h2><p class="muted">The chart starts once there are two days of records. One line of totals is kept each day the reminder run happens.</p></div>'
    from .charts import trend_svg
    first, last = rows[0], rows[-1]
    d0, d1 = date.fromisoformat(first["day"]), date.fromisoformat(last["day"])
    said = []
    for key, name in (("outstanding_paise", "Owed"), ("overdue_paise", "Late")):
        a, b = first[key] / 100, last[key] / 100
        change = "no change" if a == b else f"{'up' if b > a else 'down'} {rupees_sign(abs(b - a), 0)}"
        said.append(f"{name}: {rupees_sign(a, 0)} then, {rupees_sign(b, 0)} now ({change}).")
    svg = trend_svg([date.fromisoformat(r["day"]).toordinal() for r in rows], [r["outstanding_paise"] / 100 for r in rows], [r["overdue_paise"] / 100 for r in rows],
                    _day(d0.isoformat()), _day(d1.isoformat()), "Money owed (solid line) and late (dashed line) over time")
    return (f'<div class="c"><h2>Owed and late over time</h2><p>Since {_day(d0.isoformat())}. {e(" ".join(said))}</p>{svg}'
            '<p class="muted">Solid line: everything owed to you. Dashed line: the part past its due date.</p></div>')


def insights_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    """Ageing, DSO, concentration, buyer league and the year-end (Section 43B(h)) position: read-only."""
    inr_ = lambda x: e(inr(x))
    ag = "".join(f'<tr><td>{e(b["label"])}</td><td>{b["invoices"]}</td><td>{inr_(b["outstanding"])}</td><td>{b["share_pct"]}%</td><td>{inr_(b["interest"])}</td></tr>' for b in d["ageing"])
    con = d["concentration"]
    top = "".join(f'<tr><td>{e(t["buyer"])}</td><td>{inr_(t["outstanding"])}</td><td>{t["share_pct"]}%</td></tr>' for t in con["top"])
    lg = "".join(f'<tr><td>{e(r["buyer"])}</td><td>{r["invoices"]}</td><td>{inr_(r["outstanding"])}</td><td>{inr_(r["overdue"])}</td><td>{r["max_overdue_days"]}</td><td>{r["avg_overdue_days"]}</td></tr>' for r in d["league"][:SHOWN_ROWS])
    ye = d["year_end"]
    risk = "".join(f'<tr><td>{e(b["buyer"])}</td><td>{b["invoices"]}</td><td>{inr_(b["at_risk"])}</td><td>{_day(b["earliest_due"])}</td></tr>' for b in ye["buyers_at_risk"][:SHOWN_ROWS])
    t = ye["totals"]
    late = "".join(f'<tr><td>{e(r["invoice"])}</td><td>{_day(r["due_date"])}</td><td>{inr_(r["paid_after_year_end"])}{" (payment date estimated)" if r["date_approximate"] else ""}</td></tr>' for r in ye["paid_late_since_last_year_end"][:SHOWN_ROWS])
    late = (f'<div class="c"><h2>Paid late, after {_day(ye["last_year_end"])}</h2><p class="muted">These were past the limit and unpaid on that day. The buyer may only claim the expense in the year of payment. Their accountant decides.</p>'
            f'<table><tr><th>Invoice</th><th>Was due</th><th>Paid since</th></tr>{late}</table></div>') if late else ""
    dso = f'{d["dso_90_days"]} days' if d["dso_90_days"] is not None else "not enough sales in the last 90 days"
    body = (f'<h1>Insights</h1><p class="muted">As of {_day(d["as_of"])}. Days sales outstanding (90 days): <b>{e(dso)}</b>.</p>'
            f'{_trend(d.get("trend") or [])}'
            f'<div class="c"><h2>Ageing</h2><table><tr><th>Bucket</th><th>Invoices</th><th>Outstanding</th><th>Share</th><th>Interest</th></tr>{ag}</table></div>'
            f'<div class="c"><h2>Who owes the most</h2><p class="muted">{con["buyers"]} buyer{"" if con["buyers"] == 1 else "s"}; concentration index {con["hhi"]} (above 2,500 means a few buyers dominate).</p><table><tr><th>Buyer</th><th>Outstanding</th><th>Share</th></tr>{top}</table></div>'
            f'<div class="c"><h2>Buyer league</h2><table><tr><th>Buyer</th><th>Invoices</th><th>Outstanding</th><th>Overdue</th><th>Worst days late</th><th>Average days late</th></tr>{lg or "<tr><td class=muted>Nothing outstanding.</td></tr>"}</table>'
            f'{_cut(len(d["league"]), "buyers", "The download has all of them.")}<p><a href="/app/insights.csv">Download as CSV</a></p></div>'
            f'<div class="c"><h2>Year-end position ({_day(ye["year_end"])}, {ye["days_to_year_end"]} days away)</h2>'
            f'<p>Past the limit now: <b>{inr_(t["PAST_LIMIT"])}</b>. Will pass it by year-end: <b>{inr_(t["CROSSES_BY_YEAR_END"])}</b>. Within the limit: {inr_(t["WITHIN_LIMIT"])}. Not covered: {inr_(t["NOT_COVERED"])}.</p>'
            f'<table><tr><th>Buyer</th><th>Invoices</th><th>At risk</th><th>Earliest due date</th></tr>{risk or "<tr><td class=muted>No buyer is past or heading past the limit.</td></tr>"}</table>'
            f'{_cut(len(ye["buyers_at_risk"]), "buyers at risk", "The buyer league download has every buyer.")}<p class="muted">{e(ye["note"])}</p></div>')
    body += late
    fc = d.get("forecast")
    if fc:
        frows = "".join(f'<tr><td>{w["week"]}</td><td>{_day(w["from"])}</td><td>{inr_(w["expected"])}</td><td>{inr_(w["low"])} to {inr_(w["high"])}</td><td>{inr_(w["cumulative_expected"])}</td></tr>' for w in fc["weeks"])
        body += (f'<div class="c"><h2>Expected collections, next 13 weeks</h2><p class="muted">{inr_(fc["expected_within_horizon"])} expected within 13 weeks, {inr_(fc["expected_beyond_horizon"])} later, out of {inr_(fc["outstanding"])} outstanding. '
                 f'Based on {fc["history_invoices"]} earlier paid invoices. {e(" ".join(a[0].upper() + a[1:] + "." for a in fc["assumptions"]))}</p>'
                 f'<table><tr><th>Week</th><th>From</th><th>Expected</th><th>Likely range</th><th>Running total</th></tr>{frows}</table></div>')
    ds = d.get("disputes")
    if ds and ds["raised"]:
        from .disputes import OUTCOMES
        oc = "".join(f'<tr><td>{e(OUTCOMES.get(k, "Not recorded").split(":")[0])}</td><td>{n}</td></tr>' for k, n in ds["by_outcome"].items())
        rs = "".join(f'<tr><td>{e(k)}</td><td>{n}</td></tr>' for k, n in ds["by_reason"].items())
        med = f'{ds["median_days_to_resolve"]} days' if ds["median_days_to_resolve"] is not None else "none closed yet"
        old = f', the oldest open {ds["open_oldest_days"]} days' if ds["open_oldest_days"] is not None else ""
        body += (f'<div class="c"><h2>Disputes</h2><p class="muted">{ds["raised"]} raised, {ds["resolved"]} closed (median {e(med)}), {ds["open"]} open now{e(old)}. Counts only: DueClock does not judge who was right.</p>'
                 f'<table><tr><th>How it ended</th><th>Disputes</th></tr>{oc or "<tr><td class=muted>None closed yet.</td></tr>"}</table>'
                 f'<table><tr><th>Reason given by the buyer</th><th>Disputes</th></tr>{rs}</table></div>')
    from .anomalies import KINDS
    an = "".join(f'<tr><td>{e(a["kind"].replace("_", " ").title())}</td><td><a href="/app/invoices/{e(a["invoice_id"])}">{e(a.get("buyer_name") or "")} / {e(a.get("invoice_number") or "")}</a><br>'
                 f'<span class="muted">{e(a["detail"])}. {e(KINDS.get(a["kind"], ""))}</span></td><td><form method="post" action="/app/anomalies/{e(a["id"])}/dismiss" class="row">{_csrf(csrf)}'
                 f'<button class="alt" type="submit">Looks fine</button></form></td></tr>' for a in d.get("anomalies", [])[:SHOWN_ROWS])
    body += (f'<div class="c"><h2>Data checks</h2><p class="muted">Things in the Tally data that changed or look unusual. Each has an ordinary explanation more often than not; look, then dismiss.</p>'
             f'<table>{an or "<tr><td class=muted>Nothing to review.</td></tr>"}</table>{_cut(len(d.get("anomalies", [])), "checks", "Newest first; dismiss some to see the rest.")}</div>')
    b = d.get("bench")
    if b is not None:
        rows = "".join(f'<tr><td>{e(c["metric"])}</td><td class="n">{c["yours"]}</td><td class="n">{c["p25"]} / {c["median"]} / {c["p75"]}</td><td>{e(c["position"])}</td></tr>' for c in b["comparison"])
        body += (f'<div class="c"><h2>How you compare{(" with " + e(b["industry"])) if b["industry"] else ""}</h2><p class="muted">Anonymous: only businesses that chose to share are counted. Nothing is shown unless at least {b["k"]} share in the industry, '
                 f'and you see medians and quartiles only, never another business.</p>'
                 + (f'<table><thead><tr><th>Measure</th><th class="n">You</th><th class="n">Quarter / median / three-quarter</th><th>Where you stand</th></tr></thead><tbody>{rows}</tbody></table><p class="muted">at least {b["group"]["businesses"]} businesses.</p>' if rows else f'<p>{e(b["note"] or "")}</p>')
                 + f'<form method="post" action="/app/settings/benchmarks" class="row">{_csrf(csrf)}<input type="hidden" name="on" value="{"no" if b["sharing"] else "yes"}"><span>Sharing your numbers is <b>{"on" if b["sharing"] else "off"}</b>.</span>'
                 f'<button class="alt" type="submit">{"Stop sharing" if b["sharing"] else "Share anonymously"}</button></form></div>')
    return layout("Insights", section_links(body, "</p>"), active="ins", csrf=csrf, seller=seller, flash=flash, err=err)


CREDIT_STATES = {"suggested": "with a suggested match", "unmatched": "not matched", "partial": "partly matched", "matched": "matched", "ignored": "ignored"}
SHOWN_ROWS = 100                       # a page a phone can open; the full lists are in the downloads


def _cut(total: int, what: str, rest: str) -> str:
    return f'<p class="muted">The first {SHOWN_ROWS} of {total} {what} are shown. {rest}</p>' if total > SHOWN_ROWS else ""


def _task_link(x: Dict[str, Any]) -> str:
    """A task about the buyer (consent, a call) leads to the buyer's page, where it is done; anything else to its invoice."""
    if x.get("buyer_level") and x.get("buyer_id"):
        label = f'{x["buyer"]} ({x["invoices"]} invoices)' if x.get("invoices", 1) > 1 else x["invoice"]
        return f'<a href="/app/buyers/{e(x["buyer_id"])}">{e(label)}</a>'
    return f'<a href="/app/invoices/{e(x["invoice_id"])}">{e(x["invoice"])}</a>'


def worklist_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    """Today's ranked list: who to chase, and why. Read-only."""
    rows = "".join(
        f'<tr><td>{x["rank"]}</td><td>{_task_link(x)}</td><td class="n">{e(rupees_sign(x['outstanding'], 0))}</td>'
        f'<td>{x["overdue_days"] if x["overdue_days"] > 0 else "-"}</td><td><b>{e(x["action"])}</b><br><span class="muted">{e("; ".join(x["why"]))}</span></td></tr>' for x in per_buyer(d["items"]))
    body = (f'<h1>Today</h1><p class="muted">{counted(d["count"], "invoice needs", "invoices need")} attention; {rupees_sign(d["attention_amount"], 0)} is waiting on you or on the next reminder run. '
            f'Ranked by what is at stake, how late it is, interest and year-end exposure; promises and disputes rank lower because you are waiting, not chasing.</p>'
            f'<div class="c"><table><tr><th>#</th><th>Invoice</th><th>Outstanding</th><th>Days late</th><th>What to do</th></tr>{rows or "<tr><td class=muted colspan=5>Nothing needs attention today. <a href=/app>See all open invoices</a>.</td></tr>"}</table></div>')
    return layout("Today", body, active="wl", csrf=csrf, seller=seller, flash=flash, err=err)


def report_page(r: Dict[str, Any], csrf: str, seller: str) -> str:
    """Board report: print it from the browser (Print, then Save as PDF)."""
    m = lambda x: e(rupees_sign(x, 0))
    h, b, ye = r["headline"], r["basis"], r["year_end"]
    ag = "".join(f'<tr><td>{e(x["label"])}</td><td>{x["invoices"]}</td><td>{m(x["outstanding"])}</td><td>{x["share_pct"]}%</td><td>{m(x["interest"])}</td></tr>' for x in r["ageing"])
    bu = "".join(f'<tr><td>{e(x["buyer"])}</td><td>{m(x["outstanding"])}</td><td>{x["share_pct"]}%</td></tr>' for x in r["top_buyers"])
    od = "".join(f'<tr><td>{e(x["invoice"])}</td><td>{m(x["outstanding"])}</td><td>{e(x["due_date"])}</td><td>{x["overdue_days"]}</td><td>{m(x["interest"]) if x["interest"] is not None else "n/a"}</td>'
                 f'<td class="muted">{e(" ".join(_flag(f) for f in x["flags"]) or "-")}</td></tr>' for x in r["top_overdue"])
    rl = ", ".join(f"{_ruling(k)}: {str(v).replace('_', ' ')}" for k, v in b["rulings_in_force"].items()) or "none recorded"
    opn = "".join(f"<li>{e(_ruling(k))}</li>" for k in b["rulings_open"]) or "<li>none</li>"
    body = (f'<p class="noprint muted">To keep a copy: use your browser\'s Print and choose Save as PDF.</p><h1>Receivables report: {e(r["company"])}</h1><p class="muted">As of {e(r["as_of"])}</p>'
            f'<div class="c"><h2>Summary</h2><dl><dt>Outstanding</dt><dd><b>{m(h["outstanding"])}</b> across {counted(h["invoices"], "invoice")} from {counted(h["buyers"], "buyer")}</dd>'
            f'<dt>Overdue</dt><dd>{m(h["overdue"])} ({counted(h["overdue_invoices"], "invoice")})</dd><dt>Interest accrued</dt><dd>{m(h["interest_accrued"])} (statutory, covered invoices only)</dd>'
            f'<dt>Days sales outstanding</dt><dd>{e(str(h["dso_90_days"]) + " days" if h["dso_90_days"] is not None else "not enough sales in the last 90 days")}</dd>'
            f'<dt>Open data checks</dt><dd>{h["data_checks_open"]}</dd></dl></div>'
            f'<div class="c"><h2>Ageing</h2><table><tr><th>Bucket</th><th>Invoices</th><th>Outstanding</th><th>Share</th><th>Interest</th></tr>{ag}</table></div>'
            f'<div class="c"><h2>Largest balances</h2><table><tr><th>Buyer</th><th>Outstanding</th><th>Share</th></tr>{bu}</table></div>'
            f'<div class="c"><h2>Overdue invoices needing attention</h2><table><tr><th>Invoice</th><th>Outstanding</th><th>Due</th><th>Days late</th><th>Interest</th><th>Flags</th></tr>'
            f'{od or "<tr><td class=muted>None.</td></tr>"}</table></div>'
            f'<div class="c"><h2>Year-end position ({e(ye["year_end"])})</h2><p>Past the payment limit now: {m(ye["totals"]["PAST_LIMIT"])}. Will pass it by year-end: {m(ye["totals"]["CROSSES_BY_YEAR_END"])}. '
            f'Within the limit: {m(ye["totals"]["WITHIN_LIMIT"])}.</p><p class="muted">{e(ye["note"])}</p></div>'
            f'<div class="c"><h2>How the numbers were reached</h2><p>Rule set {e(b["rule_set"])}, engine {e(b["engine"])}. Bank-rate table: {b["rate_rows"]} rows, '
            f'{"all confirmed against RBI" if b["rates_confirmed"] else "not all rows confirmed against RBI yet"}, checked through {e(b["rates_verified_through"] or "unknown")}. '
            f'Reviewer rulings in force: {e(rl)}.</p><p>Legal questions still open. The engine keeps its default for these and flags the result.</p><ul>{opn}</ul>'
            f'<p class="muted">Each invoice page has a calculation certificate that can be recomputed on any computer. Interest figures are computed, not demanded; confirm with an adviser before relying on them.</p></div>')
    return layout("Receivables report", body, active="rep", csrf=csrf, seller=seller)


def start_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    rows = "".join(
        f'<tr><td>{_badge("Done", "ok") if s["done"] else (_badge("Next", "warn") if s["key"] == d["next"] else _badge("To do"))}</td><td><b>{e(s["title"])}</b>{"" if s["required"] else " <span class=muted>(optional)</span>"}<br>'
        f'<span class="muted">{e(s["detail"])}</span></td><td>{"Done" if s["done"] else "<a href='" + e(s["link"]) + "'>" + e(s["link_text"]) + "</a>"}</td></tr>' for s in d["steps"])
    head = "You are set up." if d["complete"] else f'{d["required_done"]} of {d["required_total"]} essential steps done.'
    return layout("Getting started", f'<h1>Getting started</h1><p>{head} <span class="muted">{d["percent"]}% of all steps.</span></p><div class="c"><table>{rows}</table></div>', active="dash", csrf=csrf, seller=seller, flash=flash, err=err)


def users_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    roles = "".join(f'<option value="{r}">{r}</option>' for r in d["roles"])
    rows = "".join(
        f'<tr><td>{e(x["name"])}<br><span class="muted">{e(x["email"])}</span></td><td>{e(x["role"])}</td><td>{"active" if x["active"] else "disabled"}</td><td class="muted">{e(ist_stamp(x["last_login"]) or "never")}</td>'
        f'<td><form method="post" action="/app/users/{e(x["id"])}/update" class="row">{_csrf(csrf)}<select name="role" aria-label="role"><option value="">role</option>{roles}</select>'
        f'<select name="active" aria-label="status"><option value="">status</option><option value="yes">activate</option><option value="no">disable</option></select>'
        f'<label for="np-{e(x["id"])}">New password</label><input id="np-{e(x["id"])}" name="password" type="password" autocomplete="new-password" minlength="{PASSWORD_MIN}"><button class="alt" type="submit">Update password</button></form>'
        f'<form method="post" action="/app/users/{e(x["id"])}/digest" class="row">{_csrf(csrf)}<input type="hidden" name="on" value="{"no" if x["id"] in d.get("digest_people", ()) else "yes"}">'
        f'<span class="muted">Daily digest to {e(x["email"])}: <b>{"on" if x["id"] in d.get("digest_people", ()) else "off"}</b></span><button class="alt" type="submit">{"Turn off" if x["id"] in d.get("digest_people", ()) else "Turn on"}</button></form></td></tr>' for x in d["users"])
    remove_access = '<button class="alt red" type="submit">Remove access</button>'
    body = (f'<h1>Team</h1><p class="muted">Owner: everything. Manager: everything except people and the business profile; approves held reminders. Accountant: payments, bank matches, adjustments and evidence. Viewer: read only. '
            f'Signing in with the company key still works and counts as owner.</p><div class="c"><table><tr><th>Person</th><th>Role</th><th>Status</th><th>Last sign-in</th><th>Change</th></tr>{rows or "<tr><td colspan=5 class=muted>No users yet: everyone signs in with the company key.</td></tr>"}</table></div>'
            f'<div class="c"><h2>Add a person</h2><form method="post" action="/app/users">{_csrf(csrf)}<div class="row"><div><label for="un">Name</label><input id="un" name="name" required></div>'
            f'<div><label for="ue">Email</label><input id="ue" name="email" type="email" autocomplete="off" required></div><div><label for="ur">Role</label><select id="ur" name="role">{roles.replace('value="viewer"', 'value="viewer" selected')}</select></div>'
            f'<div><label for="up">Password (10+ characters)</label><input id="up" name="password" type="password" autocomplete="new-password" minlength="{PASSWORD_MIN}" required></div><button type="submit">Add person</button></div></form></div>'
            f'<div class="c"><h2>Advisers (accountants who act for several businesses)</h2><p class="muted">An adviser signs in once and sees every business that gave them access. They get the role you choose here, never owner, and you can remove them at any moment.</p>'
            f'<table>{"".join(f"<tr><td>{e(g[chr(110)+chr(97)+chr(109)+chr(101)])}<br><span class=muted>{e(g[chr(101)+chr(109)+chr(97)+chr(105)+chr(108)])}</span></td><td>{e(g[chr(114)+chr(111)+chr(108)+chr(101)])}</td><td><form method=post action=/app/advisers/{e(g[chr(97)+chr(100)+chr(118)+chr(105)+chr(115)+chr(101)+chr(114)+chr(95)+chr(105)+chr(100)])}/revoke class=row>{_csrf(csrf)}{remove_access}</form></td></tr>" for g in d.get("grants", [])) or "<tr><td class=muted>No advisers have access.</td></tr>"}</table>'
            f'<form method="post" action="/app/advisers/grant"><div class="row">{_csrf(csrf)}<div><label for="ge">Adviser email</label><input id="ge" name="email" type="email" autocomplete="off" required></div>'
            f'<div><label for="gr">Role</label><select id="gr" name="role">{"".join(f"<option{' selected' if r == 'viewer' else ''}>{r}</option>" for r in d.get("grant_roles", ()))}</select></div><button class="alt" type="submit">Give access</button></div></form></div>'
            f'<p class="muted"><a href="/app/audit.csv">Download the audit log (CSV)</a></p>')
    return layout("Team", body, active="usr", csrf=csrf, seller=seller, flash=flash, err=err)


def contacts_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    """Bulk mobile numbers and emails for buyers from a pasted CSV; preview first, nothing changes until Apply. Never opts a buyer in."""
    p = d.get("plan")
    res = ""
    wrong = f'<div class="fe" role="alert" id="ct_err">{e(p["error"])}</div>' if p and p["error"] else ""
    if p and not p["error"]:
        c = p["counts"]
        head = ", ".join(f"{n} {k}" for k, n in sorted(c.items())) or "nothing to do"
        done = f'<p class="flash" role="status"><b>Applied: {d["updated"]} buyer(s) updated.</b></p>' if d.get("updated") is not None else ""
        rows = "".join(f'<tr><td>{r["row"]}</td><td>{e(r["name"])}</td><td>{e(r["status"])}</td><td class="muted">{e(r["reason"] or ", ".join(f"{k} will change" for k in r["changes"]))}</td></tr>' for r in p["rows"][:500])
        res = (f'<div class="c">{done}<h2>Preview</h2><p class="muted">{e(head)}.{" Only the first 2,000 rows were read." if p.get("truncated") else ""}</p>'
               f'<table><tr><th>Row</th><th>Buyer</th><th>Result</th><th>Note</th></tr>{rows}</table></div>')
    body = (f'<h1>Buyer contacts</h1><p class="muted">Paste a CSV with a buyer column and a mobile or email column (first row = headings). Names must match the buyers DueClock already has. '
            f'Numbers and emails already on file stay unless you tick overwrite. This does not give anyone consent to be messaged: record that separately on each buyer.</p>'
            f'<div class="c"><form method="post" action="/app/contacts">{_csrf(csrf)}<label for="ct">CSV</label><textarea id="ct" name="text" rows="8" required{' aria-invalid="true" aria-describedby="ct_err"' if wrong else ""}>{e(d.get("text", ""))}</textarea>{wrong}'
            f'<label><input type="checkbox" name="overwrite" value="yes"{" checked" if d.get("overwrite") else ""}> Replace numbers and emails already on file</label>'
            f'<div class="row"><button type="submit" name="action" value="preview" class="alt">Preview</button><button type="submit" name="action" value="apply">Apply the changes shown</button></div></form></div>{res}')
    return layout("Buyer contacts", body, active="set", csrf=csrf, seller=seller, flash=flash, err=err)


def approvals_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    pend = "".join(
        f'<tr><td>{e(x["summary"])}<br><span class="muted">asked {e(ist_stamp(x["requested_at"]))} by {e(x["requested_by"])}</span></td><td>'
        f'<form method="post" action="/app/approvals/{e(x["id"])}/decide" class="row">{_csrf(csrf)}<button name="decision" value="approve" type="submit">Approve reminder</button> '
        f'<button class="alt" name="decision" value="reject" type="submit">Reject reminder</button></form></td></tr>' for x in d["pending"])
    recent = "".join(f'<tr><td>{e(x["summary"])}</td><td>{e(x["status"])} by {e(x["decided_by"] or "")}</td></tr>' for x in d["recent"])
    switch = (f'<form method="post" action="/app/settings/approvals" class="row">{_csrf(csrf)}<input type="hidden" name="on" value="{"no" if d["required"] else "yes"}">'
              f'<button class="alt" type="submit">{"Turn off approval" if d["required"] else "Require approval for firm reminders"}</button></form>')
    body = (f'<h1>Approvals</h1><p>Firm reminders (the 10-day and 30-day overdue steps) are {"held until a manager or owner approves them" if d["required"] else "sent automatically"}. {switch}</p>'
            f'<div class="c"><h2>Waiting for a decision</h2><table>{pend or "<tr><td class=muted>No reminders are waiting for approval.</td></tr>"}</table></div>'
            f'<div class="c"><h2>Recent decisions</h2><table>{recent or "<tr><td class=muted>None yet.</td></tr>"}</table></div>')
    return layout("Approvals", body, active="apr", csrf=csrf, seller=seller, flash=flash, err=err)


def privacy_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    rows = ""
    for r in d["open"]:
        late = ist_date(r["due_at"]) < ist_date(datetime.now(timezone.utc).isoformat())
        rows += (f'<tr><td><b>{e(r["kind"])}</b> from {e(r["buyer_name"] or "")}<br><span class="muted">{e(ist_date(r["created_at"]))}; answer by {e(ist_date(r["due_at"]))}{" (OVERDUE)" if late else ""}{(" · " + e(r["note"])) if r.get("note") else ""}</span><br><span class="muted">{("Confirmed by a code sent to the buyer's phone ending " + e(r["verified_last4"])) if r.get("verified_last4") else "Not confirmed by phone code: check who is asking before releasing or erasing data."}</span></td><td>'
                 f'<a href="/app/privacy/{e(r["id"])}/export">Download their data</a>'
                 + (f'<form method="post" action="/app/privacy/{e(r["id"])}/erase" class="row">{_csrf(csrf)}<label for="er-{e(r["id"])}">Type ERASE to confirm</label><input id="er-{e(r["id"])}" required pattern="ERASE" autocomplete="off"><button class="alt red" type="submit">Erase personal details</button></form>' if r["kind"] == "erasure" else "")
                 + f'<form method="post" action="/app/privacy/{e(r["id"])}/close" class="row">{_csrf(csrf)}<div><label for="oc-{e(r["id"])}">What you did</label><input id="oc-{e(r["id"])}" name="outcome"></div> '
                   f'<button class="alt" name="status" value="done" type="submit">Mark done</button></form>'
                   f'<form method="post" action="/app/privacy/{e(r["id"])}/close" class="row">{_csrf(csrf)}<div><label for="dc-{e(r["id"])}">Why you cannot do it</label><input id="dc-{e(r["id"])}" name="outcome" required></div><input type="hidden" name="status" value="rejected"><button class="alt red" type="submit">Decline request</button></form></td></tr>')
    closed = "".join(f'<tr><td>{e(r["kind"])} from {e(r["buyer_name"] or "")}</td><td>{e(r["status"])} by {e(r["handled_by"] or "")}<br><span class="muted">{e((r["outcome"] or "")[:200])}</span></td></tr>' for r in d["closed"])
    body = (f'<h1>Privacy requests</h1><p class="muted">Buyers can ask, from their own page, to see, correct or erase their details, or stop reminders (that one is applied at once). You have 30 days. '
            f'Erasing keeps what the law requires you to keep (invoice records, payments, evidence, the audit log) and says so in the outcome.</p>'
            f'<div class="c"><h2>Open</h2><table>{rows or "<tr><td class=muted>No open requests.</td></tr>"}</table></div>'
            f'<div class="c"><h2>Recently closed</h2><table>{closed or "<tr><td class=muted>None yet.</td></tr>"}</table>'
            f'<p><a href="/app/privacy/register.csv">Download the full register (CSV)</a> <span class="muted">every request, its deadline and whether it was answered in time</span></p></div>')
    return layout("Privacy", body, active="prv", csrf=csrf, seller=seller, flash=flash, err=err)


def clients_page(rows: list, adviser: Dict[str, Any], csrf: str, note: str = "") -> str:
    """The adviser's list of businesses with the numbers that tell them where to look first."""
    m = lambda x: e(rupees_sign(x, 0))
    body_rows = "".join(
        f'<tr><td><input type="checkbox" name="tenant" value="{e(r["tenant_id"])}" form="bulk" aria-label="Select {e(r["name"], quote=True)}"{"" if r["role"] == "manager" else " disabled"}></td><td><b>{e(r["name"])}</b><br><span class="muted">{e(r["role"])}{"" if r["setup_done"] else " · setup not finished"}{" · reminders paused" if r.get("paused") else ""}</span></td><td>{m(r["outstanding"])}</td>'
        f'<td>{m(r["overdue"])} ({r["overdue_count"]})</td><td>{r["data_checks"]}</td><td>{r["approvals"]}</td><td class="muted">{e((r["last_sync"] or "never")[:16])}{" (stale)" if r["stale"] else ""}</td>'
        f'<td><form method="post" action="/app/clients/{e(r["tenant_id"])}/open" class="row"><input type="hidden" name="csrf" value="{e(csrf)}"><button type="submit">Open client</button></form></td></tr>' for r in rows)
    tot = sum(r["overdue"] for r in rows)
    body = (f'<h1>Your clients</h1><p class="muted">{len(rows)} business(es) have given you access. Total overdue across them: <b>{m(tot)}</b>. Open one to work in it with the role it gave you; everything you do there is recorded under your name.</p>'
            f'<p><a href="/app/clients.csv">Download this list as a spreadsheet (CSV)</a> · <a href="/app/clients/invoices.csv">All overdue invoices of all clients (CSV)</a></p>{("<div class=\"flash\" role=\"status\">" + e(note) + "</div>") if note else ""}<div class="c"><table><tr><th>Select</th><th>Business</th><th>Outstanding</th><th>Overdue</th><th>Data checks</th><th>Approvals waiting</th><th>Last Tally sync</th><th></th></tr>'
            f'{body_rows or "<tr><td class=muted colspan=8>No business has given you access yet.</td></tr>"}</table></div>'
            f'<div class="c"><h2>For the ticked clients</h2><p class="muted">Only for clients where you are a manager. This sends nothing: it only pauses or resumes reminders, and each client sees it in its audit log under your name.</p>'
            f'<form id="bulk" method="post" action="/app/clients/bulk" class="row"><input type="hidden" name="csrf" value="{e(csrf)}"><label for="ba">Action</label><select id="ba" name="action"><option value="pause">Pause reminders</option><option value="resume">Resume reminders</option></select>'
            f'<label><input type="checkbox" name="confirm" value="yes"> I have ticked the right clients</label><button type="submit">Apply to clients</button></form></div>')
    out = layout("Clients", body)
    return out.replace("</header>", "</header>", 1).replace('<main>', f'<main><form method="post" action="/app/logout" class="tr"><input type="hidden" name="csrf" value="{e(csrf)}"><button class="alt" type="submit">Sign out ({e(adviser["name"])})</button></form>', 1)


def ask_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    """Plain-language questions about receivables, answered from fixed read-only queries with the invoices listed."""
    r = d["result"]
    res = ""
    if r:
        rows = "".join(f'<tr><td><a href="/app/invoices/{e(x["invoice_id"])}">{e(x["invoice"])}</a></td><td>{e(x["buyer"])}</td><td class="n">{e(rupees_sign(x['outstanding']))}</td><td class="n">{x["overdue_days"]}</td></tr>' for x in r["rows"])
        more = f'<p class="muted">Showing 50 of {r["row_count"]}.</p>' if r["row_count"] > 50 else ""
        res = (f'<div class="c" role="status"><p><b>{e(r["answer"])}</b></p>' + (f'<p class="muted">Read as: {e(r["interpreted_as"])}</p>' if r.get("interpreted_as") else "")
               + (f'<table><thead><tr><th>Invoice</th><th>Buyer</th><th class="n">Outstanding</th><th class="n">Days overdue</th></tr></thead><tbody>{rows}</tbody></table>{more}' if rows else "") + "</div>")
    ex = "".join(f'<li><a href="/app/ask?q={e(x.replace(" ", "+").replace("?", "%3F"))}">{e(x)}</a></li>' for x in d["examples"])
    body = (f'<h1>Ask about your receivables</h1><div class="c"><form method="get" action="/app/ask" class="row"><input type="hidden" name="prev" value="{e((r or {}).get("interpreted_as") or d["q"], quote=True)}"><div><label for="q">Your question</label><input id="q" name="q" maxlength="300" value="{e(d["q"])}" size="50"></div>'
            f'<button type="submit">Ask question</button></form><p class="muted">Answers come from fixed read-only queries on your own invoices, never guessed; every answer lists the invoices behind it.</p></div>{res}<div class="c"><h2>Try</h2><ul>{ex}</ul></div>')
    return layout("Ask", body, active="ask", csrf=csrf, seller=seller, flash=flash, err=err)


def notice_page(invoice_id: str, view: Dict[str, Any], out: Dict[str, Any], edited: Any, problems: Any, csrf: str, seller: str) -> str:
    """Draft notice for one invoice: choose, read, edit, check, download. Never sends."""
    from .notices import KINDS, TONES
    iid = e(invoice_id)
    kinds = "".join(f'<option value="{k}"{" selected" if k == out["kind"] else ""}>{e(t)}</option>' for k, t in KINDS.items())
    tones = "".join(f'<option value="{t}"{" selected" if t == out["tone"] else ""}>{e(t)}</option>' for t in TONES[out["kind"]])
    pick = (f'<form method="get" action="/app/invoices/{iid}/notice" class="row"><div><label for="nk">Kind</label><select id="nk" name="kind">{kinds}</select></div>'
            f'<div><label for="nt">Tone</label><select id="nt" name="tone">{tones}</select></div><button class="alt" type="submit">Show draft</button></form>')
    if out["blocked"]:
        body = f'<div class="c warn" role="alert">{e(out["blocked"])}</div>'
    else:
        text = edited if edited is not None else out["text"]
        miss = f'<p class="muted">Fill in before use: {e(", ".join(out["missing"]))}.</p>' if out["missing"] else ""
        res = ""
        if problems is not None:
            res = ('<div class="c ok" role="status">Your text passes the safety checks.</div>' if not problems else
                   '<div class="c warn" role="alert"><b>Not ready:</b><ul>' + "".join(f'<li>{e(p["text"])} <span class="muted">{e(p["excerpt"])}</span></li>' for p in problems) + "</ul></div>")
        body = (f'{res}<div class="c"><p class="muted">Status: <b>{e(out["status"])}</b>{"" if out["status"] == "approved" else " (not reviewed by a lawyer)"}. Reference {e(out["sha256"][:12])}: the same invoice and date give the same text.</p>{miss}'
                f'<form method="post" action="/app/invoices/{iid}/notice?kind={e(out["kind"])}&amp;tone={e(out["tone"])}">{_csrf(csrf)}<label for="nx">Text (edit if you need to)</label>'
                f'<textarea id="nx" name="text" rows="22">{e(text)}</textarea><div class="row"><button type="submit">Check my text</button><button class="alt" name="download" value="1" type="submit">Download as text</button><button class="alt" name="download" value="pdf" type="submit">Download as PDF</button></div></form>'
                f'<p class="muted">DueClock does not send this. Print or download it, read it, and send it yourself. Checks stop threats, pressure, amounts, dates or laws that did not come from the invoice.</p></div>')
    return layout("Draft notice", f'<p><a href="/app/invoices/{iid}">&larr; Invoice</a></p><h1>Draft notice for {e(view["buyer_name"])}, invoice {e(view["invoice_number"])}</h1>{pick}{body}', active="dash", csrf=csrf, seller=seller)


def treds_page(d: Dict[str, Any], csrf: str, seller: str, flash: str = "", err: str = "") -> str:
    """Which open invoices look ready for a TReDS platform, and why the others are not."""
    ready = [r for r in d["rows"] if r["eligible"]]
    rows = "".join(f'<tr><td><a href="/app/invoices/{e(r["id"])}">{e(r["invoice_number"])}</a></td><td>{e(r["buyer"])}</td><td class="n">{e(rupees_sign(r['outstanding']))}</td>'
                   f'<td>{"<b>Ready</b>" if r["eligible"] else "<ul>" + "".join(f"<li>{e(x)}</li>" for x in r["reasons"]) + "</ul>"}</td></tr>' for r in sorted(d["rows"], key=lambda r: not r["eligible"])[:SHOWN_ROWS])          # the ones that can be offered come first
    body = (f'<h1>TReDS preparation</h1><div class="c"><p>{len(ready)} of {len(d["rows"])} open invoices look ready to offer on a TReDS financing platform. '
            f'<a href="/app/treds.zip">Download the package (zip)</a></p><p class="muted">Not verified against any platform: each one has its own format and onboarding. DueClock cannot know whether your buyer is registered or will accept the invoice. '
            f'This is not financial advice.</p></div><div class="c"><table><thead><tr><th>Invoice</th><th>Buyer</th><th class="n">Outstanding</th><th>Ready?</th></tr></thead><tbody>{rows or "<tr><td colspan=4 class=muted>No open invoices.</td></tr>"}</tbody></table>{_cut(len(d["rows"]), "invoices", "The package download covers all of them.")}</div>')
    return layout("TReDS", body, active="treds", csrf=csrf, seller=seller, flash=flash, err=err)
