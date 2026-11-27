"""Load test for the scheduler (F-051): N customers, M overdue invoices each, one full reminder pass. Prints the timings and exits 1 when the SLO is missed.

    python3 scripts/load_test.py 1000 5 --workers 4        # SQLite, one database file per customer
    DUECLOCK_CONTROL_DB_URL=... python3 scripts/load_test.py ...   # same against PostgreSQL control

SLO: the pass finishes within SLO_PASS_S seconds (so a pass never overlaps the next hourly one) and no customer's own work takes longer than SLO_TENANT_S.
Synthetic data and a mock sender: it measures our code and database, not WhatsApp or the network.
"""
import argparse
import statistics
import sys
import tempfile
import time
from datetime import date, datetime, timezone

sys.path.insert(0, ".")
SLO_PASS_S, SLO_TENANT_S = 600.0, 2.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tenants", type=int)
    ap.add_argument("invoices", type=int)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    from dueclock.core.api import create_core_app
    from dueclock.core.ingest import ingest_sync
    from dueclock.core.messaging import MockSender
    from dueclock.core.scheduler import ReminderScheduler
    now = datetime(2027, 1, 11, 5, 0, tzinfo=timezone.utc)                    # 10:30 IST: inside sending hours
    d = tempfile.mkdtemp(prefix="dc-load-")
    sender = MockSender()
    app = create_core_app(d, today_fn=lambda: date(2027, 1, 11), now_fn=lambda: now, public_base_url="http://load.test", sender=sender, wa_app_secret="s", wa_verify_token="v")
    cp, eng = app.state.control, app.state.engine
    t0 = time.monotonic()
    for i in range(a.tenants):
        tid, _ = cp.create_tenant(f"Load Co {i}")
        st = cp.store_for(cp.context_by_id(tid))
        st.set_supplier({"business_name": f"Load Co {i}", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2024-01-10"})
        recs = [dict(guid=f"{i}-{j}", invoice_number=f"INV/{j}", invoice_date="2026-12-01", delivery_date="2026-12-01", buyer_name=f"Buyer {j}", buyer_mobile=f"+9198{i % 1000:03d}{j:05d}",
                     amount=10000 + j, pending_amount=10000 + j) for j in range(a.invoices)]
        ingest_sync(st, {"connector_version": "load", "records": recs}, date(2027, 1, 11))
        for inv in st.list_invoices():
            st.set_opt_in(inv["buyer_id"], "load test")
    setup = time.monotonic() - t0
    per = []
    real = ReminderScheduler._run_tenant
    def timed(self, t):
        s0 = time.monotonic()
        r = real(self, t)
        per.append(time.monotonic() - s0)
        return r
    ReminderScheduler._run_tenant = timed
    s = ReminderScheduler(cp, eng)
    s.workers = a.workers
    t1 = time.monotonic()
    r = s.run_once()
    total = time.monotonic() - t1
    per.sort()
    p95 = per[int(0.95 * (len(per) - 1))] if per else 0.0
    print(f"tenants={a.tenants} invoices/tenant={a.invoices} workers={a.workers} setup={setup:.1f}s")
    print(f"pass: {total:.1f}s  per-tenant p50={statistics.median(per):.3f}s p95={p95:.3f}s max={per[-1]:.3f}s  sent={r['sent']} failed={r['failed']} errors={r['errors']}")
    ok = total <= SLO_PASS_S and per[-1] <= SLO_TENANT_S and r["errors"] == 0 and r["failed"] == 0
    print("SLO", "MET" if ok else "MISSED", f"(pass <= {SLO_PASS_S:.0f}s, tenant <= {SLO_TENANT_S:.0f}s, no errors)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
