"""Dispute lifecycle (F-025): how a dispute ended, and how long one has been open. A dispute holds reminders, so an unattended one silently stops collection;
the timers make it visible in the worklist and the digest. Outcomes are the seller's own record; DueClock decides nothing about who is right."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

OUTCOMES = {
    "paid": "The buyer paid after the dispute",
    "credit_note": "Settled by a credit note: record it as an adjustment so interest follows it",
    "part_settled": "Settled for a lower amount: record the part payment or credit note as an adjustment",
    "withdrawn": "The buyer withdrew the dispute",
    "not_valid": "Reviewed and not accepted: the invoice stands as issued",
    "other": "Other (say what in the note)",
}
AMBER_DAYS, RED_DAYS = 7, 21


def opened_at(events: Sequence[Dict[str, Any]]) -> Optional[str]:
    """The time of the latest 'dispute' event that no later 'dispute_resolved' event closed."""
    last_open, last_close = None, ""
    for e in events:
        if e["kind"] == "dispute":
            last_open = e["at"] if last_open is None or e["at"] > last_open else last_open
        elif e["kind"] == "dispute_resolved" and e["at"] > last_close:
            last_close = e["at"]
    return last_open if last_open and last_open > last_close else None


def age_days(events: Sequence[Dict[str, Any]], now: datetime) -> Optional[int]:
    at = opened_at(events)
    if not at:
        return None
    t = datetime.fromisoformat(at)
    return max(0, (now.replace(tzinfo=None) - t.replace(tzinfo=None)).days)


def level(days: Optional[int]) -> str:
    return "" if days is None else "red" if days >= RED_DAYS else "amber" if days >= AMBER_DAYS else "new"


REPLY_MAX = 300


def resolution_payload(outcome: Optional[str], note: str, reply: str = "") -> Dict[str, Any]:
    """``note`` stays with the supplier. ``reply`` is written for the buyer and shown on their page."""
    if outcome is not None and outcome not in OUTCOMES:
        raise ValueError("outcome must be one of " + ", ".join(OUTCOMES))
    out: Dict[str, Any] = {"outcome": outcome, "note": (note or "")[:300]} if outcome else {}
    if (reply or "").strip():
        out["reply"] = reply.strip()[:REPLY_MAX]
    return out


def label(payload: Dict[str, Any]) -> str:
    o = payload.get("outcome")
    return "Dispute marked resolved" + (f": {OUTCOMES[o].split(':')[0]}" if o in OUTCOMES else "") + (f" ({payload['note']})" if payload.get("note") else "") + (f'. Told the buyer: {payload["reply"]}' if payload.get("reply") else "")


def summary(histories: List[Sequence[Dict[str, Any]]]) -> Dict[str, int]:
    """Counts of resolved disputes by outcome, over any set of invoices' event lists."""
    out: Dict[str, int] = {}
    for ev in histories:
        for e in ev:
            if e["kind"] == "dispute_resolved":
                k = (e.get("payload") or {}).get("outcome") or "unrecorded"
                out[k] = out.get(k, 0) + 1
    return out


def stats(events: Sequence[Dict[str, Any]], now: datetime) -> Dict[str, Any]:
    """Outcome statistics over every dispute ever raised (events: invoice_id, kind, payload, at; oldest first). Counts and days only: nothing is inferred about who was right."""
    by_inv: Dict[str, List[Dict[str, Any]]] = {}
    for e in events:
        by_inv.setdefault(e["invoice_id"], []).append(e)
    raised, outcomes, reasons, days, open_ages = 0, {}, {}, [], []
    naive = now.replace(tzinfo=None)
    for evs in by_inv.values():
        started = None
        for e in sorted(evs, key=lambda x: x["at"]):
            if e["kind"] == "dispute":
                if started is None:
                    raised += 1
                    started = e["at"]
                    r = (e.get("payload") or {}).get("reason") or "unrecorded"
                    reasons[r] = reasons.get(r, 0) + 1
            elif started is not None:
                days.append(max(0, (datetime.fromisoformat(e["at"]).replace(tzinfo=None) - datetime.fromisoformat(started).replace(tzinfo=None)).days))
                k = (e.get("payload") or {}).get("outcome") or "unrecorded"
                outcomes[k] = outcomes.get(k, 0) + 1
                started = None
        if started is not None:
            open_ages.append(max(0, (naive - datetime.fromisoformat(started).replace(tzinfo=None)).days))
    days.sort()
    med = None if not days else (days[len(days) // 2] if len(days) % 2 else round((days[len(days) // 2 - 1] + days[len(days) // 2]) / 2, 1))
    return {"raised": raised, "resolved": len(days), "open": len(open_ages), "open_oldest_days": max(open_ages) if open_ages else None,
            "median_days_to_resolve": med, "by_outcome": dict(sorted(outcomes.items())), "by_reason": dict(sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0])))}
