"""WhatsApp owner bot (F-054): the owner controls DueClock from their own phone.

Safety design: a phone is bound to one business only by a one-time pairing code the owner creates while signed in (15 minutes, stored hashed); messages from any
other number are ignored silently. Reading is immediate. Anything that changes records (marking a payment, deciding an approval) is read back and needs an
explicit YES within 10 minutes. Reminders can be paused or resumed at once (reversible). Replies are plain text inside WhatsApp's 24-hour reply window.
Voice notes, Hindi and Kannada are not handled yet.
"""
from __future__ import annotations
from .money import rs

import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

from .questions import answer as ask_answer

PAIR_TTL_MIN, PENDING_TTL_MIN = 15, 10
HELP = ("DueClock commands:\n• today: who to chase first\n• digest\n• approvals, then approve 1 / reject 1\n• paid INV/12 5000: record a payment\n"
        "• pause / resume: reminders\n• or ask: who owes me over 45 days? how much does Zenith owe?\nChanges ask you to reply YES.")


@dataclass
class BotCtx:
    today: date
    now: datetime
    question_items: Callable[..., Any]
    worklist: Callable[..., Any]
    digest: Callable[..., Any]
    add_adjustment: Callable[..., Any]


def code_hash(code: str, phone: str) -> str:
    """The code only works from the phone it was made for: the phone is part of what is hashed."""
    return hashlib.sha256(f"pair|{code.strip().upper()}|{phone}".encode()).hexdigest()


def new_pair_code() -> str:
    return "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))


def _rs(x: float) -> str:
    return rs(x, 0)


def _rows(rows: List[Dict[str, Any]], n: int = 5) -> str:
    return "\n".join(f"• {r['invoice']} {r['buyer']} {_rs(r['outstanding'])}" + (f" ({r['overdue_days']}d overdue)" if r.get("overdue_days", 0) > 0 else "") for r in rows[:n])


def _pending_get(store: Any, now: datetime) -> Optional[Dict[str, Any]]:
    raw = store.get_setting("bot_pending")
    if not raw:
        return None
    p = json.loads(raw)
    return p if p["expires"] > now.isoformat(timespec="seconds") else None


def _pending_set(store: Any, now: datetime, kind: str, payload: Dict[str, Any], summary: str) -> str:
    store.set_setting("bot_pending", json.dumps({"kind": kind, "payload": payload, "summary": summary, "expires": (now + timedelta(minutes=PENDING_TTL_MIN)).isoformat(timespec="seconds")}))
    return f"{summary}\nReply YES to confirm, or NO to cancel (valid {PENDING_TTL_MIN} minutes)."


def handle(store: Any, text: str, ctx: BotCtx, actor: str = "owner (WhatsApp)") -> str:
    t = " ".join((text or "").split())[:300]
    low = t.lower()
    if not t or low in ("help", "hi", "hello", "menu", "?"):
        return HELP
    pend = _pending_get(store, ctx.now)
    if low in ("yes", "y", "confirm", "ok"):
        if not pend:
            return "Nothing is waiting for confirmation."
        store.set_setting("bot_pending", "")
        return _execute(store, pend, ctx, actor)
    if low in ("no", "n", "cancel"):
        store.set_setting("bot_pending", "")
        return "Cancelled." if pend else "Nothing is waiting for confirmation."
    if low in ("pause", "pause reminders", "stop reminders"):
        store.set_setting("reminders_paused", "1")
        store.audit(actor, "settings.reminders_paused", "on")
        return "Reminders are paused for all buyers. Send RESUME to switch them back on."
    if low in ("resume", "resume reminders", "start reminders"):
        store.set_setting("reminders_paused", "0")
        store.audit(actor, "settings.reminders_paused", "off")
        return "Reminders are on again."
    if low in ("today", "chase", "worklist", "who to chase"):
        w = ctx.worklist(store, ctx.today, 5)
        return "Chase first:\n" + "\n".join(f"{i['rank']}. {i['invoice']} {_rs(i['outstanding'])}: {i['action']}" for i in w["items"]) if w["items"] else "Nothing to chase today."
    if low == "digest":
        return ctx.digest(store, ctx.today)["text"][:1500]
    if low == "approvals":
        ap = store.list_approvals("pending")
        return ("Waiting for you:\n" + "\n".join(f"{i}. {a['summary']}" for i, a in enumerate(ap[:9], 1)) + "\nReply approve 1 or reject 1.") if ap else "No approvals waiting."
    m = re.fullmatch(r"(approve|reject)\s+(\d)", low)
    if m:
        ap = store.list_approvals("pending")
        i = int(m.group(2))
        if not 1 <= i <= len(ap):
            return "No approval with that number. Send APPROVALS to list them."
        return _pending_set(store, ctx.now, m.group(1), {"id": ap[i - 1]["id"]}, f"{m.group(1).capitalize()}: {ap[i - 1]['summary']}")
    m = re.match(r"(?:paid|payment)\s+(\S+)\s+(?:(?:rs\.?|inr|₹)\s*)?([\d,]+(?:\.\d{1,2})?)\s*(?:/-)?\s*$", low)
    if m:
        amount = float(m.group(2).replace(",", ""))
        items = [i for i in ctx.question_items(store, ctx.today) if i["number"].lower() == m.group(1)]
        if len(items) != 1:
            return f"I found {len(items)} open invoices numbered {m.group(1).upper()}; open DueClock to record this one."
        if not 0 < amount <= items[0]["outstanding"]:
            return f"The amount must be above 0 and at most the {_rs(items[0]['outstanding'])} outstanding."
        return _pending_set(store, ctx.now, "payment", {"invoice_id": items[0]["id"], "amount": amount}, f"Record a payment of {_rs(amount)} received today on {items[0]['number']} ({items[0]['buyer']})?")
    r = ask_answer(t, ctx.question_items(store, ctx.today))
    if r["intent"] in ("unknown", "none"):
        return "I did not understand that.\n" + HELP
    return r["answer"] + (("\n" + _rows(r["rows"])) if r["rows"] else "") + (f"\n(+{r['row_count'] - 5} more; see DueClock)" if r["row_count"] > 5 else "")


def _execute(store: Any, pend: Dict[str, Any], ctx: BotCtx, actor: str) -> str:
    k, p = pend["kind"], pend["payload"]
    if k == "payment":
        owed = next((i["outstanding"] for i in ctx.question_items(store, ctx.today) if i["id"] == p["invoice_id"]), 0)
        if p["amount"] > owed:                                             # paid or adjusted since the question was asked
            return f"Not recorded: only {_rs(owed)} is outstanding on that invoice now."
        try:
            ctx.add_adjustment(store, p["invoice_id"], "payment", ctx.today, p["amount"], "recorded by WhatsApp", actor)
        except (ValueError, LookupError) as ex:
            from .adjustments import AlreadyRecorded
            return "That payment is already recorded." if isinstance(ex, AlreadyRecorded) else "That could not be recorded; open DueClock to check the invoice."
        return f"Recorded {_rs(p['amount'])}. Interest now follows it."
    if k in ("approve", "reject"):
        return ("Done: " + k + "d.") if store.decide_approval(p["id"], k == "approve", actor) else "That approval is no longer waiting (someone else decided, or you asked for it yourself)."
    return "Nothing to do."
