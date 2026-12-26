"""First-day checklist (F-008): what is done, what is next, and where to do it. Computed from real state, so it cannot drift from the product.

Required steps get a new customer to a first buyer link; optional ones round out the setup. The list is ordered the way a customer works through it.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def build(facts: Dict[str, Any], supplier: Optional[Dict[str, Any]], sender_configured: bool, paused: bool) -> Dict[str, Any]:
    sup = supplier or {}
    profile_ok = all(str(sup.get(k) or "UNKNOWN").upper() != "UNKNOWN" for k in ("category", "activity")) and bool(sup.get("business_name"))
    full_profile = profile_ok and bool(sup.get("udyam_registration_date")) and bool(sup.get("upi_vpa"))
    steps: List[Dict[str, Any]] = [
        {"key": "connector", "title": "Connect TallyPrime", "required": True, "done": facts["syncs"] > 0,
         "detail": "Install the connector on the PC that runs Tally and run it once. Until a sync arrives nothing below has data.", "link": "/app/settings", "link_text": "Sync status in Settings"},
        {"key": "invoices", "title": "Bills arrive from Tally", "required": True, "done": facts["invoices"] > 0,
         "detail": "Open bills should appear under Collections. If the sync ran but none arrived, run the connector's tally-check.", "link": "/app", "link_text": "Open Collections"},
        {"key": "profile", "title": "Tell us about your business", "required": True, "done": profile_ok,
         "detail": "Name, category (micro or small) and what you do decide whether the payment-law clock applies to your bills.", "link": "/app/settings", "link_text": "Business profile"},
        {"key": "profile_full", "title": "Add your Udyam date and UPI ID", "required": False, "done": full_profile,
         "detail": "The Udyam registration date removes a review flag; the UPI ID gives buyers a Pay button and QR code.", "link": "/app/settings", "link_text": "Business profile"},
        {"key": "consent", "title": "Record a buyer's consent to reminders", "required": True, "done": facts["consented_buyers"] > 0,
         "detail": "Reminders go only to buyers you confirm have agreed. Open an overdue invoice and tick the consent box.", "link": "/app", "link_text": "Pick an invoice"},
        {"key": "link", "title": "Create a buyer link", "required": True, "done": facts["links"] > 0,
         "detail": "The buyer sees the invoice, can pay by UPI, promise a date or raise a dispute. Create one from an invoice page.", "link": "/app", "link_text": "Pick an invoice"},
        {"key": "sender", "title": "Connect WhatsApp (or SMS or email)", "required": False, "done": sender_configured,
         "detail": "Until a sender is configured the system shows what would be sent but sends nothing.", "link": "/app/settings", "link_text": "Reminder status"},
        {"key": "bank", "title": "Import a bank statement", "required": False, "done": facts["credits"] > 0,
         "detail": "Matching bank credits to invoices stops reminders the moment money arrives.", "link": "/app/payments", "link_text": "Payments"},
        {"key": "not_paused", "title": "Reminders switched on", "required": False, "done": not paused,
         "detail": "Reminders are paused for the whole company. Resume them in Settings." if paused else "Reminders are not paused for your company.", "link": "/app/settings", "link_text": "Settings"},
    ]
    req = [s for s in steps if s["required"]]
    nxt = next((s for s in req if not s["done"]), next((s for s in steps if not s["done"]), None))
    return {"steps": steps, "required_done": sum(s["done"] for s in req), "required_total": len(req), "complete": all(s["done"] for s in req),
            "next": nxt["key"] if nxt else None, "percent": round(100 * sum(s["done"] for s in steps) / len(steps))}
