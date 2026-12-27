"""Signed calculation certificate (F-014): one invoice's numbers with everything needed to recompute them elsewhere.

The certificate embeds the invoice and supplier facts, the as-of date, the exact bank-rate rows used and the reviewer rulings in force, plus the
engine's result and trace. ``content_hash`` (sha256) detects any edit; ``signature`` (HMAC with the server secret) says it came from this server.
``verify`` recomputes the result from the embedded inputs on any machine, with no database and no network.

    python -m dueclock.core.certificate verify cert.json [--secret-file path]
"""
from __future__ import annotations
from .money import rs

import argparse
import hashlib
import hmac
import json
import sys
from datetime import date, datetime, timezone
from typing import Any, Dict, Optional

from .adjustments import Adjustment
from .clock import ENGINE_VERSION, InvoiceFacts, SupplierFacts, evaluate
from .rates import RateTable
from .rulings import Rulings
from .tokens import same

SCHEMA = 1


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")


def _iso(d: Optional[date]) -> Optional[str]:
    return d.isoformat() if d else None


def _d(t: Optional[str]) -> Optional[date]:
    return date.fromisoformat(t) if t else None


def build(label: str, invoice: InvoiceFacts, supplier: SupplierFacts, as_of: date, rates: RateTable, rulings: Rulings,
          secret: Optional[bytes] = None, issued_at: Optional[str] = None) -> Dict[str, Any]:
    result = evaluate(invoice, supplier, as_of, rates, rulings=rulings)
    cert: Dict[str, Any] = {
        "schema": SCHEMA, "issued_at": issued_at or datetime.now(timezone.utc).isoformat(timespec="seconds"), "label": label, "engine_version": ENGINE_VERSION,
        "inputs": {
            "invoice": {"invoice_date": _iso(invoice.invoice_date), "delivery_date": _iso(invoice.delivery_date), "acceptance_date": _iso(invoice.acceptance_date),
                        "outstanding": invoice.outstanding, "has_written_agreement": invoice.has_written_agreement, "agreed_credit_days": invoice.agreed_credit_days,
                        "original_amount": invoice.original_amount,
                        "adjustments": [{"kind": a.kind, "on": a.on.isoformat(), "amount": a.amount, "approximate": a.approximate} for a in invoice.adjustments]},
            "supplier": {"category": supplier.category, "activity": supplier.activity, "udyam_registration_date": _iso(supplier.udyam_registration_date)},
            "as_of": as_of.isoformat(),
        },
        "rate_table": json.loads(rates.to_json()),
        "rulings": json.loads(rulings.to_json()),
        "result": result.to_dict(),
    }
    cert["content_hash"] = hashlib.sha256(_canon(cert)).hexdigest()
    if secret:
        cert["signature"] = hmac.new(secret, cert["content_hash"].encode(), hashlib.sha256).hexdigest()
    return cert


def verify(cert: Dict[str, Any], secret: Optional[bytes] = None) -> Dict[str, Any]:
    body = {k: v for k, v in cert.items() if k not in ("content_hash", "signature")}
    hash_ok = hashlib.sha256(_canon(body)).hexdigest() == cert.get("content_hash")
    sig = "absent"
    if cert.get("signature"):
        sig = "unchecked (no secret given)" if not secret else ("valid" if same(
            hmac.new(secret, str(cert.get("content_hash")).encode(), hashlib.sha256).hexdigest(), str(cert["signature"])) else "INVALID")
    try:
        i, s = cert["inputs"]["invoice"], cert["inputs"]["supplier"]
        adjs = tuple(Adjustment(a["kind"], _d(a["on"]), a["amount"], a.get("approximate", False)) for a in i.get("adjustments", []))
        inv = InvoiceFacts(_d(i["invoice_date"]), i["outstanding"], _d(i["delivery_date"]), _d(i["acceptance_date"]), i["has_written_agreement"], i["agreed_credit_days"],
                           i.get("original_amount"), adjs)
        sup = SupplierFacts(s["category"], s["activity"], _d(s["udyam_registration_date"]))
        rates = RateTable.from_json(json.dumps(cert["rate_table"]))
        rl = Rulings.from_json(json.dumps(cert["rulings"]))
        again = evaluate(inv, sup, date.fromisoformat(cert["inputs"]["as_of"]), rates, rulings=rl).to_dict()
    except Exception as e:                       # a malformed certificate is a failed verification, not a crash
        return {"ok": False, "hash_ok": hash_ok, "recomputed": False, "signature": sig, "engine_changed": False, "problem": f"cannot recompute: {type(e).__name__}"}
    want = cert.get("result", {})
    differs = [k for k in want if want[k] != again.get(k) and k not in ("engine_version",)]
    engine_changed = cert.get("engine_version") != ENGINE_VERSION
    recomputed = not differs
    ok = hash_ok and sig != "INVALID" and recomputed
    problem = ""
    if not hash_ok:
        problem = "the certificate was edited after it was issued"
    elif sig == "INVALID":
        problem = "the signature does not match: not issued by this server"
    elif not recomputed:
        problem = ("the engine has changed since issue (" + cert.get("engine_version", "?") + " -> " + ENGINE_VERSION + "); fields that now differ: " if engine_changed
                   else "the result does not follow from the inputs; fields that differ: ") + ", ".join(differs)
    return {"ok": ok, "hash_ok": hash_ok, "recomputed": recomputed, "signature": sig, "engine_changed": engine_changed, "problem": problem}


def render_html(cert: Dict[str, Any]) -> str:
    from html import escape as e
    from .explain import FLAG_TEXT
    from .polish import readable_dates
    r, i, s = cert["result"], cert["inputs"]["invoice"], cert["inputs"]["supplier"]
    rows = [("Invoice", cert["label"]), ("As of", cert["inputs"]["as_of"]), ("Supplier", f"{s['category'].title()} / {s['activity'].title()} (registered {s['udyam_registration_date'] or 'unknown'})"),
            ("Invoice date", i["invoice_date"]), ("Delivery date", i["delivery_date"] or "not recorded"), ("Outstanding", rs(i['outstanding'])),
            ("Written agreement", f"{'yes' if i['has_written_agreement'] else 'no'}; agreed days {i['agreed_credit_days']}"),
            ("Recorded adjustments", "; ".join(f"{a['kind'].replace('_', ' ')} {rs(a['amount'])} on {a['on']}{' (date approximate)' if a['approximate'] else ''}" for a in i.get("adjustments", [])) or "none"),
            ("Coverage", r["coverage"].replace("_", " ").capitalize()), ("Clock starts", r["base_date"]), ("Due date", f"{r['due_date']} ({r['effective_days']} days)"),
            ("Days overdue", str(r["overdue_days"])), ("Interest rate", f"{r['annual_interest_rate_pct']}% a year (3x bank rate), monthly rests"),
            ("Interest", rs(r['interest'] + (r.get('settled_interest') or 0))), ("Open points", " ".join(FLAG_TEXT.get(f, f.replace("_", " ").capitalize() + ".") for f in r["review_flags"]) or "none"),
            ("Reviewer rulings", cert["rulings"].get("ref") or "none recorded (open questions stay flagged)")]
    trace = "".join(f"<li>{e(t)}</li>" for t in r["trace"])
    return readable_dates("<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Calculation certificate</title><style>body{font:14px/1.5 system-ui,sans-serif;max-width:760px;margin:24px auto;padding:0 16px}"
            "td,th{padding:4px 12px 4px 0;vertical-align:top;text-align:left}code{word-break:break-all;font-size:12px}@media print{body{margin:0}}</style></head><body><main>"
            f"<h1>Calculation certificate</h1><table aria-label='Calculation certificate'>{''.join(f'<tr><th scope=row>{e(k)}</th><td>{e(str(v))}</td></tr>' for k, v in rows)}</table>"
            f"<h2>How it was worked out</h2><ol>{trace}</ol><p>Engine {e(cert['engine_version'])}; issued {e(cert['issued_at'])}.</p>"
            f"<p>Integrity hash<br><code>{e(cert['content_hash'])}</code></p>"
            "<p>To check this certificate on any computer: <code>python -m dueclock.core.certificate verify certificate.json</code> (the JSON copy holds every input, including the bank-rate rows).</p></main></body></html>")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="certificate")
    p.add_argument("command", choices=["verify"]); p.add_argument("path"); p.add_argument("--secret-file")
    a = p.parse_args(argv)
    secret = open(a.secret_file, "rb").read() if a.secret_file else None
    res = verify(json.load(open(a.path, encoding="utf-8")), secret)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
