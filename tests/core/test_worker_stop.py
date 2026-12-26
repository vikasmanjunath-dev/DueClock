"""Stopping a worker in the middle of a pass (T-108, B-048): the customer in hand is finished, no new customer is started, the lease is kept until the pass ends and is then released, and the loop exits."""
import threading

from dueclock.core.scheduler import ReminderScheduler
from tests.core.test_reminders import Env, rec


def _three_businesses(tmp_path):
    e = Env(tmp_path, records=[rec(1, buyer="A One Pvt Ltd", mobile="+91 98450 10001", date_="2026-11-01")])
    cp = e.app.state.control
    for n in (2, 3):
        tid, key = cp.create_tenant(f"Business {n}")
        h = {"X-API-Key": key}
        e.c.put("/v1/supplier", json={"business_name": f"Business {n}", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2024-01-10"}, headers=h)
        e.c.post("/v1/connector/sync", json={"connector_version": "t", "records": [rec(1, buyer=f"Buyer {n} Pvt Ltd", mobile=f"+91 98450 1000{n}", date_="2026-11-01")]}, headers=h)
        for inv in e.c.get("/v1/invoices", headers=h).json()["invoices"]:
            e.c.put(f"/v1/buyers/{inv['buyer_id']}/opt-in", json={"source": "pilot_note"}, headers=h)
    return e, cp


def test_stop_during_a_pass_finishes_the_customer_in_hand_and_starts_no_more(tmp_path):
    e, cp = _three_businesses(tmp_path)
    s = ReminderScheduler(cp, e.app.state.engine, interval_s=3600)
    s.workers = 1
    real, state = e.sender.send_template, {"stopped": False}

    def send_then_stop(**kw):
        if not state["stopped"]:
            state["stopped"] = True
            s.stop()                                                                     # SIGTERM arrives while the first customer is being served
            lease = cp.db.query("SELECT holder FROM leases WHERE name = ?", ("scheduler",))
            state["lease_during"] = [r["holder"] for r in lease]
        return real(**kw)

    e.sender.send_template = send_then_stop
    out = s.run_once(keep_lease=True)
    assert out["tenants"] == 3 and out["sent"] == 1, out                                  # only the customer in hand was served
    assert state["lease_during"] == [s.holder]                                            # the lease was NOT given away mid-pass
    assert cp.db.query("SELECT holder FROM leases WHERE name = ?", ("scheduler",)) == []  # ...and is released when the pass ends
    other = ReminderScheduler(cp, e.app.state.engine, interval_s=3600)
    other.workers = 1
    e.sender.send_template = real
    again = other.run_once()
    assert "skipped" not in again and again["sent"] == 2                                  # a second server finishes the rest; nothing is sent twice
    pairs = [(m["to"], m["template"]) for m in e.sender.sent]
    assert len(pairs) == len(set(pairs)) == 3


def test_the_loop_exits_after_stop(tmp_path):
    e, cp = _three_businesses(tmp_path)
    s = ReminderScheduler(cp, e.app.state.engine, interval_s=3600, first_delay_s=0)
    s.workers = 1
    t = threading.Thread(target=s._loop)
    t.start()
    s.stop()
    t.join(30)
    assert not t.is_alive()
