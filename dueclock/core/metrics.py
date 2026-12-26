"""Metrics, SLOs and alert rules (F-049). A small in-process registry rendered in the Prometheus text format, plus the SLO evaluation that decides what is
alert-worthy. Labels are route templates and status classes only (never a customer, invoice or person), so nothing personal leaves the process and the
number of series stays bounded. One process's view by default; with DUECLOCK_METRICS_MULTIPROC=1 each process (web workers and the scheduler worker) publishes a snapshot file
and a scrape returns the combined view (see ``publish`` and ``aggregate``).
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional, Tuple

BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)
HELP = {
    "dueclock_http_requests_total": ("counter", "HTTP requests by route template and status class."),
    "dueclock_http_request_seconds": ("histogram", "HTTP request duration in seconds by route template."),
    "dueclock_reminder_runs_total": ("counter", "Reminder runs by result (ok or error)."),
    "dueclock_reminders_total": ("counter", "Reminders by outcome (sent, failed)."),
    "dueclock_scheduler_last_run_timestamp": ("gauge", "Unix time of the last scheduler run."),
    "dueclock_scheduler_interval_seconds": ("gauge", "Configured scheduler interval."),
    "dueclock_webhook_failures_total": ("counter", "Webhook deliveries that failed."),
    "dueclock_webhook_pending": ("gauge", "Webhook deliveries still waiting after an hour, all customers."),
    "dueclock_reminders_failed_24h": ("gauge", "Reminders that failed to send in the last 24 hours, all customers."),
    "dueclock_exports_total": ("counter", "File downloads (CSV, zip, PDF) by route template."),
    "dueclock_sessions_expired_total": ("counter", "Requests that arrived with an expired or idle owner session."),
    "dueclock_refused_amounts_total": ("counter", "Amounts refused as impossible or unreadable, by source (sync, api, bank, owner)."),
    "dueclock_refused_requests_total": ("counter", "Requests refused before reaching a route, by reason (public_rate, body_size, rate_limit)."),
    "dueclock_failed_signins_total": ("counter", "Owner sign-ins with an access key that was not recognised."),
    "dueclock_webhook_blocked_total": ("counter", "Webhook deliveries refused by the address check."),
}
Key = Tuple[str, Tuple[Tuple[str, str], ...]]


def _k(name: str, labels: Dict[str, str]) -> Key:
    return name, tuple(sorted(labels.items()))


class Registry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.counters: Dict[Key, float] = {}
            self.gauges: Dict[Key, float] = {}
            self.hist: Dict[Key, List[float]] = {}          # cumulative bucket counts per bound, then [-2]=sum, [-1]=count
            self.marks: Dict[str, List[Tuple[float, float]]] = {}     # per counter: (time, total) at each evaluation, for the one-hour windows
            self.started = time.time()                      # before this plus an hour, every count is within the window

    def inc(self, name: str, labels: Optional[Dict[str, str]] = None, v: float = 1.0) -> None:
        with self._lock:
            k = _k(name, labels or {})
            self.counters[k] = self.counters.get(k, 0.0) + v

    def set(self, name: str, v: float, labels: Optional[Dict[str, str]] = None) -> None:
        with self._lock:
            self.gauges[_k(name, labels or {})] = float(v)

    def observe(self, name: str, v: float, labels: Optional[Dict[str, str]] = None) -> None:
        with self._lock:
            h = self.hist.setdefault(_k(name, labels or {}), [0.0] * (len(BUCKETS) + 2))
            for i, b in enumerate(BUCKETS):
                if v <= b:
                    h[i] += 1
            h[-2] += v
            h[-1] += 1

    def counter_sum(self, name: str, **match: str) -> float:
        with self._lock:
            return sum(v for (n, lab), v in self.counters.items() if n == name and all(dict(lab).get(a) == b for a, b in match.items()))

    def gauge(self, name: str) -> Optional[float]:
        with self._lock:
            return next((v for (n, _), v in self.gauges.items() if n == name), None)

    def latency_quantile(self, q: float, name: str = "dueclock_http_request_seconds") -> Optional[float]:
        """Upper bound of the bucket holding the q-th quantile over all routes (None with no data); above the last bucket it is infinity."""
        with self._lock:
            hs = [h for (n, _), h in self.hist.items() if n == name]
            total = sum(h[-1] for h in hs)
            if not total:
                return None
            for i, b in enumerate(BUCKETS):
                if sum(h[i] for h in hs) >= q * total:
                    return b
            return float("inf")

    def render(self) -> str:
        def lab(l: Tuple[Tuple[str, str], ...], extra: str = "") -> str:
            parts = [f'{a}="{str(b).replace(chr(92), "").replace(chr(34), "")}"' for a, b in l] + ([extra] if extra else [])
            return "{" + ",".join(parts) + "}" if parts else ""
        out: List[str] = []
        with self._lock:
            names = sorted({n for n, _ in list(self.counters) + list(self.gauges) + list(self.hist)})
            for n in names:
                kind, text = HELP.get(n, ("untyped", n))
                out += [f"# HELP {n} {text}", f"# TYPE {n} {kind}"]
                for (m, l), v in sorted(self.counters.items()):
                    if m == n:
                        out.append(f"{n}{lab(l)} {v:g}")
                for (m, l), v in sorted(self.gauges.items()):
                    if m == n:
                        out.append(f"{n}{lab(l)} {v:g}")
                for (m, l), h in sorted(self.hist.items()):
                    if m == n:
                        out += [f'{n}_bucket{lab(l, "le=" + chr(34) + format(b, "g") + chr(34))} {h[i]:g}' for i, b in enumerate(BUCKETS)]
                        out += [f'{n}_bucket{lab(l, "le=" + chr(34) + "+Inf" + chr(34))} {h[-1]:g}', f"{n}_sum{lab(l)} {h[-2]:g}", f"{n}_count{lab(l)} {h[-1]:g}"]
        return "\n".join(out) + "\n"


    def dump(self) -> Dict[str, Any]:
        with self._lock:
            def enc(d: Dict[Key, Any]) -> List[List[Any]]:
                return [[n, [list(p) for p in lab], v] for (n, lab), v in d.items()]
            return {"counters": enc(self.counters), "gauges": enc(self.gauges), "hist": enc(self.hist)}

    def absorb(self, d: Dict[str, Any], counters: bool = True, gauges: bool = True) -> None:
        """Add another process's dump: counters and histograms are summed; a gauge keeps the worse (see GAUGE_MERGE) of the values seen."""
        with self._lock:
            def key(n: str, lab: List[List[str]]) -> Key:
                return n, tuple((a, b) for a, b in lab)
            if counters:
                for n, lab, v in d.get("counters", []):
                    k = key(n, lab)
                    self.counters[k] = self.counters.get(k, 0.0) + float(v)
                for n, lab, h in d.get("hist", []):
                    k = key(n, lab)
                    cur = self.hist.setdefault(k, [0.0] * len(h))
                    for i, x in enumerate(h[:len(cur)]):
                        cur[i] += x
            if gauges:
                for n, lab, v in d.get("gauges", []):
                    k = key(n, lab)
                    f = GAUGE_MERGE.get(n, max)
                    self.gauges[k] = f(self.gauges[k], float(v)) if k in self.gauges else float(v)


GAUGE_MERGE = {"dueclock_backup_drill_ok": min}          # every other gauge in the table is "higher is worse or newer": keep the maximum
LIVE_S, KEEP_S = 180, 86400                              # a gauge counts while its process is alive (published in the last 3 minutes); a dead process's counters stay for a day


def publish(reg: "Registry", folder: str, role: str, pid: int, now: Optional[float] = None) -> None:
    """Write this process's snapshot (atomic replace). Only metric names, route templates and numbers: nothing personal."""
    import json
    import os
    import time as _t
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{role}-{pid}.json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"at": now if now is not None else _t.time(), **reg.dump()}, f)
    os.replace(path + ".tmp", path)
    stamp = now if now is not None else _t.time()
    for name in os.listdir(folder):                                   # forget processes that have been silent for longer than their counters are kept
        full = os.path.join(folder, name)
        try:
            if name.endswith(".json") and name != os.path.basename(path) and stamp - os.path.getmtime(full) > KEEP_S + 3600:
                os.remove(full)
        except OSError:
            pass


def aggregate(own: "Registry", folder: str, role: str, pid: int, now: Optional[float] = None) -> "Registry":
    """This process's live registry plus every other process's published snapshot (counters from files up to a day old, gauges only from live ones)."""
    import json
    import os
    import time as _t
    now = now if now is not None else _t.time()
    out = Registry()
    out.absorb(own.dump())
    me = f"{role}-{pid}.json"
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for name in names:
        if not name.endswith(".json") or name == me:
            continue
        try:
            with open(os.path.join(folder, name), "r", encoding="utf-8") as f:
                d = json.load(f)
            age = now - float(d["at"])
        except (OSError, ValueError, KeyError):
            continue
        if age <= KEEP_S:
            out.absorb(d, counters=True, gauges=age <= LIVE_S)
    return out


REGISTRY = Registry()

# ---- SLOs: what "healthy" means, in one place (alert_rules_yaml renders the same numbers for Prometheus)
SLO = {"availability_min_requests": 20, "max_5xx_ratio": 0.01, "p95_seconds": 1.0, "scheduler_stale_factor": 3.0, "max_reminder_error_ratio": 0.2, "backup_stale_factor": 2.0, "max_webhook_backlog": 50, "max_failed_reminders_24h": 25, "max_refused_amounts": 50, "max_failed_signins": 20}


def evaluate(reg: Registry, now: float) -> List[Dict[str, str]]:
    """The alerts that are firing right now. Pure over the registry and the clock, so a fault drill can test it."""
    alerts: List[Dict[str, str]] = []
    total = reg.counter_sum("dueclock_http_requests_total")
    bad = reg.counter_sum("dueclock_http_requests_total", status="5xx")
    if total >= SLO["availability_min_requests"] and bad / total > SLO["max_5xx_ratio"]:
        alerts.append({"name": "HighErrorRate", "severity": "page", "detail": f"{bad:g} of {total:g} requests failed with a server error ({bad / total:.1%}; limit {SLO['max_5xx_ratio']:.0%})"})
    p95 = reg.latency_quantile(0.95)
    if p95 is not None and total >= SLO["availability_min_requests"] and p95 > SLO["p95_seconds"]:
        alerts.append({"name": "SlowRequests", "severity": "ticket", "detail": f"95th percentile latency is above {SLO['p95_seconds']:g}s"})
    last, every = reg.gauge("dueclock_scheduler_last_run_timestamp"), reg.gauge("dueclock_scheduler_interval_seconds")
    if last is not None and every and now - last > SLO["scheduler_stale_factor"] * every:
        alerts.append({"name": "SchedulerStalled", "severity": "page", "detail": f"no reminder run for {int((now - last) // 60)} minutes (interval {int(every // 60)})"})
    runs = reg.counter_sum("dueclock_reminder_runs_total")
    if runs >= 3 and reg.counter_sum("dueclock_reminder_runs_total", result="error") / runs > SLO["max_reminder_error_ratio"]:
        alerts.append({"name": "ReminderRunsFailing", "severity": "page", "detail": "more than a fifth of reminder runs ended in an error"})
    blast, bevery = reg.gauge("dueclock_backup_last_success_timestamp"), reg.gauge("dueclock_backup_interval_seconds")
    if bevery and (blast is None or now - blast > SLO["backup_stale_factor"] * bevery):
        alerts.append({"name": "BackupStale", "severity": "page", "detail": "no successful encrypted backup" + (f" for {int((now - blast) // 3600)} hours" if blast else " yet") + f" (interval {int(bevery // 3600)} h)"})
    if reg.gauge("dueclock_backup_drill_ok") == 0:
        alerts.append({"name": "RestoreDrillFailing", "severity": "page", "detail": "the last restore rehearsal failed: the newest backup could not be restored and checked"})
    if (reg.gauge("dueclock_webhook_pending") or 0) > SLO["max_webhook_backlog"]:
        alerts.append({"name": "WebhookBacklog", "severity": "ticket", "detail": f"more than {SLO['max_webhook_backlog']} webhook deliveries have waited over an hour"})
    if (reg.gauge("dueclock_reminders_failed_24h") or 0) > SLO["max_failed_reminders_24h"]:
        alerts.append({"name": "ReminderSendsFailing", "severity": "page", "detail": f"more than {SLO['max_failed_reminders_24h']} reminders failed to send in 24 hours (provider or credentials?)"})
    if _last_hour(reg.counter_sum("dueclock_refused_amounts_total"), now) > SLO["max_refused_amounts"]:
        alerts.append({"name": "RefusedAmountSpike", "severity": "ticket", "detail": f"more than {SLO['max_refused_amounts']} amounts were refused within an hour (a broken export, a wrong column, or probing)"})
    if _last_hour(reg.counter_sum("dueclock_failed_signins_total"), now, "signins") > SLO["max_failed_signins"]:
        alerts.append({"name": "FailedSigninSpike", "severity": "ticket", "detail": f"more than {SLO['max_failed_signins']} sign-ins failed within an hour (someone guessing access keys?)"})
    return alerts


def _last_hour(total: float, now: float, name: str = "amounts") -> float:
    """Growth of a counter over the past hour, measured between evaluations (scrapes). A process younger than an hour counts from zero."""
    with REGISTRY._lock:                                   # two scrapes at once must not both drop the oldest mark
        marks = REGISTRY.marks.setdefault(name, [])
        marks.append((now, total))
        while len(marks) > 1 and marks[1][0] <= now - 3600:
            marks.pop(0)
        if marks[0][0] <= now - 3600:
            return total - marks[0][1]
        return total - (0.0 if now - REGISTRY.started < 3600 else marks[0][1])     # an old process first checked now: its history is not "the last hour"


def alert_rules_yaml() -> str:
    """The same SLOs as Prometheus alert rules, for hosts that run Prometheus. Generated; deploy/alerts.yml must match (tested)."""
    return f"""# Generated from dueclock/core/metrics.py: edit the SLO table there, then run python3 scripts/make_docs.py
groups:
  - name: dueclock
    rules:
      - alert: HighErrorRate
        expr: sum(rate(dueclock_http_requests_total{{status="5xx"}}[10m])) / sum(rate(dueclock_http_requests_total[10m])) > {SLO['max_5xx_ratio']}
        for: 10m
        labels: {{severity: page}}
        annotations: {{summary: "More than {SLO['max_5xx_ratio']:.0%} of requests are failing"}}
      - alert: SlowRequests
        expr: histogram_quantile(0.95, sum(rate(dueclock_http_request_seconds_bucket[10m])) by (le)) > {SLO['p95_seconds']:g}
        for: 15m
        labels: {{severity: ticket}}
        annotations: {{summary: "95th percentile latency above {SLO['p95_seconds']:g}s"}}
      - alert: SchedulerStalled
        expr: time() - dueclock_scheduler_last_run_timestamp > {SLO['scheduler_stale_factor']:g} * dueclock_scheduler_interval_seconds
        for: 5m
        labels: {{severity: page}}
        annotations: {{summary: "Reminder scheduler has not run"}}
      - alert: ReminderRunsFailing
        expr: sum(increase(dueclock_reminder_runs_total{{result="error"}}[1h])) / sum(increase(dueclock_reminder_runs_total[1h])) > {SLO['max_reminder_error_ratio']}
        for: 5m
        labels: {{severity: page}}
        annotations: {{summary: "Reminder runs are failing"}}
      - alert: BackupStale
        expr: dueclock_backup_interval_seconds > 0 and time() - dueclock_backup_last_success_timestamp > {SLO['backup_stale_factor']:g} * dueclock_backup_interval_seconds
        for: 5m
        labels: {{severity: page}}
        annotations: {{summary: "No successful encrypted backup within twice the schedule"}}
      - alert: RestoreDrillFailing
        expr: dueclock_backup_drill_ok == 0
        for: 5m
        labels: {{severity: page}}
        annotations: {{summary: "The last restore rehearsal failed"}}
      - alert: WebhookBacklog
        expr: dueclock_webhook_pending > {SLO['max_webhook_backlog']}
        for: 15m
        labels: {{severity: ticket}}
        annotations: {{summary: "Webhook deliveries are piling up"}}
      - alert: ReminderSendsFailing
        expr: dueclock_reminders_failed_24h > {SLO['max_failed_reminders_24h']}
        for: 15m
        labels: {{severity: page}}
        annotations: {{summary: "Many reminders failed to send in 24 hours"}}
      - alert: RefusedAmountSpike
        expr: sum(increase(dueclock_refused_amounts_total[1h])) > {SLO['max_refused_amounts']}
        for: 5m
        labels: {{severity: ticket}}
        annotations: {{summary: "Many amounts are being refused"}}
      - alert: FailedSigninSpike
        expr: sum(increase(dueclock_failed_signins_total[1h])) > {SLO['max_failed_signins']}
        for: 5m
        labels: {{severity: ticket}}
        annotations: {{summary: "Many sign-ins are failing"}}
"""
