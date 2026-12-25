"""Evidence vault logic (F-011): what may be attached to an invoice, and an offline-verifiable bundle of it.

A bundle is a zip: ``files/``, ``manifest.json`` (every file's sha256, size, kind, who and when), ``manifest.sha256``, ``index.html`` (human
index) and, when given, ``certificate.json`` (the calculation certificate). ``verify_bundle`` needs nothing but the zip.

    python -m dueclock.core.evidence verify bundle.zip
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from datetime import datetime, timezone
from html import escape as e
from typing import Any, Dict, List, Optional, Sequence, Tuple

KINDS = ("POD", "EWAY_BILL", "PO", "AGREEMENT", "CORRESPONDENCE", "OTHER")
MAX_BYTES = 5 * 1024 * 1024
MAX_FILES_PER_INVOICE = 25
TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".txt": "text/plain",
         ".csv": "text/csv", ".json": "application/json", ".eml": "message/rfc822", ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
_MAGIC = {".pdf": b"%PDF", ".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".webp": b"RIFF", ".xlsx": b"PK", ".docx": b"PK"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean_filename(name: str) -> str:
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")
    if len(base) > 100:                                                  # shorten the name, never the extension (the type check reads it)
        stem, dot, ext = base.rpartition(".")
        base = (stem[:100 - len(ext) - 1] + "." + ext) if dot and len(ext) <= 8 else base[:100]
    return base or "file"


def validate(kind: str, filename: str, data: bytes) -> Tuple[str, str]:
    """Returns (safe filename, content type) or raises ValueError. Only a fixed list of non-executable types; magic bytes must match the extension."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    if not data:
        raise ValueError("file is empty")
    if len(data) > MAX_BYTES:
        raise ValueError(f"file is larger than {MAX_BYTES // (1024 * 1024)} MB")
    name = clean_filename(filename)
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in TYPES:
        raise ValueError("file type not allowed (pdf, png, jpg, webp, txt, csv, json, eml, xlsx, docx)")
    magic = _MAGIC.get(ext)
    if magic and not data.startswith(magic):
        raise ValueError(f"file content does not look like a {ext} file")
    return name, TYPES[ext]


def build_bundle(label: str, items: Sequence[Dict[str, Any]], certificate: Optional[Dict[str, Any]] = None, audit_head: Optional[Dict[str, Any]] = None,
                 created_at: Optional[str] = None) -> bytes:
    """items: id, kind, filename, sha256, size, uploaded_at, uploaded_by, note, data (bytes)."""
    entries: List[Dict[str, Any]] = []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, it in enumerate(items, 1):
            path = f"files/{n:02d}_{clean_filename(it['filename'])}"
            z.writestr(path, it["data"])
            entries.append({"path": path, "kind": it["kind"], "sha256": it["sha256"], "size": it["size"], "uploaded_at": it["uploaded_at"],
                            "uploaded_by": it["uploaded_by"], "note": it.get("note") or ""})
        manifest: Dict[str, Any] = {"schema": 1, "invoice": label, "created_at": created_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                    "files": entries, "audit_head": audit_head}
        if certificate is not None:
            cert_bytes = json.dumps(certificate, indent=2, sort_keys=True).encode()
            z.writestr("certificate.json", cert_bytes)
            manifest["certificate_sha256"] = sha256(cert_bytes)
        mbytes = json.dumps(manifest, indent=2, sort_keys=True).encode()
        z.writestr("manifest.json", mbytes)
        z.writestr("manifest.sha256", sha256(mbytes))
        rows = "".join(f"<tr><td>{e(x['kind'])}</td><td>{e(x['path'])}</td><td>{x['size']:,} bytes</td><td><code>{e(x['sha256'][:16])}…</code></td><td>{e(x['uploaded_at'])} by {e(x['uploaded_by'])}</td><td>{e(x['note'])}</td></tr>" for x in entries)
        z.writestr("index.html", "<!doctype html><meta charset='utf-8'><title>Evidence bundle</title><style>body{font:14px system-ui;margin:24px}td,th{padding:4px 10px;text-align:left;border-bottom:1px solid #ddd}</style>"
                   f"<h1>Evidence bundle: {e(label)}</h1><p>Created {e(manifest['created_at'])}. Check integrity with <code>python -m dueclock.core.evidence verify bundle.zip</code>.</p>"
                   f"<table><tr><th>Kind</th><th>File</th><th>Size</th><th>SHA-256</th><th>Added</th><th>Note</th></tr>{rows}</table>")
    return buf.getvalue()


def verify_bundle(data: bytes) -> Dict[str, Any]:
    problems: List[str] = []
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = set(z.namelist())
        mbytes = z.read("manifest.json")
        if sha256(mbytes) != z.read("manifest.sha256").decode().strip():
            problems.append("manifest.json was changed after the bundle was made")
        manifest = json.loads(mbytes)
    except (zipfile.BadZipFile, KeyError, ValueError) as ex:
        return {"ok": False, "files": 0, "problems": [f"not a valid evidence bundle ({type(ex).__name__})"]}
    listed = set()
    for f in manifest.get("files", []):
        listed.add(f["path"])
        if f["path"] not in names:
            problems.append(f"{f['path']} is missing")
        elif sha256(z.read(f["path"])) != f["sha256"]:
            problems.append(f"{f['path']} does not match its recorded hash")
    for extra in sorted(n for n in names if n.startswith("files/") and n not in listed):
        problems.append(f"{extra} is not in the manifest")
    cert_ok = None
    if "certificate_sha256" in manifest:
        if "certificate.json" not in names or sha256(z.read("certificate.json")) != manifest["certificate_sha256"]:
            problems.append("certificate.json is missing or changed")
        else:
            from .certificate import verify as verify_cert
            cert_ok = verify_cert(json.loads(z.read("certificate.json")))
            if not cert_ok["ok"]:
                problems.append("certificate does not recompute: " + cert_ok["problem"])
    return {"ok": not problems, "files": len(listed), "problems": problems, "certificate": cert_ok, "invoice": manifest.get("invoice")}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="evidence"); p.add_argument("command", choices=["verify"]); p.add_argument("path")
    a = p.parse_args(argv)
    res = verify_bundle(open(a.path, "rb").read())
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
