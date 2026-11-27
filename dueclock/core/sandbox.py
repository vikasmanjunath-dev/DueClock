"""Sandbox tenant (F-044): a customer with realistic fictional data and a hard stop on real messages, for people building integrations.

Reminder runs in a sandbox tenant never contact anyone (status ``sandbox``); webhooks, the API and the owner screen all work normally.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict

BUYERS = [("Zenith Tooling Systems Pvt Ltd", "+91 98450 10001"), ("Kaveri Hydraulics LLP", "+91 98450 10002"), ("Sri Lakshmi Auto Components", "+91 98450 10003"), ("Delta Precision Castings", "+91 98450 10004")]


def seed(store, today: date) -> Dict[str, Any]:
    from .ingest import ingest_sync
    store.set_supplier({"business_name": "Sandbox Engineering Works (fictional)", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2022-04-01", "upi_vpa": "sandbox@examplebank"}, "sandbox")
    store.set_setting("sandbox", "1")
    recs = []
    for n in range(1, 13):
        name, mob = BUYERS[n % len(BUYERS)]
        d = today - timedelta(days=8 + n * 9)
        paid = n % 5 == 0
        amount = 25000 + n * 7300
        recs.append({"guid": f"sbx-{n}", "invoice_number": f"SBX/{n:03d}", "invoice_date": d.isoformat(), "delivery_date": d.isoformat(), "buyer_name": name, "buyer_mobile": mob,
                     "amount": amount, "pending_amount": 0 if paid else (amount if n % 4 else amount - 10000)})
    res = ingest_sync(store, {"connector_version": "sandbox", "tally_version": "sandbox", "records": recs}, today)
    for inv in store.list_invoices(include_paid=True):
        if inv["invoice_number"] in ("SBX/004", "SBX/008"):
            store.add_adjustment(inv["id"], "payment", (today - timedelta(days=20)).isoformat(), 1000000, "sandbox", f"sbx:{inv['id']}", False, "sandbox part payment")
        if inv["buyer_name"] == BUYERS[1][0]:
            store.set_opt_in(inv["buyer_id"], "sandbox", None)
    return {"invoices": len(recs), "sync": res["status"]}
