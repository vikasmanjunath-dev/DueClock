"""Daily collection worklist (F-030): which invoices deserve a person's attention today, in order, with a one-line reason each.

Rules, not a model (a prediction model is F-029). Priority = what is at stake x how late it is, plus interest accruing each day and
year-end exposure, then scaled by what is blocking progress: a broken promise is urgent, a pending promise or an open dispute is not
(waiting or resolving, not chasing). Every item lists the parts of its score so the owner can see why it ranks where it does.
"""
from __future__ import annotations
from .buyer_page import fmt_date
from .money import counted, rupees_sign

from typing import Any, Dict, Sequence


def _step_name(dec: Dict[str, Any]) -> str:
    """The reminder as people know it, not its internal code."""
    from .owner_pages import STEP_NAMES
    step = str(dec.get("step"))
    return STEP_NAMES.get(step.split(":")[0], step)


def _score(it: Dict[str, Any]) -> Dict[str, Any]:
    out, od = it["outstanding"], it["overdue_days"]
    base = out * (1 + min(od, 120) / 30.0)
    interest_pts = 30.0 * it["daily_interest"]
    ye_pts = 0.5 * out if it.get("year_end_risk") else 0.0
    reasons = [f"{rupees_sign(out, 0)} outstanding" + (f", {od} days overdue" if od > 0 else ", not yet due")]
    if it["daily_interest"] >= 1:
        reasons.append(f"interest growing about {rupees_sign(it['daily_interest'], 0)} a day")
    if ye_pts:
        reasons.append("will be past the payment limit on 31 March")
    if it.get("pattern"):
        reasons.append(it["pattern"])
    if it.get("promise_note"):
        reasons.append(it["promise_note"])
    today, promised = it["today"], it.get("promised_date")
    last, again, buyer_level = it.get("last_contact"), it.get("call_again"), False
    if last:
        reasons.append(f"last {last['kind']} on {fmt_date(last['on'])}: {last['outcome']}")
    dec = it.get("decision") or {}
    if it["status"] == "DISPUTED":
        dd = it.get("dispute_days")
        nf = it.get("dispute_files") or 0
        files = f"; the buyer added {nf} file(s): read them" if nf else ""
        action, mult = (f"Resolve the dispute (open {dd} days): reminders are on hold{files}" if dd is not None and dd >= 7 else f"Resolve the dispute: reminders are on hold{files}"), (1.0 if (dd or 0) >= 21 else 0.8 if (dd or 0) >= 7 else 0.6)
    elif promised and promised < today:
        action, mult = f"Promise for {promised.isoformat()} was not kept: call the buyer", 1.5
    elif promised and promised >= today:
        action, mult = f"Wait: the buyer promised to pay on {promised.isoformat()}", 0.15
    elif again and again <= today:
        action, mult, buyer_level = f"Call the buyer: you planned to on {fmt_date(again)}", 1.6, True
    elif again:
        action, mult, buyer_level = f"Wait: you plan to call again on {fmt_date(again)}", 0.2, True
    elif not it["covered"] and od > 0:
        action, mult = "Follow up (not on the statutory clock)", 0.3
    elif od > 0 and not it["opted_in"]:
        action, mult = CONSENT_ACTION, 0.9
    elif dec.get("action") == "send":
        action, mult = f'The "{_step_name(dec)}" reminder goes out on the next run', 1.0
    elif dec.get("action") == "wait":
        action, mult = f'The "{_step_name(dec)}" reminder is queued ({str(dec.get("reason")).replace("_", " ").lower()})', 0.8
    elif od > 0:
        action, mult = "Call the buyer: every reminder has been sent", 1.2
    elif ye_pts:
        action, mult = "Heading past the payment limit by 31 March: ask for payment before then", 0.7
    elif it["days_remaining"] <= 3:
        action, mult = f"Due in {counted(it['days_remaining'], 'day')}: the heads-up goes out automatically", 0.3
    else:
        return {}
    raw = base + interest_pts + ye_pts
    return {"invoice": it["invoice"], "invoice_id": it["invoice_id"], "buyer_id": it.get("buyer_id"), "buyer": it["buyer"], "outstanding": out, "overdue_days": od, "action": action,
            "score": round(raw * mult, 1), "blocked": action.startswith(("Wait", "Resolve")), "buyer_level": buyer_level or action == CONSENT_ACTION, "why": reasons, "year_end_risk": bool(ye_pts)}


CONSENT_ACTION = "Record the buyer's consent so reminders can start, or call"


def per_buyer(items: Sequence[Dict[str, Any]]) -> list:
    """For people reading the list: asking a buyer for consent is one task however many invoices wait on it. Merges those lines under the highest-ranked one
    (the API keeps one item per invoice)."""
    out, asked = [], {}
    for x in items:
        if not x.get("buyer_level"):
            out.append(dict(x, invoices=1))
            continue
        g = asked.get((x["buyer"], x["action"]))
        if g is None:
            asked[(x["buyer"], x["action"])] = g = dict(x, invoices=1)
            out.append(g)
            continue
        g["invoices"] += 1
        g["outstanding"] = round(g["outstanding"] + x["outstanding"], 2)
        g["overdue_days"] = max(g["overdue_days"], x["overdue_days"])
        g["why"] = [f"{rupees_sign(g['outstanding'], 0)} outstanding across {g['invoices']} invoices", f"oldest {g['overdue_days']} days overdue"] + [r for r in g["why"] if r.startswith("last ")]
    for n, x in enumerate(out, 1):
        x["rank"] = n
    return out


def build(items: Sequence[Dict[str, Any]], limit: int = 15) -> Dict[str, Any]:
    ranked = [s for s in (_score(i) for i in items) if s]
    ranked.sort(key=lambda s: (s["blocked"], -s["score"], -s["outstanding"], s["invoice"]))        # actionable first; waiting and disputes after
    for n, s in enumerate(ranked, 1):
        s["rank"] = n
    return {"count": len(ranked), "items": ranked[:max(1, limit)], "attention_amount": round(sum(s["outstanding"] for s in ranked if not s["action"].startswith("Wait")), 2)}
