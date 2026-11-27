"""UPI pay link, QR code and payment reference (F-018). Money goes straight to the seller's own UPI ID; we never hold or move it.

Every payment link carries a short reference (``DC`` + 6 hex) derived from the tenant and invoice. It is put in the UPI note and transaction
reference, so when the credit shows up in a bank statement the matcher can tie it to the invoice without guessing (matching.py).
"""
from __future__ import annotations

import hashlib
import re
from typing import Optional
from urllib.parse import quote, urlencode

_PAYREF = re.compile(r"(?<![A-Z0-9])DC[0-9A-F]{6}(?![A-Z0-9])")
_VPA = re.compile(r"^[A-Za-z0-9.\-_]{2,64}@[A-Za-z][A-Za-z0-9]{1,20}$")


def payref(tenant_id: str, invoice_id: str) -> str:
    return "DC" + hashlib.sha256(f"{tenant_id}|{invoice_id}".encode()).hexdigest()[:6].upper()


def extract_payref(narration: Optional[str]) -> Optional[str]:
    m = _PAYREF.search((narration or "").upper().replace("-", " ").replace("/", " ").replace("_", " "))
    return m.group(0) if m else None


def upi_uri(vpa: str, payee: str, amount: float, ref: str, note: str = "") -> Optional[str]:
    """``upi://pay`` deep link. None when the VPA is not valid or there is nothing to pay."""
    if not vpa or not _VPA.match(vpa) or amount <= 0:
        return None
    note = (f"{note} {ref}".strip() if ref not in note else note)[:50]
    return "upi://pay?" + urlencode({"pa": vpa, "pn": payee[:60], "am": f"{amount:.2f}", "cu": "INR", "tr": ref, "tn": note}, quote_via=quote)


def qr_svg(uri: str, label: str = "UPI payment QR code") -> str:
    """Inline SVG (no external image, so the page's strict CSP stays intact)."""
    import segno
    svg = segno.make(uri, error="m", micro=False).svg_inline(scale=4, border=2, dark="#000", light="#fff", title=label, svgclass="qr", omitsize=False)
    return svg.replace("<svg ", f'<svg role="img" aria-label="{label.replace(chr(34), "")}" ', 1)
