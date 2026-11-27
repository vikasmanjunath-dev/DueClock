"""Filing pack (F-059): everything about one buyer's overdue invoices, assembled so a practitioner can prepare an application to the
facilitation council (MSME recourse) or a legal notice without re-collecting the facts.

THIS IS NOT THE OFFICIAL APPLICATION FORM. The council's current format and the Samadhan portal fields change; a qualified practitioner must
map this dossier to them and decide whether and how to file. What the pack gives: the invoices and their statutory calculation (with a
recomputable certificate each), the evidence attached, every reminder sent and every buyer response, a readiness checklist that names what is
missing or still legally open, and hashes for every file so nothing can be altered unnoticed.

    python -m dueclock.core.filing_pack verify pack.zip
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import zipfile
from datetime import datetime, timezone
from html import escape as e
from typing import Any, Dict, List, Optional, Sequence

from .evidence import clean_filename, sha256

DELIVERY_EVIDENCE = ("POD", "EWAY_BILL")


def readiness(supplier: Optional[Dict[str, Any]], invoices: Sequence[Dict[str, Any]], open_rulings: Sequence[str]) -> List[Dict[str, str]]:
    """Gaps a practitioner would otherwise discover late. level: blocker (the claim is weak or unprovable without it) | check (look before filing)."""
    gaps: List[Dict[str, str]] = []
    sup = supplier or {}
    if not sup.get("udyam_number") and not sup.get("udyam_registration_date"):
        gaps.append({"level": "blocker", "item": "Udyam registration: no number or date on file; attach the Udyam certificate as evidence and complete the business profile."})
    elif not sup.get("udyam_registration_date"):
        gaps.append({"level": "check", "item": "Udyam registration date is missing from the profile (the engine flags REGISTRATION_DATE_MISSING)."})
    for inv in invoices:
        ev_kinds = {x["kind"] for x in inv["evidence"]}
        c = inv["certificate"]["result"]
        if not c["covered"]:
            gaps.append({"level": "blocker", "item": f"{inv['label']}: not on the statutory clock ({c['coverage']}); the payment-law remedy may not apply."})
        if not ev_kinds.intersection(DELIVERY_EVIDENCE):
            gaps.append({"level": "blocker", "item": f"{inv['label']}: no proof of delivery or e-way bill attached; delivery is what starts the clock."})
        if "PO" not in ev_kinds:
            gaps.append({"level": "check", "item": f"{inv['label']}: no purchase order attached."})
        if inv["certificate"]["inputs"]["invoice"]["has_written_agreement"] and "AGREEMENT" not in ev_kinds:
            gaps.append({"level": "blocker", "item": f"{inv['label']}: a written agreement is recorded ({c['effective_days']} days) but the agreement itself is not attached."})
        if not inv["reminders"]:
            gaps.append({"level": "check", "item": f"{inv['label']}: no reminder on record; councils usually expect the buyer to have been asked first."})
        if any(a["kind"] == "dispute" for a in inv["activity"]):
            gaps.append({"level": "check", "item": f"{inv['label']}: the buyer raised a dispute; read the reason and any reply first."})
        for f in c["review_flags"]:
            gaps.append({"level": "check", "item": f"{inv['label']}: review flag {f} (see Statutory_Rules in the product docs)."})
    if open_rulings:
        gaps.append({"level": "check", "item": "Legal questions still open in the interest calculation (the figures use defaults): " + ", ".join(open_rulings) + "."})
    return gaps


def _csv(rows: List[List[Any]], head: List[str]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(head)
    for r in rows:
        w.writerow(["'" + v if isinstance(v, str) and v and v[0] in "=+-@" else v for v in r])
    return buf.getvalue().encode("utf-8")


def build_pack(supplier: Optional[Dict[str, Any]], buyer: Dict[str, Any], invoices: Sequence[Dict[str, Any]], open_rulings: Sequence[str], audit_head: Optional[Dict[str, Any]],
               created_at: Optional[str] = None) -> bytes:
    """invoices: label, certificate (dict), evidence [{kind, filename, sha256, size, uploaded_at, uploaded_by, note, data}], reminders [{step, channel, status, sent_at}], activity [{at, kind, detail}]."""
    created = created_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    gaps = readiness(supplier, invoices, open_rulings)
    files: Dict[str, bytes] = {}
    rows, rem, act = [], [], []
    for n, inv in enumerate(invoices, 1):
        c, i = inv["certificate"]["result"], inv["certificate"]["inputs"]["invoice"]
        files[f"certificates/{n:02d}_{clean_filename(inv['label'])}.json"] = json.dumps(inv["certificate"], indent=2, sort_keys=True).encode()
        for k, ev in enumerate(inv["evidence"], 1):
            files[f"evidence/{n:02d}/{k:02d}_{clean_filename(ev['filename'])}"] = ev["data"]
        rows.append([inv["label"], i["invoice_date"], i["delivery_date"] or "", i.get("original_amount") or "", i["outstanding"], c["due_date"], c["overdue_days"], c["interest"],
                     c["annual_interest_rate_pct"], "; ".join(c["review_flags"]), len(inv["evidence"])])
        rem += [[inv["label"], r["step"], r.get("channel") or "", r.get("status") or "", r.get("sent_at") or ""] for r in inv["reminders"]]
        act += [[inv["label"], a["at"], a["kind"], a["detail"]] for a in inv["activity"]]
    files["invoices.csv"] = _csv(rows, ["invoice", "invoice_date", "delivery_date", "invoice_amount", "outstanding", "due_date", "days_overdue", "interest_inr", "interest_rate_pct", "review_flags", "evidence_files"])
    files["reminders.csv"] = _csv(rem, ["invoice", "step", "channel", "status", "sent_at"])
    files["buyer_activity.csv"] = _csv(act, ["invoice", "at", "kind", "detail"])
    total_p = sum(i["certificate"]["inputs"]["invoice"]["outstanding"] for i in invoices)
    total_i = sum(i["certificate"]["result"]["interest"] for i in invoices)
    sup = supplier or {}
    gap_html = "".join(f"<li><b>{e(g['level'])}</b>: {e(g['item'])}</li>" for g in gaps) or "<li>No gaps found by the automatic checks.</li>"
    files["cover.html"] = (
        "<!doctype html><meta charset='utf-8'><title>Filing pack</title><style>body{font:14px/1.5 system-ui;max-width:820px;margin:24px auto;padding:0 16px}td,th{padding:4px 10px;border-bottom:1px solid #ddd;text-align:left}"
        ".warn{border:2px solid #c77d00;background:#fff8e6;padding:10px}</style>"
        f"<h1>Filing pack: {e(buyer['name'])}</h1><p>Prepared {e(created)} for <b>{e(sup.get('business_name') or 'the supplier')}</b> "
        f"(Udyam {e(sup.get('udyam_number') or 'number not recorded')}, registered {e(sup.get('udyam_registration_date') or 'date not recorded')}).</p>"
        "<p class='warn'><b>This is a fact dossier, not the official application form.</b> A qualified practitioner must map it to the facilitation council's current format and decide whether to file. "
        "Interest is computed under the rules as implemented, with the legal questions listed below still open.</p>"
        f"<h2>Summary</h2><p>{len(invoices)} overdue invoice(s); principal outstanding Rs {total_p:,.2f}; computed interest Rs {total_i:,.2f}.</p>"
        "<table><tr><th>Invoice</th><th>Due</th><th>Days overdue</th><th>Outstanding</th><th>Interest</th><th>Evidence</th></tr>"
        + "".join(f"<tr><td>{e(r[0])}</td><td>{e(str(r[5]))}</td><td>{r[6]}</td><td>Rs {float(r[4]):,.2f}</td><td>Rs {float(r[7]):,.2f}</td><td>{r[10]}</td></tr>" for r in rows) + "</table>"
        f"<h2>Readiness checklist</h2><ul>{gap_html}</ul>"
        "<h2>Contents</h2><p><code>invoices.csv</code>, <code>reminders.csv</code>, <code>buyer_activity.csv</code>, <code>certificates/</code> (each recomputes offline), <code>evidence/</code>, "
        "<code>manifest.json</code> with a SHA-256 for every file. Check integrity: <code>python -m dueclock.core.filing_pack verify pack.zip</code>.</p>").encode()
    files["README.txt"] = ("Filing pack. Not the official application form; see cover.html for the readiness checklist.\nVerify: python -m dueclock.core.filing_pack verify pack.zip\n").encode()
    manifest = {"schema": 1, "created_at": created, "buyer": buyer["name"], "invoices": [i["label"] for i in invoices], "audit_head": audit_head,
                "gaps": gaps, "files": {p: {"sha256": sha256(d), "size": len(d)} for p, d in sorted(files.items())}}
    mbytes = json.dumps(manifest, indent=2, sort_keys=True).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p, d in files.items():
            z.writestr(p, d)
        z.writestr("manifest.json", mbytes)
        z.writestr("manifest.sha256", sha256(mbytes))
    return buf.getvalue()


def verify_pack(data: bytes) -> Dict[str, Any]:
    problems: List[str] = []
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = set(z.namelist())
        mbytes = z.read("manifest.json")
        if sha256(mbytes) != z.read("manifest.sha256").decode().strip():
            problems.append("manifest.json was changed after the pack was made")
        manifest = json.loads(mbytes)
    except (zipfile.BadZipFile, KeyError, ValueError) as ex:
        return {"ok": False, "files": 0, "problems": [f"not a valid filing pack ({type(ex).__name__})"]}
    for p, meta in manifest.get("files", {}).items():
        if p not in names:
            problems.append(f"{p} is missing")
        elif sha256(z.read(p)) != meta["sha256"]:
            problems.append(f"{p} does not match its recorded hash")
    for extra in sorted(names - set(manifest.get("files", {})) - {"manifest.json", "manifest.sha256"}):
        problems.append(f"{extra} is not in the manifest")
    from .certificate import verify as verify_cert
    certs = [p for p in names if p.startswith("certificates/")]
    for p in certs:
        v = verify_cert(json.loads(z.read(p)))
        if not v["ok"]:
            problems.append(f"{p} does not recompute: {v['problem']}")
    return {"ok": not problems, "files": len(manifest.get("files", {})), "certificates": len(certs), "blockers": sum(1 for g in manifest.get("gaps", []) if g["level"] == "blocker"), "problems": problems}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="filing_pack"); p.add_argument("command", choices=["verify"]); p.add_argument("path")
    r = verify_pack(open(p.parse_args(argv).path, "rb").read())
    print(json.dumps(r, indent=2))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
