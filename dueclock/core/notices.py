"""Notice generator (F-060): reminder, demand and draft legal-notice text for one invoice, built from the numbers DueClock already computed.

Facts come only from the calculation (amount, dates, interest, rate); the words come from fixed, tone-controlled paragraphs, so the same invoice and date always
produce the same text and hash. Every output passes ``policy.check`` or is withheld. A template counts as REVIEWED only when a reviewer's approval file lists its
exact text hash (DUECLOCK_NOTICE_APPROVALS); until then every output is headed DRAFT. The legal draft is a starting point for a lawyer, never to be sent as is.
Nothing here sends anything: it produces text for the owner to read, edit and send.
"""
from __future__ import annotations
from .money import counted
from .money import rs

import hashlib
import json
import os
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from . import policy

KINDS = {"reminder": "Payment reminder", "demand": "Demand notice (Sections 15 and 16, MSMED Act)", "legal_draft": "Draft legal notice (for a lawyer)"}
TONES = {"reminder": ("polite", "firm"), "demand": ("formal",), "legal_draft": ("formal",)}
BLOCKING_FLAGS = {"SUPPLIER_PROFILE_INCOMPLETE", "REGISTERED_AFTER_SUPPLY", "REGISTRATION_DATE_MISSING"}

_OPEN = {"polite": "We hope you are well. This is a gentle reminder about the invoice below.", "firm": "Our records show that the invoice below is still unpaid after its due date."}
_ASK = {"polite": "We would be grateful if you could arrange payment at your earliest convenience.", "firm": "Please arrange payment by {deadline}."}
_PARAS: Dict[str, List[str]] = {
    "reminder": ["{open}", "Invoice {invoice} dated {invoice_date} to {buyer}: amount outstanding {amount}; due on {due_date} ({overdue_phrase}).", "{ask}", "Payment details: {pay_to}.",
                 "If you believe this is wrong, or you have already paid, please reply to this message and tell us.", "Regards,\n{seller}"],
    "demand": ["To: {buyer}\nFrom: {seller}, {seller_address}\nDate: {today}", "Subject: Demand for payment of invoice {invoice}",
               "Our invoice {invoice} dated {invoice_date} for goods or services supplied to you remains unpaid. The amount outstanding is {amount}. The payment was due on {due_date}, so it is {overdue_phrase}.",
               "Under Section 15 of the Micro, Small and Medium Enterprises Development Act, 2006, a buyer must pay within the period agreed in writing, which cannot exceed forty-five days, or within fifteen days where there is no written agreement. "
               "Under Section 16, interest is payable on delayed payment at three times the bank rate notified by the Reserve Bank of India, compounded with monthly rests.",
               "Interest calculated by us up to {today} is {interest} (rate {rate} a year). This figure is our calculation from the dates above and grows each day the payment is late.",
               "We ask you to pay the outstanding amount, with the interest due, by {deadline}. Payment details: {pay_to}.",
               "If you believe any part of this is wrong, or you have already paid, please let us know in writing before that date with the details, and we will look into it.",
               "Yours faithfully,\n{signatory}\n{seller}"],
    "legal_draft": ["DRAFT FOR A LAWYER. Not to be sent as it stands.", "To: {buyer}\nFrom: {seller}, {seller_address}\nDate: {today}", "Subject: Notice for recovery of {amount} against invoice {invoice}",
                    "1. Our client {seller} supplied goods or services to you and issued invoice {invoice} dated {invoice_date}. The amount outstanding is {amount}.",
                    "2. The payment became due on {due_date} and is {overdue_phrase}. The Micro, Small and Medium Enterprises Development Act, 2006 requires payment within the agreed period, not exceeding forty-five days (Section 15), and provides for interest at three times the bank rate with monthly rests (Section 16).",
                    "3. Interest calculated up to {today} is {interest}.",
                    "4. You are called upon to pay the outstanding amount and the interest by {deadline}. Failing that, our client may refer the dispute to the Micro and Small Enterprises Facilitation Council under Section 18 of the Act, and claim interest and costs as the law allows.",
                    "5. If you dispute this, or have already paid, please reply in writing with the details before that date.",
                    "{signatory}\n{seller}"],
}


def _fmt_date(d: date) -> str:
    return d.strftime("%d %b %Y")


def _rs(x: float) -> str:
    return rs(x)


def template_hash(kind: str, tone: str) -> str:
    body = json.dumps({"p": _PARAS[kind], "open": _OPEN.get(tone), "ask": _ASK.get(tone)}, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()[:16]


def approvals() -> Dict[str, Any]:
    """{'reviewer', 'reviewed_on', 'templates': {'kind:tone': hash}} from DUECLOCK_NOTICE_APPROVALS, else nothing is approved."""
    path = os.environ.get("DUECLOCK_NOTICE_APPROVALS")
    if not path or not os.path.exists(path):
        return {"templates": {}}
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    return d if d.get("reviewer") and d.get("reviewed_on") else {"templates": {}}


def render(kind: str, tone: str, *, view: Dict[str, Any], supplier: Dict[str, Any], today: date, deadline_days: int = 15, signatory: str = "", seller_address: str = "") -> Dict[str, Any]:
    """view: the invoice view (clock, outstanding, buyer_name, invoice_number, invoice_date). Returns {text, sha256, status, missing, violations, blocked}."""
    if kind not in KINDS or tone not in TONES[kind]:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}; tone for {kind}: {', '.join(TONES.get(kind, ()))}")
    c = view["clock"]
    out = {"kind": kind, "tone": tone, "text": "", "sha256": "", "status": "draft", "missing": [], "violations": [], "blocked": None}
    if kind != "reminder":
        if not c["covered"]:
            out["blocked"] = "The Act's payment rules do not apply to this invoice (the supplier or buyer is not covered), so a demand under Sections 15 and 16 cannot be drafted."
        elif BLOCKING_FLAGS & set(c["review_flags"]):
            out["blocked"] = "The business profile is incomplete or the Udyam registration question is open; resolve it before a demand is drafted."
        elif c["overdue_days"] <= 0:
            out["blocked"] = "The invoice is not overdue, so there is nothing to demand yet."
    if view["outstanding"] <= 0:
        out["blocked"] = "Nothing is outstanding on this invoice."
    if out["blocked"]:
        return out
    deadline = today + timedelta(days=deadline_days)
    pay = supplier.get("upi_vpa")
    vals = {"seller": supplier.get("business_name") or "[Seller name]", "buyer": view["buyer_name"], "invoice": view["invoice_number"], "invoice_date": _fmt_date(date.fromisoformat(view["invoice_date"])),
            "due_date": _fmt_date(date.fromisoformat(c["due_date"])), "amount": _rs(view["outstanding"]), "interest": _rs(c["interest"]), "rate": f"{c['annual_interest_rate_pct']:.2f}%",
            "today": _fmt_date(today), "deadline": _fmt_date(deadline), "overdue_phrase": f"{counted(c['overdue_days'], 'day')} overdue" if c["overdue_days"] > 0 else "not yet overdue",
            "pay_to": f"UPI {pay}" if pay else "[Payment details]", "seller_address": seller_address or "[Seller address]", "signatory": signatory or "[Name and designation]"}
    vals["open"], vals["ask"] = _OPEN.get(tone, "").format(**vals), _ASK.get(tone, "").format(**vals)
    body = "\n\n".join(p.format(**vals) for p in _PARAS[kind])
    ap = approvals()
    approved = ap["templates"].get(f"{kind}:{tone}") == template_hash(kind, tone)
    head = (f"Reviewed template ({ap['reviewer']}, {ap['reviewed_on']}; template {template_hash(kind, tone)})" if approved else
            "DRAFT: this wording has not been reviewed by a lawyer. Read it fully and edit before use.")
    text = f"[{head}]\n\n{body}\n"
    out.update(text=text, status="approved" if approved else "draft", sha256=hashlib.sha256(text.encode()).hexdigest(), missing=sorted({p for p in ("[Seller name]", "[Seller address]", "[Name and designation]", "[Payment details]") if p in text}))
    out["violations"] = check_text(text, kind, view, supplier, today, deadline)
    if out["violations"]:
        out.update(text="", sha256="", blocked="The drafted text failed the safety checks and was withheld.")
    return out


def allowed_facts(view: Dict[str, Any], today: date, deadline: date) -> Dict[str, Any]:
    c = view["clock"]
    return {"amounts": [view["outstanding"], c["interest"], view["outstanding"] + c["interest"]], "dates": [_fmt_date(date.fromisoformat(view["invoice_date"])), view["invoice_date"], _fmt_date(date.fromisoformat(c["due_date"])), c["due_date"],
                                                                                                           _fmt_date(today), today.isoformat(), _fmt_date(deadline), deadline.isoformat()]}


def check_text(text: str, kind: str, view: Dict[str, Any], supplier: Dict[str, Any], today: date, deadline: Optional[date] = None) -> List[Dict[str, str]]:
    f = allowed_facts(view, today, deadline or today + timedelta(days=15))
    text = re.sub(r"^\[(DRAFT|Reviewed)[^\]]*\]\s*", "", text)                  # the status line DueClock adds is not part of the message
    return policy.check(text, kind=kind, seller=supplier.get("business_name") or "", amounts=f["amounts"], dates=f["dates"], needs_dispute_path=True)
