"""Receivables analytics (F-032) and the year-end planner (F-033). Pure functions over invoice views (api.invoice_view) and engine results.

Ageing is by days past the due date; DSO is outstanding divided by invoices raised in the window, scaled to the window; the league table ranks
buyers by overdue amount. The year-end planner shows which open invoices will sit past the 15/45-day limit on 31 March, the date the buyer's
Section 43B(h) position is judged: useful leverage in a collection call. Whether payment after year-end but before the return date cures it is
an open reviewer question (Q3), so the planner reports the position and never promises an outcome.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Sequence

from .clock import evaluate, financial_year_end
from .rates import RateTable

BUCKETS = (("not_due", "Not yet due", None, 0), ("d1_30", "1 to 30 days overdue", 1, 30), ("d31_60", "31 to 60 days", 31, 60), ("d61_90", "61 to 90 days", 61, 90), ("d90p", "Over 90 days", 91, None))


def _bucket(overdue: int) -> str:
    for key, _, lo, hi in BUCKETS:
        if overdue <= 0 and key == "not_due":
            return key
        if lo is not None and overdue >= lo and (hi is None or overdue <= hi):
            return key
    return "not_due"


def ageing(views: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    acc = {k: {"key": k, "label": lbl, "invoices": 0, "outstanding": 0.0, "interest": 0.0} for k, lbl, _, _ in BUCKETS}
    for v in views:
        if v["outstanding"] <= 0:
            continue
        b = acc[_bucket(v["clock"]["overdue_days"])]
        b["invoices"] += 1
        b["outstanding"] = round(b["outstanding"] + v["outstanding"], 2)
        b["interest"] = round(b["interest"] + (v["clock"]["interest"] if v["clock"]["covered"] else 0.0), 2)
    total = sum(b["outstanding"] for b in acc.values())
    return [{**b, "share_pct": round(100 * b["outstanding"] / total, 1) if total else 0.0} for b in acc.values()]


def dso(views: Sequence[Dict[str, Any]], as_of: date, window_days: int = 90) -> Optional[float]:
    since = (as_of - timedelta(days=window_days)).isoformat()
    sales = sum(v["amount"] for v in views if since < v["invoice_date"] <= as_of.isoformat())
    out = sum(v["outstanding"] for v in views if v["outstanding"] > 0)
    return round(out / sales * window_days, 1) if sales > 0 else None


def concentration(views: Sequence[Dict[str, Any]], top: int = 5) -> Dict[str, Any]:
    by: Dict[str, float] = defaultdict(float)
    for v in views:
        if v["outstanding"] > 0:
            by[v["buyer_name"]] += v["outstanding"]
    total = sum(by.values())
    ranked = sorted(by.items(), key=lambda kv: -kv[1])
    return {"total": round(total, 2), "buyers": len(by), "top": [{"buyer": b, "outstanding": round(a, 2), "share_pct": round(100 * a / total, 1)} for b, a in ranked[:top]],
            "hhi": round(sum((a / total) ** 2 for a in by.values()) * 10000) if total else 0}


def league(views: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by: Dict[str, Dict[str, Any]] = {}
    for v in views:
        if v["outstanding"] <= 0:
            continue
        r = by.setdefault(v["buyer_name"], {"buyer": v["buyer_name"], "invoices": 0, "outstanding": 0.0, "overdue": 0.0, "max_overdue_days": 0, "interest": 0.0, "_w": 0.0})
        od = v["clock"]["overdue_days"]
        r["invoices"] += 1
        r["outstanding"] = round(r["outstanding"] + v["outstanding"], 2)
        if od > 0:
            r["overdue"] = round(r["overdue"] + v["outstanding"], 2)
            r["_w"] += od * v["outstanding"]
        r["max_overdue_days"] = max(r["max_overdue_days"], od)
        r["interest"] = round(r["interest"] + (v["clock"]["interest"] if v["clock"]["covered"] else 0.0), 2)
    out = []
    for r in by.values():
        r["avg_overdue_days"] = round(r.pop("_w") / r["overdue"], 1) if r["overdue"] else 0.0
        out.append(r)
    return sorted(out, key=lambda r: (-r["overdue"], -r["outstanding"]))


def year_end_plan(items: Sequence[Dict[str, Any]], as_of: date, rates: RateTable) -> Dict[str, Any]:
    """items: {label, buyer, facts: InvoiceFacts, supplier: SupplierFacts}. Position of each open invoice on the coming 31 March."""
    fye = financial_year_end(as_of)
    rows: List[Dict[str, Any]] = []
    for it in items:
        if it["facts"].outstanding <= 0:
            continue
        today = evaluate(it["facts"], it["supplier"], as_of, rates)
        end = evaluate(it["facts"], it["supplier"], fye, rates)
        if not today.covered:
            status = "NOT_COVERED"
        elif today.is_overdue:
            status = "PAST_LIMIT"
        elif end.is_overdue:
            status = "CROSSES_BY_YEAR_END"
        else:
            status = "WITHIN_LIMIT"
        rows.append({"invoice": it["label"], "buyer": it["buyer"], "outstanding": today.outstanding, "due_date": today.due_date.isoformat(), "days_to_due": today.days_remaining,
                     "status": status, "flags": today.review_flags, "at_risk": today.outstanding if status in ("PAST_LIMIT", "CROSSES_BY_YEAR_END") else 0.0})
    by_buyer: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        if r["at_risk"] > 0:
            b = by_buyer.setdefault(r["buyer"], {"buyer": r["buyer"], "at_risk": 0.0, "invoices": 0, "earliest_due": r["due_date"]})
            b["at_risk"] = round(b["at_risk"] + r["at_risk"], 2)
            b["invoices"] += 1
            b["earliest_due"] = min(b["earliest_due"], r["due_date"])
    last_fye = date(fye.year - 1, 3, 31)
    carried: List[Dict[str, Any]] = []
    for it in items:                                   # beyond the limit and unpaid on the last 31 March, paid (in part) since: the deduction moves to the year of payment
        f = it["facts"]
        if f.invoice_date > last_fye or not f.adjustments:
            continue
        then = evaluate(f, it["supplier"], last_fye, rates)
        original = f.original_amount if f.original_amount is not None else f.outstanding + sum(a.amount for a in f.adjustments)
        unpaid_then = max(0.0, original - sum(a.amount for a in f.adjustments if a.on <= last_fye))
        since = [a for a in f.adjustments if a.on > last_fye and a.kind != "credit_note"]           # a credit note reduces the debt; it does not pay it
        paid = round(min(unpaid_then, sum(a.amount for a in since)), 2)
        if then.covered and then.due_date < last_fye and paid > 0:
            carried.append({"invoice": it["label"], "buyer": it["buyer"], "paid_after_year_end": paid, "due_date": then.due_date.isoformat(), "date_approximate": any(a.approximate for a in since)})
    return {"paid_late_since_last_year_end": carried, "last_year_end": last_fye.isoformat(), "as_of": as_of.isoformat(), "year_end": fye.isoformat(), "days_to_year_end": (fye - as_of).days, "invoices": rows,
            "totals": {k: round(sum(r["outstanding"] for r in rows if r["status"] == k), 2) for k in ("PAST_LIMIT", "CROSSES_BY_YEAR_END", "WITHIN_LIMIT", "NOT_COVERED")},
            "buyers_at_risk": sorted(by_buyer.values(), key=lambda b: -b["at_risk"]),
            "note": "Position on 31 March against the payment limit. A reviewer has not yet ruled whether paying after year-end, before the return date, helps the buyer (Q3). This is information for a collection call, not advice."}
