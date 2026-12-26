import base64
import io
import json
import re
import zipfile
from datetime import date

from fastapi.testclient import TestClient

from dueclock.core import filing_pack as FP
from dueclock.core.api import create_core_app

PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF"
TODAY = date(2027, 3, 1)


def make(tmp_path, supplier_extra=None):
    app = create_core_app(str(tmp_path), today_fn=lambda: TODAY)
    c = TestClient(app, follow_redirects=False)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    sup = {"business_name": "Acme Castings", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01", "udyam_number": "UDYAM-KA-01-0000001"}
    c.put("/v1/supplier", json={**sup, **(supplier_extra or {})}, headers=h)
    rec = lambda g, n, d, pend: dict(guid=g, invoice_number=n, invoice_date=d, delivery_date=d, buyer_name="=Zenith Tooling", amount=100000, pending_amount=pend)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [rec("a", "I1", "2027-01-01", 100000), rec("b", "I2", "2027-01-05", 100000), rec("c", "I3", "2027-02-27", 100000), rec("d", "I4", "2027-01-02", 100000)]}, headers=h)
    inv = {i["invoice_number"]: i for i in c.get("/v1/invoices", headers=h).json()["invoices"]}
    return app, c, h, key, inv


def up(c, h, iid, kind, name="a.pdf", data=PDF):
    return c.post(f"/v1/invoices/{iid}/evidence", json={"kind": kind, "filename": name, "content_base64": base64.b64encode(data).decode(), "note": "n"}, headers=h)


def test_pack_contents_verify_offline_and_only_overdue_invoices(tmp_path):
    app, c, h, key, inv = make(tmp_path)
    up(c, h, inv["I1"]["id"], "POD", "pod.pdf"); up(c, h, inv["I1"]["id"], "PO", "po.pdf", PDF + b"2")
    r = c.get(f"/v1/buyers/{inv['I1']['buyer_id']}/filing-pack", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"cover.html", "invoices.csv", "reminders.csv", "buyer_activity.csv", "manifest.json", "manifest.sha256", "README.txt"} <= names
    assert len([n for n in names if n.startswith("certificates/")]) == 3 and len([n for n in names if n.startswith("evidence/")]) == 2          # I3 (due 14 Mar) is not overdue
    v = FP.verify_pack(r.content)
    assert v["ok"] and v["certificates"] == 3 and v["blockers"] >= 1
    cover = z.read("cover.html").decode()
    assert "not the official application form" in cover and "Readiness checklist" in cover and "UDYAM-KA-01-0000001" in cover
    assert "'=Zenith Tooling / I1" in z.read("invoices.csv").decode() and ",',"not in z.read("invoices.csv").decode()


def test_readiness_names_what_is_missing(tmp_path):
    app, c, h, key, inv = make(tmp_path, {"udyam_number": "", "udyam_registration_date": ""})
    up(c, h, inv["I1"]["id"], "POD")
    c.put(f"/v1/buyers/{inv['I1']['buyer_id']}/agreement", json={"has_written_agreement": True, "agreed_days": 45}, headers=h)
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/v1/buyers/{inv['I1']['buyer_id']}/filing-pack", headers=h).content))
    gaps = json.loads(z.read("manifest.json"))["gaps"]
    text = " ".join(g["item"] for g in gaps)
    assert "Udyam registration" in text and "I2: no proof of delivery" in text and "I1: no proof of delivery" not in text and "written agreement is recorded" in text and "no reminder on record" in text
    assert "Legal questions still open" in text and any(g["level"] == "blocker" for g in gaps) and any(g["level"] == "check" for g in gaps)


def test_tamper_detection(tmp_path):
    app, c, h, key, inv = make(tmp_path)
    data = c.get(f"/v1/buyers/{inv['I1']['buyer_id']}/filing-pack", headers=h).content
    def edit(fn):
        src, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
        with zipfile.ZipFile(out, "w") as w:
            for n in src.namelist():
                w.writestr(n, fn(n, src.read(n)))
            if fn.__name__ == "plant":
                w.writestr("evidence/99/extra.pdf", b"x")
        return out.getvalue()
    assert any("does not match" in p for p in FP.verify_pack(edit(lambda n, d: d + b"x" if n == "invoices.csv" else d))["problems"])
    assert any("manifest.json was changed" in p for p in FP.verify_pack(edit(lambda n, d: d.replace(b"Tooling", b"Other") if n == "manifest.json" else d))["problems"])
    def plant(n, d): return d
    assert any("not in the manifest" in p for p in FP.verify_pack(edit(plant))["problems"])
    cert = next(n for n in zipfile.ZipFile(io.BytesIO(data)).namelist() if n.startswith("certificates/"))
    bad = FP.verify_pack(edit(lambda n, d: d.replace(b'"interest": ', b'"interest": 9', 1) if n == cert else d))
    assert not bad["ok"] and any("certificates/" in p for p in bad["problems"])
    assert not FP.verify_pack(b"junk")["ok"]


def test_api_limits_and_owner_download(tmp_path):
    app, c, h, key, inv = make(tmp_path)
    assert c.get(f"/v1/buyers/{inv['I1']['buyer_id']}/filing-pack").status_code == 401 and c.get("/v1/buyers/nope/filing-pack", headers=h).status_code == 404
    c.post("/app/login", content=f"key={key}", headers={"content-type": "application/x-www-form-urlencoded"})
    page = c.get(f"/app/invoices/{inv['I1']['id']}").text
    assert "Filing pack for this buyer" in page and "{iid}" not in page
    r = c.get(f"/app/invoices/{inv['I1']['id']}/filing-pack")
    assert r.status_code == 200 and FP.verify_pack(r.content)["ok"]
    only = inv["I3"]                                                                  # not overdue on its own buyer? same buyer: still has overdue siblings
    assert c.get(f"/app/invoices/{only['id']}/filing-pack").status_code == 200
    assert c.get("/app/invoices/nope/filing-pack").status_code == 404
