"""Delivery-date proof from an e-way bill or e-invoice file (F-012): read the dates in the file the owner downloaded from the GST portal and compare them with Tally.

The statutory clock starts on delivery, so a delivery date that the transport papers contradict is worth a look. What the files show is dispatch, not delivery:
the e-way bill date is when goods began moving and a transporter's document date is when they were handed over. So this module can prove a delivery date is
IMPOSSIBLE (before dispatch) or unsupported, and can suggest a date when Tally has none; it never proves the goods arrived.

Field names follow the public NIC e-way bill and e-invoice (IRN) schemas as documented; they have not been checked against a live portal export, so the parser
accepts several spellings and reports what it could not read rather than guessing. Nothing here calls the GST portal.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional

_DATE_FORMATS = ("%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %I:%M %p", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d-%m-%Y %I:%M %p", "%d-%m-%Y %H:%M", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%d-%b-%Y")
KINDS = {
    "EWB_DELIVERY_BEFORE_DISPATCH": "Tally's delivery date is before the e-way bill was generated, so the goods cannot have been delivered then.",
    "EWB_DOC_DATE_DIFFERS": "The invoice date on the e-way bill differs from the invoice date in Tally.",
    "EWB_BUYER_GSTIN_DIFFERS": "The buyer's GSTIN on the e-way bill differs from the one in Tally.",
}


def parse_date(v: Any) -> Optional[date]:
    s = re.sub(r"\s+", " ", str(v or "")).strip().upper()
    for f in _DATE_FORMATS:
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            continue
    return None


def _get(d: Dict[str, Any], *names: str) -> Any:
    low = {k.lower(): v for k, v in d.items()}
    for n in names:
        if n.lower() in low and low[n.lower()] not in (None, ""):
            return low[n.lower()]
    return None


@dataclass
class Doc:
    source: str                         # "eway_bill" or "e_invoice"
    doc_no: str
    doc_date: Optional[date]
    ewb_no: Optional[str] = None
    ewb_date: Optional[date] = None
    valid_upto: Optional[date] = None
    to_gstin: Optional[str] = None
    from_gstin: Optional[str] = None
    transport_dates: List[date] = field(default_factory=list)
    unread: List[str] = field(default_factory=list)


def _one(d: Dict[str, Any]) -> Optional[Doc]:
    if not isinstance(d, dict):
        return None
    dd = _get(d, "DocDtls")
    if isinstance(dd, dict):                                           # e-invoice (IRN) layout
        ewb = _get(d, "EwbDtls") if isinstance(_get(d, "EwbDtls"), dict) else {}
        doc = Doc("e_invoice", str(_get(dd, "No") or "").strip(), parse_date(_get(dd, "Dt")), to_gstin=_get(_get(d, "BuyerDtls") or {}, "Gstin"), from_gstin=_get(_get(d, "SellerDtls") or {}, "Gstin"))
        td = parse_date(_get(ewb, "TransDocDt"))
        if td:
            doc.transport_dates.append(td)
        if not doc.doc_no:
            doc.unread.append("DocDtls.No")
        return doc
    no = _get(d, "docNo", "docNumber", "invoiceNo")
    if no is None and _get(d, "ewbNo", "ewayBillNo") is None:
        return None
    doc = Doc("eway_bill", str(no or "").strip(), parse_date(_get(d, "docDate", "invoiceDate")), ewb_no=str(_get(d, "ewbNo", "ewayBillNo") or "") or None,
              ewb_date=parse_date(_get(d, "ewayBillDate", "ewbDate", "generatedDate")), valid_upto=parse_date(_get(d, "validUpto", "validTill")),
              to_gstin=_get(d, "toGstin", "toGSTIN"), from_gstin=_get(d, "fromGstin", "fromGSTIN"))
    for v in (_get(d, "VehiclListDetails", "vehicleListDetails", "vehicleDetails") or []):
        for k in ("transDocDate", "enteredDate", "transDocDt"):
            dt = parse_date(_get(v, k)) if isinstance(v, dict) else None
            if dt:
                doc.transport_dates.append(dt)
    td = parse_date(_get(d, "transDocDate"))
    if td:
        doc.transport_dates.append(td)
    for name, val in (("docNo", doc.doc_no), ("docDate", doc.doc_date), ("ewayBillDate", doc.ewb_date)):
        if not val:
            doc.unread.append(name)
    return doc


def parse(text: str) -> List[Doc]:
    """All e-way bills or e-invoices in a JSON file (one object, a list, or a bulk file with ``billLists``). Raises ValueError when it is not JSON."""
    try:
        data = json.loads(text)
    except ValueError:
        raise ValueError("not a JSON file")
    items = data if isinstance(data, list) else (data.get("billLists") or data.get("ewayBills") or data.get("data") or [data]) if isinstance(data, dict) else []
    docs = [d for d in (_one(i) for i in items) if d]
    if not docs:
        raise ValueError("no e-way bill or e-invoice found in the file")
    return docs


def norm(no: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (no or "").lower())


def match(docs: List[Doc], invoice_number: str) -> Optional[Doc]:
    hits = [d for d in docs if norm(d.doc_no) == norm(invoice_number)]
    return hits[0] if len(hits) == 1 else None


def compare(inv: Dict[str, Any], doc: Doc) -> List[Dict[str, str]]:
    """inv: invoice_date, delivery_date (ISO or None), buyer_gstin. Findings: [{code, level, text}]."""
    out: List[Dict[str, str]] = []
    idate = date.fromisoformat(inv["invoice_date"])
    dlv = date.fromisoformat(inv["delivery_date"]) if inv.get("delivery_date") else None
    if doc.doc_date and doc.doc_date != idate:
        out.append({"code": "EWB_DOC_DATE_DIFFERS", "level": "check", "text": f"The e-way bill says the invoice is dated {doc.doc_date.isoformat()}; Tally says {idate.isoformat()}."})
    dispatch = doc.ewb_date or (min(doc.transport_dates) if doc.transport_dates else None)
    if dlv and dispatch and dlv < dispatch:
        out.append({"code": "EWB_DELIVERY_BEFORE_DISPATCH", "level": "problem", "text": f"Tally shows delivery on {dlv.isoformat()}, but the goods were dispatched on {dispatch.isoformat()} per the e-way bill."})
    if not dlv and dispatch:
        out.append({"code": "EWB_SUGGESTS_DISPATCH", "level": "info", "text": f"Tally has no delivery date. Dispatch was on {dispatch.isoformat()}; delivery was on or after that. Ask the buyer or the transporter for the delivery date."})
    if doc.to_gstin and inv.get("buyer_gstin") and doc.to_gstin.strip().upper() != inv["buyer_gstin"].strip().upper():
        out.append({"code": "EWB_BUYER_GSTIN_DIFFERS", "level": "check", "text": f"The e-way bill is addressed to GSTIN {doc.to_gstin}; Tally has {inv['buyer_gstin']}."})
    return out


_D = r"(\d{1,2}[/-]\d{1,2}[/-]\d{4}(?:\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AaPp][Mm])?)?)"
_G = r"([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z])"


def parse_printed(text: str) -> List[Doc]:
    """The text of a printed or PDF e-way bill (the portal's print view), read by its labels. One document, or ValueError when no e-way bill number and no document number is found.
    Label wording is taken from the printed form as commonly seen, not checked against every portal version: what cannot be read is listed in ``unread``, never guessed."""
    t = re.sub(r"[ \t]+", " ", text.replace("\u00a0", " "))
    find = lambda rx: (re.search(rx, t, re.I) or [None, None])[1]
    ewb = find(r"e-?\s*way\s*bill\s*(?:no|number)\.?\s*[:\-]?\s*(\d[\d ]{9,16}\d)")
    doc_no = find(r"(?:doc(?:ument)?\.?\s*(?:no|number)|invoice\s*(?:no|number))\.?\s*(?:&\s*date)?\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9/\-._]*)")
    doc_date = find(r"doc(?:ument)?\.?\s*date\s*[:\-]?\s*" + _D) or find(r"invoice\s*date\s*[:\-]?\s*" + _D)
    if not doc_date and doc_no:
        doc_date = find(re.escape(doc_no) + r"\s*[-,/]?\s*" + _D)
    if not ewb and not doc_no:
        raise ValueError("no e-way bill number or document number found in this text")
    doc = Doc("eway_bill_pdf", (doc_no or "").strip(), parse_date(doc_date), ewb_no=re.sub(r"\s", "", ewb) if ewb else None,
              ewb_date=parse_date(find(r"generated\s*(?:date|on)?\s*[:\-]?\s*" + _D)), valid_upto=parse_date(find(r"valid\s*(?:upto|till|until)\s*[:\-]?\s*" + _D)),
              to_gstin=find(r"gstin\s*of\s*(?:recipient|consignee|buyer)\s*[:\-]?\s*" + _G), from_gstin=find(r"gstin\s*of\s*(?:supplier|consignor|seller)\s*[:\-]?\s*" + _G))
    for name, val in (("document number", doc.doc_no), ("document date", doc.doc_date), ("generated date", doc.ewb_date)):
        if not val:
            doc.unread.append(name)
    return [doc]
