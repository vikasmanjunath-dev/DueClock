"""Send-time optimiser (F-022): send each buyer's reminder when that buyer actually reads messages, and measure whether that helps.

Learning: for a buyer with enough past messages, the hour (IST, inside the 9:00 to 19:00 sending window) with the best 'read within 2 hours' rate,
if it beats the buyer's overall rate by a clear margin. Too little data means no preference: the fixed schedule is used.
Measuring: when the tenant switches it on, half the buyers (by a stable hash) follow their learned hour and half keep the fixed schedule, so the
effect shows up as a difference between two groups rather than as a before-and-after guess. ``compare`` reports both groups and says when there
is not enough data to conclude anything.
"""
from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence

WINDOW = (9, 19)
MIN_EVENTS = 6
MIN_PER_HOUR = 2
READ_WITHIN_MIN = 120
MARGIN = 0.15
IST = timedelta(hours=5, minutes=30)


def in_treatment(buyer_id: str) -> bool:
    return int(hashlib.sha256(("sendtime|" + buyer_id).encode()).hexdigest()[:8], 16) % 2 == 0


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _local_hour(sent_at: str) -> int:
    return (_parse(sent_at) + IST).hour


def _latency_min(e: Dict[str, Any]) -> Optional[float]:
    if not e.get("read_at") or not e.get("sent_at"):
        return None
    return max(0.0, (_parse(e["read_at"]) - _parse(e["sent_at"])).total_seconds() / 60.0)


def learn(events: Sequence[Dict[str, Any]]) -> Optional[int]:
    """events: sent_at, read_at (or None) for one buyer's WhatsApp messages. Returns the preferred local hour, or None."""
    ev = [e for e in events if e.get("sent_at")]
    if len(ev) < MIN_EVENTS:
        return None
    hit = lambda e: (_latency_min(e) is not None and _latency_min(e) <= READ_WITHIN_MIN)
    overall = sum(hit(e) for e in ev) / len(ev)
    by: Dict[int, List[bool]] = {}
    for e in ev:
        h = _local_hour(e["sent_at"])
        if WINDOW[0] <= h < WINDOW[1]:
            by.setdefault(h, []).append(hit(e))
    best, best_rate = None, -1.0
    for h in sorted(by):
        if len(by[h]) >= MIN_PER_HOUR:
            rate = sum(by[h]) / len(by[h])
            if rate > best_rate:
                best, best_rate = h, rate
    return best if best is not None and best_rate - overall >= MARGIN else None


def within_window(local_hour: int, preferred: int) -> bool:
    return preferred - 1 <= local_hour <= preferred + 1


def compare(events: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """events: buyer_id, sent_at, read_at. Treatment = buyers who follow their learned hour; control = the rest."""
    groups = {"optimised": [], "fixed": []}
    for e in events:
        if e.get("sent_at"):
            groups["optimised" if in_treatment(e["buyer_id"]) else "fixed"].append(e)

    def stat(es):
        lat = sorted(l for l in (_latency_min(e) for e in es) if l is not None)
        n = len(es)
        read24 = sum(1 for e in es if (_latency_min(e) is not None and _latency_min(e) <= 1440))
        return {"messages": n, "read_within_24h": read24, "rate": round(read24 / n, 3) if n else None, "median_minutes_to_read": round(lat[len(lat) // 2], 1) if lat else None}
    a, b = stat(groups["optimised"]), stat(groups["fixed"])
    out = {"optimised": a, "fixed": b, "conclusion": "not enough messages in both groups yet (at least 40 each) to say whether it helps"}
    if a["messages"] >= 40 and b["messages"] >= 40:
        p1, p2, n1, n2 = a["rate"], b["rate"], a["messages"], b["messages"]
        p = (a["read_within_24h"] + b["read_within_24h"]) / (n1 + n2)
        se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2)) or 1e-9
        z = (p1 - p2) / se
        out["z"] = round(z, 2)
        out["conclusion"] = ("optimised timing reads more often" if z > 1.96 else "optimised timing reads less often" if z < -1.96 else "no clear difference yet") + f" (difference {round((p1 - p2) * 100, 1)} points, z={round(z, 2)})"
    return out
