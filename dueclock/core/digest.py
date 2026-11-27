"""Daily digest and receivables sheet (F-045). Pure text builders plus a once-a-day sender for the scheduler.

The digest is a short email to the owner: what is overdue, who to chase first, what is waiting on a person. It never contains a buyer's phone or email,
and it only goes to the supplier's own address on file, when the owner has switched it on.
"""
from __future__ import annotations

import json

import csv
import io
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence

from .channels import valid_email


def _rs(x: float) -> str:
    return f"Rs {x:,.0f}"


def _cell(v: Any) -> Any:
    return "'" + v if isinstance(v, str) and v and v[0] in "=+-@" else v          # spreadsheet formula guard


def build(company: str, today: date, worklist: Dict[str, Any], views: Sequence[Dict[str, Any]], approvals: int, data_checks: int, public_base_url: str = "", privacy_due: int = 0, dispute_ages: Sequence[int] = ()) -> Dict[str, Any]:
    open_views = [v for v in views if v["outstanding"] > 0]
    overdue = [v for v in open_views if v["clock"]["is_overdue"] and v["clock"]["covered"]]
    out_total = sum(v["outstanding"] for v in open_views)
    od_total = sum(v["outstanding"] for v in overdue)
    interest = sum(v["clock"]["interest"] for v in overdue)
    soon = [v for v in open_views if 0 <= v["clock"]["days_remaining"] <= 7 and not v["clock"]["is_overdue"]]
    lines: List[str] = [f"{company}: receivables on {today.isoformat()}", "",
                        f"Outstanding {_rs(out_total)}; overdue {_rs(od_total)} on {len(overdue)} invoice(s); interest accrued {_rs(interest)}.",
                        f"Falling due in the next 7 days: {len(soon)} invoice(s), {_rs(sum(v['outstanding'] for v in soon))}."]
    if worklist.get("items"):
        lines += ["", "Chase first:"]
        for it in worklist["items"][:5]:
            lines.append(f"{it['rank']}. {it['invoice']}: {_rs(it['outstanding'])}, {it['action']}")
    waiting = []
    if approvals:
        waiting.append(f"{approvals} reminder(s) waiting for approval")
    if data_checks:
        waiting.append(f"{data_checks} data check(s) from Tally to review")
    old = [a for a in dispute_ages if a >= 7]
    if old:
        waiting.append(f"{len(old)} dispute(s) open for a week or more (reminders are on hold for them; the oldest is {max(old)} days)")
    if privacy_due:
        waiting.append(f"{privacy_due} privacy request(s) from buyers due within 3 days or already late")
    if waiting:
        lines += ["", "Waiting on you: " + "; ".join(waiting) + "."]
    if public_base_url:
        lines += ["", f"Open DueClock: {public_base_url}/app"]
    lines += ["", "You get this once a day. Turn it off under Settings."]
    return {"subject": f"{company}: {_rs(od_total)} overdue, {len(overdue)} to chase" if overdue else f"{company}: nothing overdue", "text": "\n".join(lines),
            "totals": {"outstanding": round(out_total, 2), "overdue": round(od_total, 2), "overdue_count": len(overdue), "interest": round(interest, 2), "due_in_7_days": len(soon)}}


def receivables_csv(views: Sequence[Dict[str, Any]]) -> str:
    """One row per open invoice, for a spreadsheet. Formula-looking text is neutralised."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["buyer", "invoice", "invoice_date", "due_date", "days_overdue", "outstanding_rs", "interest_rs", "status", "statutory_rule"])
    for v in sorted(views, key=lambda x: (-x["clock"]["overdue_days"], x["buyer_name"])):
        if v["outstanding"] <= 0:
            continue
        c = v["clock"]
        w.writerow([_cell(v["buyer_name"]), _cell(v["invoice_number"]), v["invoice_date"], c["due_date"], c["overdue_days"], f"{v['outstanding']:.2f}", f"{c['interest']:.2f}", v["status"], c["coverage"]])
    return buf.getvalue()


def send_if_due(store: Any, senders: Dict[str, Any], now_local: datetime, make: Any) -> Optional[str]:
    """Send today's digest once, after 08:00 local time, if switched on and the supplier has an email on file. Returns 'sent', a reason, or None when nothing to do."""
    if store.get_setting("digest_enabled") != "1":
        return None
    today = now_local.date().isoformat()
    if store.get_setting("digest_last") == today or now_local.hour < 8:
        return None
    to = (store.get_supplier() or {}).get("email")
    sender = senders.get("email")
    if not valid_email(to) or sender is None:
        return "no email address or no email sender"
    d = make(store, now_local.date())
    res = sender.send_text(to=to, text=d["text"], subject=d["subject"], template_key="digest")
    if res.ok:
        store.set_setting("digest_last", today)             # only a delivered digest counts; a failure is retried at the next run
        store.audit("system", "digest.sent", today)
        return "sent"
    return f"send failed: {res.error}"


def people_ids(store: Any) -> set:
    try:
        return set(json.loads(store.get_setting("digest_people") or "[]"))
    except ValueError:
        return set()


def set_person(store: Any, user_id: str, on: bool) -> None:
    ids = people_ids(store)
    (ids.add if on else ids.discard)(user_id)
    store.set_setting("digest_people", json.dumps(sorted(ids)))


def send_to_people(store: Any, people: Any, senders: Dict[str, Any], now_local: datetime, make: Any) -> int:
    """The daily digest to each team member the owner switched on (their own sign-in email), once a day after 08:00, independent of the business-address switch.
    ``people``: active users (id, email, name). Returns how many were sent."""
    chosen, sender = people_ids(store), senders.get("email")
    if not chosen or sender is None or now_local.hour < 8:
        return 0
    today, sent, d = now_local.date().isoformat(), 0, None
    for p in people:
        if p["id"] not in chosen or not p.get("active", 1) or not valid_email(p.get("email")) or store.get_setting(f"digest_last_{p['id']}") == today:
            continue
        d = d or make(store, now_local.date())
        if sender.send_text(to=p["email"], text=d["text"], subject=d["subject"], template_key="digest").ok:
            store.set_setting(f"digest_last_{p['id']}", today)
            store.audit("system", "digest.sent_person", f"{p['id']} {today}")
            sent += 1
    return sent


def weekly_text(company: str, today: date, totals: Dict[str, Any], prior: Optional[Dict[str, Any]], worklist: Dict[str, Any], public_base_url: str = "") -> Dict[str, str]:
    """The Monday report: this week against the same totals a week ago. Only aggregates; nothing about any buyer's contact details."""
    lines = [f"{company}: week ending {today.isoformat()}", ""]
    if prior:
        d_out, d_od = totals["outstanding"] - prior["outstanding_paise"] / 100, totals["overdue"] - prior["overdue_paise"] / 100
        d_n, d_i = totals["overdue_count"] - prior["overdue_count"], totals["interest"] - prior["interest_paise"] / 100
        move = lambda x: ("up " if x > 0 else "down " if x < 0 else "unchanged ") + (_rs(abs(x)) if x else "")
        lines += [f"Outstanding {_rs(totals['outstanding'])}: {move(d_out).strip()} since {prior['day']}.",
                  f"Overdue {_rs(totals['overdue'])} on {totals['overdue_count']} invoice(s): {move(d_od).strip()}; {abs(d_n)} invoice(s) {'more' if d_n > 0 else 'fewer' if d_n < 0 else 'the same'} overdue.",
                  f"Interest accrued {_rs(totals['interest'])}: {move(d_i).strip()}."]
    else:
        lines += [f"Outstanding {_rs(totals['outstanding'])}; overdue {_rs(totals['overdue'])} on {totals['overdue_count']} invoice(s); interest accrued {_rs(totals['interest'])}.",
                  "This is the first weekly report, so there is nothing to compare with yet."]
    if worklist.get("items"):
        lines += ["", "Start the week with:"] + [f"{it['rank']}. {it['invoice']}: {_rs(it['outstanding'])}, {it['action']}" for it in worklist["items"][:3]]
    if public_base_url:
        lines += ["", f"Open DueClock: {public_base_url}/app"]
    lines += ["", "You get this on Mondays. Turn it off under Settings."]
    return {"subject": f"{company}: weekly receivables report", "text": "\n".join(lines)}


def snapshot_and_weekly(store: Any, senders: Dict[str, Any], now_local: datetime, make: Any, worklist_fn: Any = None, public_base_url: str = "") -> Optional[str]:
    """Every run: keep one line of totals for today (so there is a history). On Mondays after 08:00, when switched on, send the weekly report once."""
    today = now_local.date()
    have = store.snapshot_on_or_before(today.isoformat())
    d = None
    if have is None or have["day"] != today.isoformat():                       # the totals are computed once a day, not on every run
        d = make(store, today)
        store.record_snapshot(today.isoformat(), d["totals"])
    if store.get_setting("weekly_enabled") != "1" or today.weekday() != 0 or now_local.hour < 8 or store.get_setting("weekly_last") == today.isoformat():
        return None
    d = d or make(store, today)
    to, sender = (store.get_supplier() or {}).get("email"), senders.get("email")
    if not valid_email(to) or sender is None:
        return "no email address or no email sender"
    prior = store.snapshot_on_or_before((today - __import__("datetime").timedelta(days=7)).isoformat())
    if prior and prior["day"] == today.isoformat():
        prior = None
    w = weekly_text((store.get_supplier() or {}).get("business_name") or "Your business", today, d["totals"], prior, worklist_fn(store, today) if worklist_fn else {}, public_base_url)
    res = sender.send_text(to=to, text=w["text"], subject=w["subject"], template_key="weekly")
    if res.ok:
        store.set_setting("weekly_last", today.isoformat())
        store.audit("system", "weekly.sent", today.isoformat())
        return "sent"
    return f"send failed: {res.error}"
