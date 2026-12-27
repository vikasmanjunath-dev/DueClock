"""Find, and where it is safe remove, payments that an earlier build inferred wrongly from Tally balances (B-126, B-127).

The rule that must hold: payments inferred from Tally never add up to more than the bill value less what Tally still shows as pending.
Where the bill was never re-priced, the excess is a receipt that Tally later took back, so the newest entries are the wrong ones and can be removed.
Where the bill was re-priced, which entry is wrong (and so which date interest should run to) cannot be known: it is listed for the owner instead."""
from __future__ import annotations

from typing import Any, Dict, List

from .store import TenantStore

CHECK = "TALLY_PAYMENT_CHECK"


def review(store: TenantStore) -> List[Dict[str, Any]]:
    """One row per affected bill; changes nothing."""
    out = []
    for inv in store.list_invoices(True):
        inferred = sum(int(a["paise"]) for a in store.list_adjustments(inv["id"]) if a["source"] == "tally")
        excess = inferred - (inv["amount_paise"] - inv["outstanding_paise"])
        if excess > 0:
            repriced = any(a["kind"] == "AMOUNT_CHANGED" and a["invoice_id"] == inv["id"] for status in ("open", "dismissed") for a in store.list_anomalies(status))
            out.append({"invoice_id": inv["id"], "invoice_number": inv["invoice_number"], "buyer": inv["buyer_name"], "inferred_paise": inferred, "excess_paise": excess,
                        "action": "check" if repriced else "remove"})
    return out


def apply(store: TenantStore, actor: str) -> List[Dict[str, Any]]:
    """Removes the safe ones and raises a data check for the rest. Running it again changes nothing."""
    with store.db.transaction():
        rows = review(store)
        for r in rows:
            if r["action"] == "remove":
                inv = store.get_invoice(r["invoice_id"])
                store.withdraw_reversed_payments(r["invoice_id"], inv["amount_paise"] - inv["outstanding_paise"])
                store.audit(actor, "adjustment.repair", f"{r['invoice_number']}: {r['excess_paise'] / 100:.2f} removed")
            else:
                store.add_anomaly(r["invoice_id"], CHECK, f"payments taken from Tally are {r['excess_paise'] / 100:.2f} more than Tally shows as paid", f"{CHECK}|{r['invoice_id']}")
    return rows
