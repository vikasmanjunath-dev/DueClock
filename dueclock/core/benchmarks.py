"""Sector benchmarks (F-061): how a business compares with others in the same industry, without exposing any of them.

Rules that make it safe, each tested: only businesses that switched sharing on are counted; a group is published only when at least K businesses are in it
(so no figure describes fewer than K, and nobody can be singled out); only medians and quartiles are released, never an individual's value, a name or an id;
a business that shares sees the group it belongs to. Against differencing (comparing two releases to isolate one business that joined or left): the number of
businesses is shown only in bands of 5; in monthly release mode (the production default) figures are frozen for the calendar month, and a group's figures are
kept from the previous release unless its membership moved by at least 2 (or three months passed), so one business joining or leaving changes nothing visible.
Numbers come from the current state of each business's invoices; they describe collections, not credit.
"""
from __future__ import annotations

import json
import os
import statistics
import time
from typing import Any, Dict, List, Optional

K = 10
METRICS = {"dso_days": "Average days to collect (last 90 days)", "overdue_share_pct": "Share of outstanding that is overdue (%)", "avg_overdue_days": "Average days overdue (weighted by amount)"}


def business_metrics(views: List[Dict[str, Any]], dso: Optional[float]) -> Optional[Dict[str, float]]:
    """One business's numbers, or None when there is too little to say (no open invoices)."""
    open_ = [v for v in views if v["outstanding"] > 0]
    if not open_:
        return None
    total = sum(v["outstanding"] for v in open_)
    od = [v for v in open_ if v["clock"]["overdue_days"] > 0]
    odsum = sum(v["outstanding"] for v in od)
    return {"dso_days": float(dso) if dso is not None else float("nan"), "overdue_share_pct": round(100 * odsum / total, 1),
            "avg_overdue_days": round(sum(v["outstanding"] * v["clock"]["overdue_days"] for v in od) / odsum, 1) if odsum else 0.0}


def _q(vals: List[float], p: float) -> float:
    vals = sorted(vals)
    i = (len(vals) - 1) * p
    lo, hi = int(i), min(int(i) + 1, len(vals) - 1)
    return round(vals[lo] + (vals[hi] - vals[lo]) * (i - lo), 1)


def aggregate(samples: List[Dict[str, Any]], k: int = K) -> Dict[str, Any]:
    """samples: [{'group': pack id, 'metrics': {...}}] from sharing businesses only. Returns published groups and the groups held back."""
    by: Dict[str, List[Dict[str, float]]] = {}
    for s in samples:
        if s.get("metrics"):
            by.setdefault(s["group"], []).append(s["metrics"])
    published, held = {}, []
    for g, ms in sorted(by.items()):
        if len(ms) < k:
            held.append({"group": g, "reason": f"fewer than {k} businesses share in this group"})        # the count itself is not released below k
            continue
        stats = {}
        for key in METRICS:
            vals = [m[key] for m in ms if m[key] == m[key]]                      # drop NaN (no DSO yet)
            if len(vals) >= k:
                stats[key] = {"p25": _q(vals, 0.25), "median": _q(vals, 0.5), "p75": _q(vals, 0.75)}
        published[g] = {"businesses": len(ms), "stats": stats}
    return {"k": k, "published": published, "held_back": held}


_cache: Dict[str, Any] = {"at": 0.0, "data": None}
HOLD_MONTHS = 3


def band(n: int, k: int = K) -> int:
    """The count shown to anyone: rounded down to a multiple of 5 and never below k."""
    return max(k, n // 5 * 5)


def _months(a: str, b: str) -> int:
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


def period_of(t: float) -> str:
    return time.strftime("%Y-%m", time.gmtime(t))


def stabilise(fresh: Dict[str, Any], prev: Optional[Dict[str, Any]], period: str) -> Dict[str, Any]:
    """Returns {'period', 'k', 'held_back', 'groups': {g: {'n', 'since', 'stats'}}}: each group keeps its previous release unless membership moved by 2 or more or HOLD_MONTHS passed."""
    old = (prev or {}).get("groups", {})
    groups = {}
    for g, pub in fresh["published"].items():
        p = old.get(g)
        if p and abs(pub["businesses"] - p["n"]) <= 1 and _months(p["since"], period) < HOLD_MONTHS:
            groups[g] = p
        else:
            groups[g] = {"n": pub["businesses"], "since": period, "stats": pub["stats"]}
    return {"period": period, "k": fresh["k"], "held_back": fresh["held_back"], "groups": groups}


def public(rel: Dict[str, Any]) -> Dict[str, Any]:
    """What may leave the server: the banded count and the quartiles."""
    return {"k": rel["k"], "published": {g: {"businesses": band(v["n"], rel["k"]), "stats": v["stats"]} for g, v in rel["groups"].items()}, "held_back": rel["held_back"]}


def release_mode(env: Any = None) -> str:
    env = os.environ if env is None else env
    return env.get("DUECLOCK_BENCH_RELEASE") or ("monthly" if env.get("DUECLOCK_ENV", "").lower() == "production" else "live")


def collect(control: Any, metrics_for: Any, now: Optional[float] = None, ttl: float = 3600.0, state_path: Optional[str] = None) -> Dict[str, Any]:
    """Walk the businesses that share and aggregate. ``metrics_for(store)`` returns one business's metrics. Cached for an hour: this opens every sharing business."""
    t = now if now is not None else time.time()
    if _cache["data"] is not None and t - _cache["at"] < ttl:
        return _cache["data"]
    prev: Optional[Dict[str, Any]] = None
    if state_path:                                                            # monthly release: the stored release stands for the whole calendar month
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                prev = json.load(f)
        except (OSError, ValueError):
            prev = None
        if prev and prev.get("period") == period_of(t):
            data = public(prev)
            _cache.update(at=t, data=data)
            return data
    samples = []
    for tn in control.list_tenants():
        if not tn["active"]:
            continue
        store = control.store_for(control.context_by_id(tn["id"]))
        if store.get_setting("benchmark_share") != "1" or not store.get_setting("industry_pack"):
            continue
        samples.append({"group": store.get_setting("industry_pack"), "metrics": metrics_for(store)})
    data = aggregate(samples)
    if state_path:
        rel = stabilise(data, prev, period_of(t))
        tmp = state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rel, f)
        os.replace(tmp, state_path)
        data = public(rel)
    else:
        data = {**data, "published": {g: {**v, "businesses": band(v["businesses"], data["k"])} for g, v in data["published"].items()}}
    _cache.update(at=t, data=data)
    return data


def compare(own: Optional[Dict[str, float]], group: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Own value against the group's quartiles; empty when either is missing."""
    if not own or not group:
        return []
    out = []
    for key, label in METRICS.items():
        st = group["stats"].get(key)
        if st and own.get(key) == own.get(key):
            out.append({"metric": label, "yours": own[key], **st, "position": "better than most" if own[key] < st["p25"] else ("worse than most" if own[key] > st["p75"] else "in the middle")})
    return out
