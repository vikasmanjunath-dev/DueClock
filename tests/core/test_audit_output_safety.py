"""Hostile text typed into Tally (buyer, invoice number, business name) must never reach a page as markup or a spreadsheet as a formula."""
import csv
import io
import re
import zipfile

from fastapi.routing import APIRoute

from tests.core.test_reminders import Env

FORM = {"content-type": "application/x-www-form-urlencoded"}
EVIL = '=HYPERLINK("http://e.test")<img src=x onerror=a()>"\''
RAW = ("<img src=x", "onerror=a()>")


def _records():
    return [dict(guid=f"g{i}", invoice_number=f"{p}{i}<img src=x onerror=a()>", invoice_date=d, delivery_date=d, buyer_name=EVIL,
                 buyer_mobile="+91 98450 12345", amount=100000, pending_amount=100000) for i, (p, d) in enumerate((("=1+1", "2026-09-10"), ("@SUM", "2026-12-10")))]


def _live_formula(cell: str) -> bool:
    return cell.startswith(("=", "@", "\t", "\r")) or bool(re.match(r"[+-](?![\d.])", cell))


def _csv_texts(body: bytes, kind: str, path: str):
    if "csv" in kind:
        yield path, body.decode("utf-8-sig", "replace")
    elif body[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(body))
        for n in z.namelist():
            if n.endswith(".csv"):
                yield f"{path}!{n}", z.read(n).decode("utf-8-sig", "replace")


def test_pages_and_downloads_stay_inert(tmp_path):
    e = Env(tmp_path, records=_records())
    e.c.put("/v1/supplier", json={**e.c.get("/v1/supplier", headers=e.h).json(), "name": EVIL}, headers=e.h)
    ids = [i["id"] for i in e.c.get("/v1/invoices", headers=e.h).json()["invoices"]]
    assert ids
    token = e.c.post(f"/v1/invoices/{ids[0]}/link", headers=e.h).json()["url"].split("/p/")[1]
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    markup, formulas, seen_csv = [], [], 0
    routes = sorted({r.path for r in e.app.routes if isinstance(r, APIRoute) and "GET" in r.methods})
    for path in routes:
        url = re.sub(r"\{(\w+)\}", lambda m: ids[0] if "invoice" in m.group(1) else (token if m.group(1) == "token" else "nope"), path)
        r = e.c.get(url, headers=e.h if path.startswith("/v1") else {"accept": "text/html"})
        kind = r.headers.get("content-type", "")
        if "html" in kind and any(x in r.text for x in RAW):
            markup.append(path)
        for name, text in _csv_texts(r.content, kind, path):
            seen_csv += 1
            bad = [c[:30] for row in csv.reader(io.StringIO(text)) for c in row if _live_formula(c)]
            if bad:
                formulas.append((name, bad[:2]))
    assert seen_csv >= 6
    assert not markup, markup
    assert not formulas, formulas
