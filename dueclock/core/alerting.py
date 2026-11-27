"""Alert delivery (F-049): email the operator when an SLO alert (metrics.evaluate) starts firing.

One email per alert per 6 hours while it keeps firing (the control database's lease table is the memory, so several servers do not repeat each other); when an alert
clears its memory is dropped, so a new occurrence emails at once. A failed send is retried at the next scheduler run. The message names the alert and the
numbers, never a customer. Set DUECLOCK_ALERT_EMAIL (and the email sender settings); nothing is sent without it.
"""
from __future__ import annotations

import uuid
from typing import Any, List

from .metrics import Registry, evaluate

NAMES = ("HighErrorRate", "SlowRequests", "SchedulerStalled", "ReminderRunsFailing")
WINDOW_S = 6 * 3600


def deliver(control: Any, reg: Registry, now: float, sender: Any, to: str, window_s: int = WINDOW_S) -> List[str]:
    firing = {a["name"]: a for a in evaluate(reg, now)}
    for n in NAMES:
        if n not in firing:
            control.clear_lease("alert:" + n)                          # resolved: the next occurrence is news again
    sent: List[str] = []
    for n, a in firing.items():
        if not control.acquire_lease("alert:" + n, uuid.uuid4().hex, window_s, now=now):
            continue                                                   # already told within the window
        r = sender.send_text(to=to, subject=f"[DueClock {a['severity']}] {n}", text=f"{n}: {a['detail']}\n\nSee /v1/slo and /v1/metrics on the server. This alert repeats at most every {window_s // 3600} hours while it keeps firing.",
                             template_key="alert")
        if r.ok:
            sent.append(n)
        else:
            control.clear_lease("alert:" + n)                          # not delivered: try again at the next run
    return sent
