"""Reads fields out of an uploaded purchase order, delivery challan, agreement or proof of delivery (F-036). Text only, no OCR and no model: it reads
the text layer of a PDF (when the optional ``pypdf`` package is installed) or a plain-text file, finds labelled fields with fixed patterns, scores each by how it
was found and checked, and compares them with what Tally sent. Nothing changes by itself: findings are prompts to look, and the one thing a person can apply
(credit days from a signed agreement) waits in a review queue. A scanned image or a PDF without text is refused with a plain reason: that needs OCR, which is not built.
"""
from __future__ import annotations
from .money import rs

import re
from datetime import date
from io import BytesIO
from typing import Any, Dict, List, Optional

from . import gstin as GS

MAX_TEXT = 200_000
MAX_PAGES = 30
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_DATE = (r"(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th)?[ -](?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[ -,]*\d{2,4})")


def to_text(data: bytes, filename: str) -> str:
    if filename.lower().endswith(".pdf") or data[:5] == b"%PDF-":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError("reading PDFs needs the optional 'pypdf' package on the server")
        try:
            pages = PdfReader(BytesIO(data)).pages
            count = len(pages)
            text = "\n".join((p.extract_text() or "") for p in pages) if count <= MAX_PAGES else ""
        except Exception:                                                      # noqa: BLE001 - damaged or encrypted file
            raise ValueError("this PDF could not be read (damaged or password-protected)") from None
        if count > MAX_PAGES or len(text) > MAX_TEXT:            # reading only the first part would silently lose the rest
            raise ValueError(f"this PDF is too long to read in full ({count} pages; the limit is {MAX_PAGES} pages and {MAX_TEXT:,} characters): split it and upload the parts")
        if len(re.sub(r"\s", "", text)) < 20:
            raise ValueError("this looks like a scan with no text in it: reading images needs OCR, which is not built; type the details in instead")
        return text
    if data[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1") or data[:3] == b"\xff\xd8\xff":
        raise ValueError("this is an image: reading images needs OCR, which is not built; type the details in instead")
    try:
        return data.decode("utf-8-sig")[:MAX_TEXT]
    except UnicodeDecodeError:
        raise ValueError("this file is not text or a PDF with a text layer") from None


def parse_date(s: str) -> Optional[str]:
    s = s.strip().lower().replace(",", " ")
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.match(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})$", s)
        if m:
            d, mo, y = map(int, m.groups())
        else:
            m = re.match(r"^(\d{1,2})(?:st|nd|rd|th)?[ -]+([a-z]{3})[a-z]*[ -]+(\d{2,4})$", s)
            if not m or m.group(2) not in _MONTHS:
                return None
            d, mo, y = int(m.group(1)), _MONTHS[m.group(2)], int(m.group(3))
    y += 2000 if y < 100 else 0
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def _f(name: str, value: Any, conf: float, snippet: str, **extra: Any) -> Dict[str, Any]:
    return {"name": name, "value": value, "confidence": round(conf, 2), "snippet": " ".join(snippet.split())[:120], **extra}


def _first(rx: str, text: str) -> Optional["re.Match[str]"]:
    return re.search(rx, text, re.I)


def doc_type(text: str) -> Dict[str, Any]:
    low = text.lower()
    for kind, words in (("delivery_challan", ("delivery challan", "delivery note", "challan no")), ("purchase_order", ("purchase order", "p.o. no", "po no")),
                        ("agreement", ("agreement", "terms and conditions", "payment terms")), ("proof_of_delivery", ("proof of delivery", "lr no", "lorry receipt", "goods received"))):
        hit = next((w for w in words if w in low), None)
        if hit:
            return _f("document_type", kind, 0.8, hit)
    return _f("document_type", "unknown", 0.2, "")


def parse(text: str) -> List[Dict[str, Any]]:
    fields = [doc_type(text)]
    for name, rx in (("invoice_number", r"invoice\s*(?:no\.?|number|#)\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9/_.\-]{0,39})"), ("po_number", r"(?:purchase order|p\.?o\.?)\s*(?:no\.?|number|#)\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9/_.\-]{0,39})"),
                     ("challan_number", r"(?:delivery\s+)?challan\s*(?:no\.?|number|#)\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9/_.\-]{0,39})")):
        m = _first(rx, text)
        if m:
            fields.append(_f(name, m.group(1).rstrip(".-/"), 0.85, m.group(0)))
    for name, label in (("invoice_date", r"invoice\s*date"), ("po_date", r"(?:po|purchase order)\s*date"), ("delivery_date", r"(?:date of delivery|delivery date|delivered on|received on|date of receipt|goods received on)")):
        m = _first(label + r"\s*[:\-]?\s*" + _DATE, text)
        d = parse_date(m.group(1)) if m else None
        if d:
            fields.append(_f(name, d, 0.85, m.group(0)))
    seen = set()
    for m in re.finditer(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b", text):
        g = m.group(1)
        if g in seen:
            continue
        seen.add(g)
        ok = GS.check(g)["ok"]
        fields.append(_f("gstin", g, 0.9 if ok else 0.3, text[max(0, m.start() - 25):m.end()], checksum_ok=ok))
    m = _first(r"(?:grand\s+total|total\s+amount|invoice\s+(?:value|total)|net\s+payable)\s*[:\-]?\s*(?:rs\.?|inr|₹)?\s*([0-9][0-9,]*(?:\.\d{1,2})?)", text)
    if m:
        try:
            fields.append(_f("total_amount", round(float(m.group(1).replace(",", "")), 2), 0.8, m.group(0)))
        except ValueError:
            pass
    for rx, conf in ((r"(?:credit period|payment terms?|payable|payment)[^.\n]{0,40}?(?:within|in|net|of)\s*(\d{1,3})\s*days", 0.8), (r"\bnet\s*(\d{1,3})\b", 0.6)):
        m = _first(rx, text)
        if m and 0 < int(m.group(1)) <= 365:
            fields.append(_f("credit_days", int(m.group(1)), conf, m.group(0)))
            break
    m = _first(r"(received (?:the above )?(?:goods )?in good (?:condition|order)|goods received|received with thanks)", text)
    if m:
        fields.append(_f("receipt_stamp_text", True, 0.6, m.group(0)))
    return fields


def compare(fields: List[Dict[str, Any]], inv: Dict[str, Any], buyer: Dict[str, Any]) -> List[Dict[str, str]]:
    """Prompts to look at, never verdicts. ``inv`` is the stored invoice row, ``buyer`` the buyer row."""
    by: Dict[str, List[Dict[str, Any]]] = {}
    for f in fields:
        by.setdefault(f["name"], []).append(f)
    out: List[Dict[str, str]] = []

    def add(code: str, text: str) -> None:
        out.append({"code": code, "text": text})
    for f in by.get("invoice_number", []):
        if f["value"].strip().lower() != str(inv["invoice_number"]).strip().lower():
            add("INVOICE_NUMBER_DIFFERS", f"The document says invoice {f['value']}; Tally has {inv['invoice_number']}.")
    for f in by.get("total_amount", []):
        tally = inv["amount_paise"] / 100
        if abs(f["value"] - tally) > 1:
            add("AMOUNT_DIFFERS", f"The document total is {rs(f['value'])}; Tally has {rs(tally)}.")
    bg = (buyer.get("gstin") or "").upper()
    gs = [f["value"] for f in by.get("gstin", []) if f.get("checksum_ok")]
    if bg and gs and bg not in gs:
        add("BUYER_GSTIN_NOT_FOUND", f"The buyer's GSTIN in DueClock ({bg}) does not appear in the document (found {', '.join(gs)}).")
    for f in by.get("gstin", []):
        if not f.get("checksum_ok"):
            add("GSTIN_INVALID_IN_DOCUMENT", f"{f['value']} in the document fails the GSTIN check digit: it may be mistyped or misread.")
    for f in by.get("delivery_date", []):
        if f["value"] < str(inv["invoice_date"]):
            add("DELIVERY_BEFORE_INVOICE", f"The document shows delivery on {f['value']}, before the invoice date {inv['invoice_date']}.")
        td = inv.get("delivery_date")
        if td and f["value"] != td:
            add("DELIVERY_DATE_DIFFERS", f"The document shows delivery on {f['value']}; Tally has {td}. The date the buyer accepted the goods starts the statutory clock: check which is right.")
    for f in by.get("credit_days", []):
        if f["value"] > 45:
            add("CREDIT_DAYS_OVER_45", f"The document gives {f['value']} days; section 15 of the MSMED Act caps an agreed period at 45 days, so the clock uses 45.")
    return out


def proposal(fields: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The one thing a person may apply: credit days from an agreement. Capped at 45 as the Act allows; applying it says a signed written agreement exists."""
    kind = next((f["value"] for f in fields if f["name"] == "document_type"), "unknown")
    days = next((f["value"] for f in fields if f["name"] == "credit_days"), None)
    if kind == "agreement" and days:
        return {"kind": "agreement_days", "days": min(int(days), 45), "stated_days": int(days)}
    return None
