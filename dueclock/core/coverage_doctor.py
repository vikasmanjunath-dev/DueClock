"""Coverage doctor (F-066): why an invoice is, or is not, on the statutory clock, and what the owner can do about it.

Pure function over the engine's result and the supplier profile. It explains and points to the setting to change; it never decides a
legal question (those stay review flags until a reviewer rules, see rulings.py).
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional


def _f(code: str, level: str, title: str, why: str, fix: str, where: str = "") -> Dict[str, str]:
    return {"code": code, "level": level, "title": title, "why": why, "fix": fix, "where": where}


def diagnose(clock: Mapping[str, Any], supplier: Optional[Mapping[str, Any]]) -> List[Dict[str, str]]:
    sup = supplier or {}
    cov, flags = clock.get("coverage"), set(clock.get("review_flags") or [])
    out: List[Dict[str, str]] = []
    if cov == "NOT_COVERED_TRADER":
        out.append(_f("TRADER", "bad", "Seller is set as a trader",
                      "The payment rules protect micro and small manufacturers and service providers. A trader's sales are outside them, so there is no 15/45-day clock, no interest and no 43B(h) warning.",
                      "If you manufacture or provide services, change 'What you do' in Settings. If you really trade, only your own agreed terms apply.", "settings"))
    elif cov == "NOT_COVERED_SIZE":
        out.append(_f("SIZE", "bad", f"Seller is classed {str(sup.get('category') or '').title() or 'medium/large'}",
                      "Only Udyam-registered micro and small enterprises are covered. Medium and large sellers are outside the payment rules.",
                      "Check the category on your Udyam certificate. If it is micro or small, correct it in Settings.", "settings"))
    elif cov == "NOT_COVERED_REGISTRATION":
        out.append(_f("REGISTRATION", "bad", "Supply was made before your Udyam registration",
                      "A reviewer ruled that supplies before the registration date are not covered.",
                      "Check the registration date on your certificate. If it is wrong, correct it in Settings.", "settings"))
    elif cov == "UNKNOWN" or "SUPPLIER_PROFILE_INCOMPLETE" in flags:
        missing = [n for k, n in (("category", "category (micro/small/medium)"), ("activity", "what you do")) if str(sup.get(k) or "UNKNOWN").upper() == "UNKNOWN"]
        out.append(_f("PROFILE", "warn", "Business profile incomplete",
                      "Coverage cannot be decided, so no interest is shown.",
                      "Fill in: " + (", ".join(missing) or "your business profile") + ".", "settings"))
    if "REGISTRATION_DATE_MISSING" in flags:
        out.append(_f("REG_MISSING", "warn", "Registration date not recorded",
                      "The invoice is treated as covered, but whether you were registered when you supplied is unknown.",
                      "Enter the registration date from your Udyam certificate in Settings.", "settings"))
    if "REGISTERED_AFTER_SUPPLY" in flags:
        out.append(_f("REG_AFTER", "warn", "Invoice is older than your registration",
                      f"The clock started {clock.get('base_date')}, before the registration date in your profile. Whether such a supply is covered is a reviewer question; the invoice is still computed.",
                      "Check the date on your certificate. If it is right, expect this flag until the reviewer rules.", "settings"))
    if "ACCEPTANCE_DATE_IGNORED" in flags:
        out.append(_f("ACCEPT", "info", "An acceptance date exists but is not used",
                      "The clock starts at delivery (or invoice) date; whether acceptance should start it is an open reviewer question.",
                      "Nothing to do now; the number will update when the ruling is recorded."))
    if "AGREEMENT_CAPPED" in flags:
        out.append(_f("CAP", "warn", "Agreed days above 45 were capped",
                      "The law allows at most 45 days even with a written agreement.", "No action; the clock uses 45 days.", "agreement"))
    if "AGREEMENT_DAYS_INVALID" in flags:
        out.append(_f("DAYS", "warn", "Written agreement recorded without a number of days",
                      "With no valid number of days the 15-day rule is used.", "Record the agreed days (1 to 45) on the invoice.", "agreement"))
    if cov == "COVERED" and not clock.get("statutory_cap_days") is None and clock.get("effective_days") == 15 and "AGREEMENT_DAYS_INVALID" not in flags:
        out.append(_f("NO_AGREEMENT", "info", "15-day clock: no written agreement on record",
                      "Without a written agreement payment is due 15 days after delivery. A longer period (up to 45 days) needs a written agreement.",
                      "If you hold one, record it on the invoice with the agreed days.", "agreement"))
    for flag, title, why in (
        ("RATE_BEFORE_TABLE", "Bank rate unknown for this period", "The due date is earlier than the rate table, so the interest uses a placeholder rate."),
        ("RATE_TABLE_UNCONFIRMED", "Bank-rate table not fully confirmed", "Some rates are not yet verified against RBI notices, so interest may change slightly."),
        ("RATE_TABLE_STALE", "Bank-rate table not checked recently", "A newer RBI change may be missing."),
    ):
        if flag in flags:
            out.append(_f(flag, "info", title, why, "Nothing to do on your side; the DueClock team confirms rates."))
    if not out:
        out.append(_f("OK", "ok", "On the statutory clock", "Covered, with no open review flags.", ""))
    return out
