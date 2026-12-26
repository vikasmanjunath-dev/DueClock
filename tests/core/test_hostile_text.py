"""G07: text typed by a buyer, a supplier or a bank must never become markup on a screen or a formula in a download."""
import csv
import io
import re
import zipfile
from urllib.parse import urlencode

from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}
MARK = '"><img src=x onerror=alert(1)>'
FORMULA = "=HYPERLINK(\"http://x\",1)"
NAUGHTY = MARK + "'};</script>"
OWNER_PAGES = ["/app", "/app/buyers", "/app/worklist", "/app/payments", "/app/insights", "/app/ask?q=who+is+late", "/app/treds", "/app/report", "/app/approvals", "/app/privacy", "/app/users", "/app/settings",
               "/app/start", "/app/contacts", "/app?q=%22%3E%3Cimg"]
CSVS = ["/app/collections.csv", "/app/receivables.csv", "/app/insights.csv", "/app/audit.csv", "/app/privacy/register.csv", "/v1/receivables.csv"]


def business(tmp_path):
    records = [dict(rec(1, date_="2026-09-10", buyer=FORMULA + NAUGHTY), invoice_number=FORMULA + NAUGHTY[:40]), dict(rec(2, date_="2026-09-11", buyer="Zed " + NAUGHTY), invoice_number="<u>q2</u>")]
    e = Env(tmp_path, records=records)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    e.rows = e.store.list_invoices(True)
    e.csrf = re.search(r'name="csrf" value="([^"]+)"', e.c.get(f"/app/invoices/{e.rows[0]['id']}").text).group(1)
    for row in e.rows:
        tok = e.c.post(f"/v1/invoices/{row['id']}/link", headers=e.h).json()["url"].split("/p/")[1]
        row["token"] = tok
        e.c.post(f"/p/{tok}/dispute", content=urlencode({"reason": "Other", "note": NAUGHTY}), headers=FORM)
        e.c.post(f"/p/{tok}/privacy", content=urlencode({"kind": "correction", "note": FORMULA + NAUGHTY}), headers=FORM)
    e.c.put(f"/v1/invoices/{e.rows[0]['id']}/dispute", json={"outcome": "other", "note": NAUGHTY, "reply": NAUGHTY}, headers=e.h)
    post = lambda path, **d: e.c.post(path, content=urlencode({"csrf": e.csrf, **d}), headers=FORM)
    for row in e.rows:
        post(f"/app/buyers/{row['buyer_id']}/followups", kind="call", outcome="note", note=FORMULA + NAUGHTY)
        post(f"/app/invoices/{row['id']}/adjustments", kind="credit_note", date="2027-01-05", amount="10", note=FORMULA + NAUGHTY)
    e.c.post("/v1/credits/import", json={"format": "csv", "text": 'Date,Narration,Debit,Credit\n10/01/2027,"NEFT ' + NAUGHTY.replace('"', '""') + '",,500.00\n'}, headers=e.h)
    return e


def raw(text):
    return "<img src=x" in text or "</script>'" in text or "'};</script>" in text or "<u>q2</u>" in text


def test_every_screen_escapes_it(tmp_path):
    e = business(tmp_path)
    pages = list(OWNER_PAGES)
    for row in e.rows:
        pages += [f"/app/buyers/{row['buyer_id']}", f"/app/invoices/{row['id']}", f"/app/invoices/{row['id']}/settlement", f"/app/invoices/{row['id']}/certificate",
                  f"/app/invoices/{row['id']}/filing-pack", f"/p/{row['token']}", f"/p/{row['token']}/statement", f"/p/{row['token']}/privacy"]
    bad, seen = [], 0
    for path in pages:
        r = e.c.get(path)
        if r.headers["content-type"].startswith("text/html"):
            seen += 1
            if raw(r.text):
                bad.append(path)
    assert not bad and seen > 20


def cells(data):
    return [c for line in csv.reader(io.StringIO(data.decode("utf-8-sig", "replace"))) for c in line]


def test_no_download_starts_a_cell_with_a_formula(tmp_path):
    e = business(tmp_path)
    files = {}
    for path in CSVS:
        r = e.c.get(path, headers=e.h if path.startswith("/v1") else {})
        assert r.status_code == 200, path
        files[path] = r.content
    for url in ("/app/export.zip", "/v1/export/all.zip"):
        r = e.c.get(url, headers=e.h if url.startswith("/v1") else {})
        assert r.status_code == 200, url
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            files.update({url + ":" + n: z.read(n) for n in z.namelist() if n.endswith(".csv")})
    for row in e.rows:
        files["statement " + row["token"][-6:]] = e.c.get(f"/p/{row['token']}/statement.csv").content
    bad = [(name, c[:30]) for name, data in files.items() for c in cells(data) if c and (c[0] in "=@\t\r" or (c[0] in "+-" and not re.fullmatch(r"[+-]?[\d.,]+", c)))]
    assert not bad and len(files) > 15

