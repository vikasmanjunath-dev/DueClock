"""Optional in-process reminder scheduler (DUECLOCK_SCHEDULER=1), so no host-specific cron job is needed.

Every ``interval`` seconds it runs the reminder engine for each active customer. Running it on several servers at once, or twice,
is safe: a reminder step is claimed by a UNIQUE database row before anything is sent, so the second runner finds it already claimed.
One customer's failure never stops the others.
"""
from __future__ import annotations

import json
import logging
import uuid
import time
import os
from datetime import datetime, timezone
import sys
import threading
from typing import Any, AsyncIterator, Callable, Dict, Optional

from .envcfg import number

log = logging.getLogger("dueclock.scheduler")


class ReminderScheduler:
    def __init__(self, control: Any, engine: Any, interval_s: int = 3600, first_delay_s: int = 60):
        self.control, self.engine = control, engine
        self.digest_fn: Optional[Callable[..., Any]] = None          # set by attach()
        self.worklist_fn: Optional[Callable[..., Any]] = None
        self.interval_s, self.first_delay_s = max(60, int(interval_s)), max(0, int(first_delay_s))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.last: Dict[str, Any] = {}
        self.holder = uuid.uuid4().hex                                    # who this server is, for the lease
        self._passing = False                                              # a pass is running right now
        self.workers = number("DUECLOCK_SCHEDULER_WORKERS")

    def _run_tenant(self, t: Dict[str, Any]) -> Dict[str, int]:
        out = {"sent": 0, "failed": 0, "errors": 0, "webhook_stuck": 0, "failed_24h": 0}
        if self._stop.is_set():                                            # asked to stop (SIGTERM): the customer in hand is finished, no new one is started (B-048)
            return out
        if self._passing and hasattr(self.control, "acquire_lease") and not self.control.acquire_lease("scheduler", self.holder, max(self.interval_s * 2, 300)):
            return out                                                     # another server took over during a long pass: leave the rest to it
        try:
            store = self.control.store_for(self.control.context_by_id(t["id"]))
            res = self.engine.run(store)
            try:
                from .webhooks import deliver_due
                deliver_due(store)
            except Exception:                                              # noqa: BLE001 - a webhook problem must not count as a reminder failure
                log.exception(f"webhook delivery failed for tenant {t['id']}")
            try:
                from datetime import timedelta
                now_utc = datetime.now(timezone.utc)
                out["webhook_stuck"] = store.webhook_backlog((now_utc - timedelta(hours=1)).isoformat(timespec="seconds"))
                out["failed_24h"] = store.failed_reminders_since((now_utc - timedelta(hours=24)).isoformat(timespec="seconds"))
            except Exception:                                              # noqa: BLE001 - gauges are best effort
                log.exception(f"queue gauges failed for tenant {t['id']}")
            try:
                from .privacy import run_retention
                run_retention(store)
            except Exception:                                              # noqa: BLE001
                log.exception(f"retention run failed for tenant {t['id']}")
            try:
                mk = getattr(self, "digest_fn", None)
                if mk is not None:
                    from . import digest as _dg
                    from .reminders import IST
                    now_ist = datetime.now(timezone.utc).astimezone(IST).replace(tzinfo=None)
                    _dg.send_if_due(store, getattr(self.engine, "channel_senders", {}), now_ist, mk)
                    _dg.send_to_people(store, [u for u in self.control.list_users(t["id"]) if u["active"]], getattr(self.engine, "channel_senders", {}), now_ist, mk)
                    _dg.snapshot_and_weekly(store, getattr(self.engine, "channel_senders", {}), now_ist, mk, getattr(self, "worklist_fn", None))
            except Exception:                                              # noqa: BLE001
                log.exception(f"digest failed for tenant {t['id']}")
            out["sent"], out["failed"] = getattr(res, "sent", 0), getattr(res, "failed", 0)
        except Exception:                                                  # noqa: BLE001 - isolate customers from each other
            out["errors"] = 1
            log.exception(f"reminder run failed for tenant {t['id']}")
        return out

    def run_once(self, keep_lease: bool = False) -> Dict[str, Any]:
        """One pass over every active customer. Only the lease holder runs: with several servers sharing a control database, exactly one does the work
        and the others report ``skipped``. Customers are processed by a small pool of threads and isolated from each other."""
        if hasattr(self.control, "acquire_lease") and not self.control.acquire_lease("scheduler", self.holder, max(self.interval_s * 2, 300)):
            return {"tenants": 0, "sent": 0, "failed": 0, "errors": 0, "skipped": "another server holds the scheduler lease"}
        self._passing = True
        try:
            return self._pass()
        finally:
            self._passing = False
            if (not keep_lease or self._stop.is_set()) and hasattr(self.control, "release_lease"):
                self.control.release_lease("scheduler", self.holder)         # a one-off run (cron, CLI) must not block the next one; the loop keeps it between passes

    def _pass(self) -> Dict[str, Any]:
        summary: Dict[str, Any] = {"tenants": 0, "sent": 0, "failed": 0, "errors": 0}
        active = [t for t in self.control.list_tenants() if t["active"]]
        summary["tenants"] = len(active)
        t0 = time.monotonic()
        if self.workers > 1 and len(active) > 1:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                results = list(pool.map(self._run_tenant, active))
        else:
            results = [self._run_tenant(t) for t in active]
        for r in results:
            for k in ("sent", "failed", "errors"):
                summary[k] += r[k]
        summary["seconds"] = round(time.monotonic() - t0, 2)
        self.last = summary
        from .metrics import REGISTRY as M
        M.inc("dueclock_reminder_runs_total", {"result": "error" if summary["errors"] else "ok"})
        M.inc("dueclock_reminders_total", {"outcome": "sent"}, summary["sent"])
        M.inc("dueclock_reminders_total", {"outcome": "failed"}, summary["failed"])
        M.set("dueclock_scheduler_last_run_timestamp", time.time())
        M.set("dueclock_scheduler_interval_seconds", self.interval_s)
        M.set("dueclock_scheduler_run_seconds", summary["seconds"])
        M.set("dueclock_webhook_pending", sum(r.get("webhook_stuck", 0) for r in results))
        M.set("dueclock_reminders_failed_24h", sum(r.get("failed_24h", 0) for r in results))
        self._backup(M)
        to = os.environ.get("DUECLOCK_ALERT_EMAIL")
        mail = getattr(self.engine, "channel_senders", {}).get("email")
        if to and mail is not None:
            try:
                from .alerting import deliver
                deliver(self.control, M, time.time(), mail, to)
            except Exception:                                              # noqa: BLE001 - alerting must never break the run
                log.exception("alert delivery failed")
        log.info(f"reminder run: {summary}")           # pre-formatted: another component installs a log filter that rewrites record.args
        return summary

    def _backup(self, M: Any) -> None:
        """Scheduled encrypted backup (DUECLOCK_BACKUP_DIR; DUECLOCK_BACKUP_HOURS default 24, DUECLOCK_BACKUP_KEEP default 7, DUECLOCK_BACKUP_COPY_DIR optional second copy)."""
        folder = os.environ.get("DUECLOCK_BACKUP_DIR")
        if not folder or not hasattr(self.control, "data_dir"):
            return
        every = int(number("DUECLOCK_BACKUP_HOURS") * 3600)
        M.set("dueclock_backup_interval_seconds", every)
        try:
            from . import backup as BK
            from .vault import Vault
            names = BK._list(folder)
            if names and M.gauge("dueclock_backup_last_success_timestamp") is None:           # after a restart: believe the newest file on disk
                M.set("dueclock_backup_last_success_timestamp", os.path.getmtime(os.path.join(folder, names[-1])))
            r = BK.run_scheduled(self.control.data_dir, folder, Vault.from_env(), every, number("DUECLOCK_BACKUP_KEEP"), os.environ.get("DUECLOCK_BACKUP_COPY_DIR") or None)
            if r["ran"]:
                M.set("dueclock_backup_last_success_timestamp", time.time())
                M.inc("dueclock_backup_runs_total", {"result": "ok"})
                log.info(f"backup written: {r}")
            self._rehearse(M, folder, BK, Vault)
        except Exception:                                                  # noqa: BLE001 - a failed backup is an alert, never a crashed scheduler
            M.inc("dueclock_backup_runs_total", {"result": "error"})
            log.exception("scheduled backup failed")

    def _rehearse(self, M: Any, folder: str, BK: Any, Vault: Any) -> None:
        """Restore rehearsal on a schedule (DUECLOCK_BACKUP_DRILL_DAYS, default 7; 0 turns it off): the newest backup is restored into a scratch folder and every customer's
        data is opened and its audit chain verified. A failure raises the RestoreDrillFailing alert; the marker file keeps the schedule across restarts."""
        days = number("DUECLOCK_BACKUP_DRILL_DAYS")
        names = BK._list(folder)
        if days <= 0 or not names:
            return
        marker = os.path.join(folder, "last_drill.json")
        try:
            last = json.load(open(marker))["at"]
        except Exception:                                                  # noqa: BLE001 - no marker yet
            last = 0
        if time.time() - last < days * 86400:
            return
        try:
            res = BK.drill(self.control.data_dir, Vault.from_env(), os.path.join(folder, names[-1]))
        except Exception as ex:                                            # noqa: BLE001 - an unreadable or damaged archive IS the finding this rehearsal exists to make
            log.error(f"restore rehearsal failed: {ex}")
            res = {"ok": False, "tenants_checked": 0, "seconds": 0}
        M.set("dueclock_backup_drill_ok", 1 if res["ok"] else 0)
        M.inc("dueclock_backup_drills_total", {"result": "ok" if res["ok"] else "failed"})
        tmp = marker + ".part"
        json.dump({"at": time.time(), "ok": res["ok"], "tenants": res["tenants_checked"], "seconds": res["seconds"], "file": names[-1]}, open(tmp, "w"))
        os.replace(tmp, marker)
        log.info(f"restore rehearsal: ok={res['ok']} tenants={res['tenants_checked']}")

    def _loop(self) -> None:
        if self._stop.wait(self.first_delay_s):
            return
        while not self._stop.is_set():
            try:
                self.run_once(keep_lease=True)
            except Exception:                                                  # noqa: BLE001
                log.exception("scheduler loop error")
            if self._stop.wait(self.interval_s):
                return

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="dueclock-reminders", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if hasattr(self.control, "release_lease") and not self._passing:      # mid-pass the lease is kept until the pass ends (run_once releases it), so no second server starts on the same customers
            try:
                self.control.release_lease("scheduler", self.holder)       # let another server take over at once
            except Exception as e:                                         # noqa: BLE001 - the lease expires by itself; say why the hand-over was not early
                log.warning("could not release the scheduler lease: %s", type(e).__name__)
        if self._thread:
            self._thread.join(timeout=5)


class _StdoutHandler(logging.StreamHandler):   # type: ignore[type-arg]
    """Writes to whatever sys.stdout is at the moment of logging (stays correct if stdout is redirected or replaced)."""
    def __init__(self) -> None:
        super().__init__(sys.stdout)

    @property
    def stream(self) -> Any:
        return sys.stdout

    @stream.setter
    def stream(self, value: Any) -> None:
        pass


def _ensure_visible_logging() -> None:
    """uvicorn only configures its own loggers: without this the scheduler's INFO lines (and its error reports) would be invisible in the host's logs."""
    base = logging.getLogger("dueclock")
    if not any(getattr(h, "_dueclock", False) for h in base.handlers):
        h = _StdoutHandler()
        h.setFormatter(logging.Formatter("%(levelname)s:     dueclock %(name)s: %(message)s"))
        h._dueclock = True                                     # type: ignore[attr-defined]
        base.addHandler(h)
    if base.level == logging.NOTSET or base.level > logging.INFO:
        base.setLevel(logging.INFO)


def attach(app: Any, env: Any) -> Optional[ReminderScheduler]:
    """Wire the scheduler into an app's startup/shutdown when DUECLOCK_SCHEDULER=1 (DUECLOCK_SCHEDULER_MINUTES sets the interval, default 60)."""
    if str(env.get("DUECLOCK_SCHEDULER", "")).lower() not in ("1", "true", "yes"):
        return None
    s = ReminderScheduler(app.state.control, app.state.engine, interval_s=number("DUECLOCK_SCHEDULER_MINUTES", env) * 60)
    s.digest_fn = getattr(app.state, "digest", None)
    s.worklist_fn = getattr(app.state, "worklist", None)
    _ensure_visible_logging()

    def start() -> None:
        log.info(f"reminder scheduler started: first run in {s.first_delay_s}s, then every {s.interval_s // 60} min")
        s.start()
    # start with the server and stop with it. Starlette 1.x removed add_event_handler, so wrap the app's lifespan instead (works on older versions too)
    from contextlib import asynccontextmanager
    inner = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(a: Any) -> AsyncIterator[Any]:
        start()
        try:
            async with inner(a) as state:
                yield state
        finally:
            s.stop()
    app.router.lifespan_context = lifespan
    app.state.scheduler = s
    return s
