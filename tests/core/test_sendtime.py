import json
import random
from datetime import datetime, timedelta, timezone

from dueclock.core import sendtime as ST
from tests.core.test_reminders import Env, rec, sig, status_payload

UTC = timezone.utc


def at(hour_ist, day=1, minute=0):
    """UTC timestamp string for a given IST hour on a January day."""
    return (datetime(2027, 1, day, hour_ist, minute, tzinfo=UTC) - ST.IST).isoformat(timespec="seconds")


def ev(hour_ist, read_after_min=None, day=1, buyer="b1"):
    s = at(hour_ist, day)
    r = (datetime.fromisoformat(s) + timedelta(minutes=read_after_min)).isoformat(timespec="seconds") if read_after_min is not None else None
    return {"buyer_id": buyer, "sent_at": s, "read_at": r}


def test_learns_the_hour_this_buyer_reads_and_ignores_thin_or_flat_history():
    good = [ev(10, 600, d) for d in range(1, 5)] + [ev(17, 10, d) for d in range(5, 10)] + [ev(14, 900, 20)]
    assert ST.learn(good) == 17
    assert ST.learn(good[:3]) is None                                                       # too few messages
    flat = [ev(h, 30, d) for d, h in zip(range(1, 9), (10, 11, 12, 13, 14, 15, 16, 17))]
    assert ST.learn(flat) is None                                                           # reads at any hour: nothing to learn
    outside = [ev(21, 5, d) for d in range(1, 8)]
    assert ST.learn(outside) is None                                                        # outside the sending window: never chosen


def test_window_and_stable_group_assignment():
    assert ST.within_window(16, 17) and ST.within_window(18, 17) and not ST.within_window(14, 17)
    groups = [ST.in_treatment(f"buyer{i}") for i in range(200)]
    assert groups == [ST.in_treatment(f"buyer{i}") for i in range(200)] and 70 < sum(groups) < 130


def test_compare_reports_each_group_and_only_concludes_with_enough_data():
    r = ST.compare([ev(10, 30, buyer=f"b{i}") for i in range(10)])
    assert "not enough" in r["conclusion"] and r["optimised"]["messages"] + r["fixed"]["messages"] == 10
    rng, rows = random.Random(3), []
    for i in range(400):
        b = f"buyer{i % 80}"
        p = 0.7 if ST.in_treatment(b) else 0.4                                              # a real effect, planted
        rows.append(ev(10, rng.randint(1, 600) if rng.random() < p else None, buyer=b))
    r = ST.compare(rows)
    assert r["optimised"]["rate"] > r["fixed"]["rate"] and r["z"] > 1.96 and "reads more often" in r["conclusion"]
    null = [ev(10, rng.randint(1, 600) if rng.random() < 0.5 else None, buyer=f"buyer{i % 80}") for i in range(400)]
    assert "no clear difference" in ST.compare(null)["conclusion"]


def test_webhook_records_delivery_and_read_times(tmp_path):
    e = Env(tmp_path)
    e.run()
    mid = e.store.db.query("SELECT provider_message_id AS m FROM reminder_events WHERE tenant_id = ?", (e.store.tid,))[0]["m"]
    ts = 1799000000
    for st in ("delivered", "read"):
        b = json.dumps({"entry": [{"changes": [{"value": {"statuses": [{"id": mid, "status": st, "timestamp": str(ts)}]}}]}]}).encode()
        assert e.c.post("/v1/webhooks/whatsapp", content=b, headers=sig(b)).status_code == 200
        ts += 600
    row = e.store.db.one("SELECT delivered_at, read_at, status FROM reminder_events WHERE tenant_id = ?", (e.store.tid,))
    assert row["status"] == "read" and row["delivered_at"] and row["read_at"] and row["read_at"] > row["delivered_at"]


def test_engine_waits_for_the_learned_hour_only_for_the_treatment_group(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-24")])
    bid = next(iter(e.invoices().values()))["buyer_id"]
    # give this buyer a clear preference for 17:00 IST from past messages on other (settled) invoices
    inv = next(iter(e.invoices().values()))["id"]
    for d in range(1, 11):                                              # all before today (11 Jan)
        h, read = (17, 5) if d % 2 else (10, None)
        sent = at(h, d)
        e.store.db.execute("INSERT INTO reminder_events (id, tenant_id, invoice_id, step, channel, status, sent_at, read_at) VALUES (?,?,?,?,?,?,?,?)",
                           (f"old{d}", e.store.tid, inv, f"S9:{d}", "whatsapp", "read" if read else "sent", sent, (datetime.fromisoformat(sent) + timedelta(minutes=read)).isoformat(timespec="seconds") if read else None))
    assert ST.learn(e.store.read_history(bid)) == 17
    e.store.set_setting("optimise_send_time", "1")
    e.store.db.execute("DELETE FROM reminder_events WHERE tenant_id = ? AND step = 'S1'", (e.store.tid,))
    r = e.run()                                                                             # the test clock is 10:30 IST
    if ST.in_treatment(bid):
        assert r["sent"] == 0 and any(w["reason"] == "PREFERRED_HOUR_17" for w in r["waiting"])
        e.now = e.now.replace(hour=11, minute=30)                                           # 17:00 IST
        assert e.run()["sent"] == 1
    else:
        assert r["sent"] == 1                                                               # control group keeps the fixed schedule


def test_api_switch_and_report(tmp_path):
    e = Env(tmp_path)
    assert e.c.get("/v1/reminders/optimiser", headers=e.h).json()["enabled"] is False
    assert e.c.put("/v1/reminders/optimiser?on=true", headers=e.h).json() == {"enabled": True}
    r = e.c.get("/v1/reminders/optimiser", headers=e.h).json()
    assert r["enabled"] and "not enough" in r["conclusion"] and e.c.get("/v1/reminders/optimiser").status_code == 401
    assert any(a["action"] == "settings.optimise_send_time" for a in e.store.audit_entries())
