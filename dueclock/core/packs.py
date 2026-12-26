"""Industry presets (F-063): a starting point for a manufacturer's setup, chosen once.

A pack only holds things that are customs or checklists, never statistics, and none of it is law: the statutory clock is the same for everyone. What a
pack does: pre-fills the activity (every pack here is manufacturing), pre-fills the payment-terms days offered to buyers, and suggests which proofs to
keep. It cannot know the enterprise category (micro or small), which depends on the owner's investment and turnover, so that is always asked.
The contents are general industry practice offered as suggestions to review; they have not been validated against customer data.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

PACKS: Dict[str, Dict[str, Any]] = {
    "auto_components": {"name": "Auto components", "activity": "MANUFACTURING", "terms_days": 45,
                        "evidence": ["POD", "EWAY_BILL", "PO"], "notes": ["Large vehicle makers often pay on a fixed calendar: ask your buyer for the payment run dates and note them against the invoice.",
                                                                          "Keep the purchase order and the delivery challan together; disputes are usually about quantity or a rejected lot."]},
    "textiles": {"name": "Textiles and garments", "activity": "MANUFACTURING", "terms_days": 45,
                 "evidence": ["POD", "EWAY_BILL", "PO"], "notes": ["Keep the transport receipt (LR) with the proof of delivery: it carries the date goods left you and reached the buyer.",
                                                                  "Orders bunch before festival seasons; agree payment terms before the rush, not after."]},
    "food": {"name": "Food and beverages", "activity": "MANUFACTURING", "terms_days": 15,
             "evidence": ["POD", "EWAY_BILL"], "notes": ["Short shelf life means short terms are normal; record the batch and date received on the proof of delivery.",
                                                        "Returns and credit notes are common: record them as adjustments so interest follows the real balance."]},
    "pharma": {"name": "Pharmaceuticals", "activity": "MANUFACTURING", "terms_days": 45,
               "evidence": ["POD", "EWAY_BILL", "PO", "CORRESPONDENCE"], "notes": ["Keep the batch number on the proof of delivery and any rejection correspondence; expiry-related returns are the usual dispute.",
                                                                                  "Institutional buyers can be slow and formal: a written agreement before supply matters more here."]},
    "engineering": {"name": "Engineering, machining and fabrication", "activity": "MANUFACTURING", "terms_days": 45,
                    "evidence": ["POD", "EWAY_BILL", "PO"], "notes": ["Job-work and made-to-drawing orders: keep the drawing revision and the purchase order together; disputes are usually about a rejected lot or a changed drawing.",
                                                                     "Stage payments (advance, on dispatch, on acceptance) are common for large orders: agree them in writing and record each as it arrives."]},
    "packaging_printing": {"name": "Packaging and printing", "activity": "MANUFACTURING", "terms_days": 30,
                           "evidence": ["POD", "PO", "CORRESPONDENCE"], "notes": ["Keep the approved proof or sample sign-off with the order: colour and size disputes are settled by it.",
                                                                                 "Over-run and short-run quantities are usual; record what was actually delivered on the proof of delivery."]},
    "chemicals_plastics": {"name": "Chemicals, plastics and rubber", "activity": "MANUFACTURING", "terms_days": 30,
                           "evidence": ["POD", "EWAY_BILL", "PO"], "notes": ["Record the batch or lot and the quantity received on the proof of delivery; weight differences at the buyer's gate are the usual dispute.",
                                                                            "Raw-material prices move: confirm the price in writing on each order to avoid later amount disputes."]},
    "electrical_electronics": {"name": "Electrical and electronics", "activity": "MANUFACTURING", "terms_days": 45,
                               "evidence": ["POD", "EWAY_BILL", "PO"], "notes": ["Serial numbers on the proof of delivery help when a buyer later reports a fault.",
                                                                                "Warranty returns are credit notes, not unpaid invoices: record them as adjustments."]},
    "furniture_wood": {"name": "Furniture and wood products", "activity": "MANUFACTURING", "terms_days": 30,
                       "evidence": ["POD", "PO", "CORRESPONDENCE"], "notes": ["Photograph goods at dispatch and keep the buyer's signed receipt: transit damage is the usual dispute.",
                                                                            "Made-to-order pieces: take an advance and record it, so the balance and interest follow the real amount."]},
    "leather_footwear": {"name": "Leather and footwear", "activity": "MANUFACTURING", "terms_days": 45,
                         "evidence": ["POD", "EWAY_BILL", "PO"], "notes": ["Keep the sample or article approval with the order; size and finish rejections are the usual dispute.",
                                                                          "Seasonal orders bunch up: agree payment terms before the season, not after."]},
    "agro_processing": {"name": "Agro and food processing (dry goods)", "activity": "MANUFACTURING", "terms_days": 30,
                        "evidence": ["POD", "EWAY_BILL"], "notes": ["Record quantity and moisture or grade remarks on the proof of delivery; quality claims arrive after the goods are used.",
                                                                  "Harvest-cycle buyers may pay late and in lumps: note their usual payment months against the buyer."]},
    "general": {"name": "Other manufacturing", "activity": "MANUFACTURING", "terms_days": 30,
                "evidence": ["POD", "PO"], "notes": ["Record a written agreement for regular buyers: it is the only way to agree more than 15 days (up to 45)."]},
}
GENERAL_NOTES = ["Collections matter most before 31 March: an overdue bill unpaid at the year end can affect your income-tax deduction (Section 43B(h))."]


def get(pack_id: Optional[str]) -> Optional[Dict[str, Any]]:
    p = PACKS.get(pack_id or "")
    return {"id": pack_id, **p} if p else None


def listing() -> List[Dict[str, Any]]:
    return [{"id": k, "name": v["name"], "terms_days": v["terms_days"]} for k, v in PACKS.items()]


def profile_gaps(supplier: Optional[Dict[str, Any]]) -> List[str]:
    """Profile fields the owner must still fill for the statutory clock to apply."""
    s = supplier or {}
    return [k for k in ("business_name", "category", "activity") if not s.get(k) or str(s.get(k)).upper() == "UNKNOWN"]


def apply(store: Any, pack_id: str, actor: str) -> Dict[str, Any]:
    """Choose a pack. Fills the activity only when it is still unknown (never overwrites what the owner set) and remembers the choice."""
    p = get(pack_id)
    if p is None:
        raise ValueError("unknown industry pack")
    before = profile_gaps(store.get_supplier())
    sup = dict(store.get_supplier() or {})
    if str(sup.get("activity") or "UNKNOWN").upper() == "UNKNOWN" and sup.get("business_name"):
        sup["activity"] = p["activity"]
        store.set_supplier(sup)
    store.set_setting("industry_pack", pack_id)
    store.audit(actor, "settings.industry_pack", pack_id)
    return {"pack": pack_id, "gaps_before": before, "gaps_after": profile_gaps(store.get_supplier())}


def current(store: Any) -> Optional[Dict[str, Any]]:
    return get(store.get_setting("industry_pack"))
