import json
import threading
import time

from fastapi.testclient import TestClient

from dueclock.core.scheduler import ReminderScheduler
from dueclock.core.store import ControlPlane
from tests.core.test_reminders import Env, rec


def test_lease_is_exclusive_renewable_expiring_and_releasable(tmp_path):
    cp = ControlPlane(str(tmp_path))
    assert cp.acquire_lease("s", "A", 60, now=1000) and not cp.acquire_lease("s", "B", 60, now=1010)
    assert cp.acquire_lease("s", "A", 60, now=1050)                         # the holder renews
    assert not cp.acquire_lease("s", "B", 60, now=1100)                     # renewed to 1110
    assert cp.acquire_lease("s", "B", 60, now=1111)                         # lapsed: another server takes over
    assert not cp.acquire_lease("s", "A", 60, now=1112)
    cp.release_lease("s", "A")                                              # a non-holder cannot release it
    assert not cp.acquire_lease("s", "A", 60, now=1113)
    cp.release_lease("s", "B")
    assert cp.acquire_lease("s", "A", 60, now=1114)
    assert cp.acquire_lease("other", "B", 60, now=1114)                     # leases are independent by name


def test_exactly_one_of_many_racing_servers_gets_the_lease(tmp_path):
    cp = ControlPlane(str(tmp_path))
    wins, barrier = [], threading.Barrier(12)
    def go(i):
        barrier.wait()
        if cp.acquire_lease("race", f"h{i}", 300):
            wins.append(i)
    ts = [threading.Thread(target=go, args=(i,)) for i in range(12)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(wins) == 1


def test_second_scheduler_skips_while_the_first_holds_the_lease_and_sends_nothing_twice(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-20")])
    cp, eng = e.app.state.control, e.app.state.engine
    a, b = ReminderScheduler(cp, eng, interval_s=3600), ReminderScheduler(cp, eng, interval_s=3600)
    first = a.run_once(keep_lease=True)
    assert "skipped" not in first and first["tenants"] == 1
    skipped = b.run_once()
    assert skipped["skipped"] and skipped["tenants"] == 0
    a.stop()                                                                  # the leader steps down: the other takes over at once
    assert "skipped" not in b.run_once()
    assert "skipped" not in b.run_once()                                      # a one-off run releases its lease, so the next one is not blocked
    sent = [m for m in e.sender.sent]
    assert len(sent) == len({json.dumps(m, sort_keys=True) for m in sent})   # no duplicate message from the repeated runs


def test_many_workers_process_every_tenant_and_isolate_failures(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-20")])
    cp = e.app.state.control
    for i in range(9):
        cp.create_tenant(f"T{i}")
    boom = cp.list_tenants()[3]["id"]
    real = cp.context_by_id
    cp.context_by_id = lambda tid: (_ for _ in ()).throw(RuntimeError("bad tenant")) if tid == boom else real(tid)
    s = ReminderScheduler(cp, e.app.state.engine)
    s.workers = 4
    r = s.run_once()
    assert r["tenants"] == 10 and r["errors"] == 1 and "seconds" in r


def test_idempotency_key_replays_refuses_mismatch_and_forgets_failures(tmp_path):
    e = Env(tmp_path)
    iid = e.invoices()["INV/1"]["id"]
    body = {"kind": "payment", "date": "2027-01-05", "amount": 100.0}
    h = {**e.h, "Idempotency-Key": "k-1"}
    r1 = e.c.post(f"/v1/invoices/{iid}/adjustments", json=body, headers=h)
    r2 = e.c.post(f"/v1/invoices/{iid}/adjustments", json=body, headers=h)
    assert r1.status_code == 200 and r2.status_code == 200 and r2.headers["idempotent-replay"] == "true" and r2.json() == r1.json() and "idempotent-replay" not in r1.headers
    assert len(e.store.list_adjustments(iid)) == 1                              # the retry did not record a second payment
    assert e.c.post(f"/v1/invoices/{iid}/adjustments", json={**body, "amount": 5.0}, headers=h).status_code == 422
    other = {**e.h, "Idempotency-Key": "k-2"}
    e.c.post(f"/v1/invoices/{iid}/adjustments", json=body, headers=other)
    assert len(e.store.list_adjustments(iid)) == 2                              # a new key is a new request
    bad = {**e.h, "Idempotency-Key": "k-bad"}
    assert e.c.post("/v1/invoices/nope/adjustments", json=body, headers=bad).status_code == 404
    assert e.c.post("/v1/invoices/nope/adjustments", json=body, headers=bad).headers.get("idempotent-replay") == "true"   # a client error is a stable answer
    assert e.c.post(f"/v1/invoices/{iid}/adjustments", json=body, headers={**e.h, "Idempotency-Key": "x" * 201}).status_code == 400
    assert e.c.post(f"/v1/invoices/{iid}/adjustments", json=body, headers={"Idempotency-Key": "k-9"}).status_code == 401          # no key, no replay store entry
    e.app.state.control.db.execute("UPDATE idempotency SET created_at = 0")
    assert e.c.post(f"/v1/invoices/{iid}/adjustments", json=body, headers=h).headers.get("idempotent-replay") is None           # kept 24 hours only
    assert e.c.get("/v1/invoices", headers={**e.h, "Idempotency-Key": "g"}).headers.get("idempotent-replay") is None             # reads are never stored


def test_idempotent_sync_does_not_double_count_and_failed_calls_stay_retryable(tmp_path):
    e = Env(tmp_path)
    payload = {"connector_version": "t", "records": [rec(7)]}
    h = {**e.h, "Idempotency-Key": "sync-1"}
    a = e.c.post("/v1/connector/sync", json=payload, headers=h).json()
    b = e.c.post("/v1/connector/sync", json=payload, headers=h).json()
    assert a == b and a["inserted"] == 1
    c = TestClient(e.app, raise_server_exceptions=False)
    real = e.app.state.control.authenticate
    e.app.state.control.authenticate = lambda k: (_ for _ in ()).throw(RuntimeError("db down"))
    assert c.post("/v1/connector/sync", json=payload, headers={**e.h, "Idempotency-Key": "sync-2"}).status_code == 500
    e.app.state.control.authenticate = real
    ok = c.post("/v1/connector/sync", json=payload, headers={**e.h, "Idempotency-Key": "sync-2"})
    assert ok.status_code == 200 and ok.headers.get("idempotent-replay") is None      # the 500 was not remembered: the retry really ran


def test_load_smoke_meets_the_slo(tmp_path):
    import subprocess, sys
    r = subprocess.run([sys.executable, "scripts/load_test.py", "30", "3", "--workers", "4"], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "SLO MET" in r.stdout and "sent=90" in r.stdout, r.stdout + r.stderr
