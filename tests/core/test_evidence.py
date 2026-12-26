import base64
import io
import json
import re
import zipfile
from datetime import date

import pytest
from fastapi.testclient import TestClient

from dueclock.core import evidence as ev
from dueclock.core.api import create_core_app

PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


def item(n=1, data=PDF, kind="POD", name="pod.pdf"):
    return {"id": f"e{n}", "kind": kind, "filename": name, "sha256": ev.sha256(data), "size": len(data), "uploaded_at": "2027-01-20T10:00:00+00:00", "uploaded_by": "owner", "note": "signed copy", "data": data}


def test_validate_accepts_known_types_and_sanitises_names():
    assert ev.validate("POD", "../../etc/pod 1.pdf", PDF) == ("pod 1.pdf", "application/pdf")
    assert ev.validate("PO", "scan.PNG", PNG)[1] == "image/png"
    for args in (("BAD", "a.pdf", PDF), ("POD", "a.pdf", b""), ("POD", "a.exe", b"MZ"), ("POD", "a.html", b"<script>"), ("POD", "a.pdf", b"not a pdf"), ("POD", "noext", b"x"),
                 ("POD", "a.pdf", PDF + b"0" * (ev.MAX_BYTES + 1))):
        with pytest.raises(ValueError):
            ev.validate(*args)


def test_bundle_round_trip_and_tamper_detection():
    cert = {"schema": 1, "inputs": {}}
    b = ev.build_bundle("Zenith / INV-1", [item(1), item(2, PNG, "PO", "po.png")], None, {"seq": 3, "hash": "ab" * 32}, created_at="2027-01-21T00:00:00+00:00")
    r = ev.verify_bundle(b)
    assert r["ok"] and r["files"] == 2 and r["problems"] == []
    z = zipfile.ZipFile(io.BytesIO(b))
    assert {"manifest.json", "manifest.sha256", "index.html"} <= set(z.namelist()) and "Evidence bundle" in z.read("index.html").decode()

    def edit(fn):
        src, out = zipfile.ZipFile(io.BytesIO(b)), io.BytesIO()
        with zipfile.ZipFile(out, "w") as w:
            for n in src.namelist():
                w.writestr(n, fn(n, src.read(n)))
            w.writestr("files/99_extra.txt", b"x") if fn.__name__ == "add" else None
        return out.getvalue()

    assert any("does not match" in p for p in ev.verify_bundle(edit(lambda n, d: d + b"x" if n.startswith("files/01") else d))["problems"])
    assert any("manifest.json was changed" in p for p in ev.verify_bundle(edit(lambda n, d: d.replace(b"owner", b"other") if n == "manifest.json" else d))["problems"])

    def add(n, d):
        return d
    assert any("not in the manifest" in p for p in ev.verify_bundle(edit(add))["problems"])
    assert not ev.verify_bundle(b"not a zip")["ok"]


def test_bundle_carries_a_verifiable_certificate(tmp_path):
    from datetime import date as d
    from dueclock.core import certificate as cert
    from dueclock.core.clock import InvoiceFacts, SupplierFacts
    from dueclock.core.rates import RateEntry, RateTable
    from dueclock.core.rulings import Rulings
    c = cert.build("x", InvoiceFacts(d(2027, 1, 1), 1000.0, d(2027, 1, 1)), SupplierFacts("MICRO", "MANUFACTURING", d(2020, 1, 1)), d(2027, 3, 1),
                   RateTable([RateEntry(d(2020, 1, 1), 6.0, True)], d(2027, 3, 1)), Rulings(), issued_at="2027-03-01T00:00:00+00:00")
    good = ev.build_bundle("x", [item()], c)
    assert ev.verify_bundle(good)["ok"] and ev.verify_bundle(good)["certificate"]["ok"]
    c["result"]["interest"] = 5.0
    bad = ev.verify_bundle(ev.build_bundle("x", [item()], c))
    assert not bad["ok"] and any("certificate" in p for p in bad["problems"])


@pytest.fixture()
def env(tmp_path):
    app = create_core_app(str(tmp_path), today_fn=lambda: date(2027, 1, 20))
    c = TestClient(app, follow_redirects=False)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith", amount=100000, pending_amount=100000)]}, headers=h)
    iid = c.get("/v1/invoices", headers=h).json()["invoices"][0]["id"]
    return app, c, h, iid, key, tmp_path


def up(c, h, iid, data=PDF, kind="POD", name="pod.pdf", note="n"):
    return c.post(f"/v1/invoices/{iid}/evidence", json={"kind": kind, "filename": name, "content_base64": base64.b64encode(data).decode(), "note": note}, headers=h)


def test_api_upload_list_download_dedupe_delete_and_audit(env):
    app, c, h, iid, key, _ = env
    r = up(c, h, iid)
    assert r.status_code == 200 and r.json()["sha256"] == ev.sha256(PDF)
    eid = r.json()["id"]
    assert up(c, h, iid).json()["id"] == eid                                              # same bytes again: no duplicate
    lst = c.get(f"/v1/invoices/{iid}/evidence", headers=h).json()["evidence"]
    assert len(lst) == 1 and "data" not in lst[0] and lst[0]["kind"] == "POD"
    d = c.get(f"/v1/evidence/{eid}/download", headers=h)
    assert d.content == PDF and "attachment" in d.headers["content-disposition"] and d.headers["x-content-type-options"] == "nosniff"
    assert c.delete(f"/v1/evidence/{eid}", headers=h).status_code == 200 and c.get(f"/v1/invoices/{iid}/evidence", headers=h).json()["evidence"] == []
    store = app.state.control.store_for(app.state.control.authenticate(key))
    acts = [a["action"] for a in store.audit_entries()]
    assert "evidence.add" in acts and "evidence.delete" in acts and store.audit_verify()["ok"]


def test_api_validation_limits_auth_and_scopes(env):
    app, c, h, iid, key, _ = env
    assert up(c, h, iid, kind="NOPE").status_code == 422 and up(c, h, iid, data=b"x", name="a.exe").status_code == 422
    assert c.post(f"/v1/invoices/{iid}/evidence", json={"kind": "POD", "filename": "a.pdf", "content_base64": "!!!"}, headers=h).status_code == 422
    assert up(c, {}, iid).status_code == 401 and up(c, h, "nope").status_code == 404
    for n in range(ev.MAX_FILES_PER_INVOICE):
        assert up(c, h, iid, data=PDF + str(n).encode(), name=f"f{n}.pdf").status_code == 200
    assert up(c, h, iid, data=PDF + b"overflow", name="x.pdf").status_code == 409
    ro = app.state.control.create_key(app.state.control.authenticate(key).tenant_id, "viewer", "read")[1]
    assert c.get(f"/v1/invoices/{iid}/evidence", headers={"X-API-Key": ro}).status_code == 200 and up(c, {"X-API-Key": ro}, iid, data=PDF + b"z").status_code == 403


def test_tenant_isolation(env, tmp_path):
    app, c, h, iid, key, _ = env
    eid = up(c, h, iid).json()["id"]
    _, other = app.state.control.create_tenant("Other", db_url=None)
    oh = {"X-API-Key": other}
    assert c.get(f"/v1/evidence/{eid}/download", headers=oh).status_code == 404 and c.delete(f"/v1/evidence/{eid}", headers=oh).status_code == 404
    assert c.get(f"/v1/invoices/{iid}/evidence", headers=oh).status_code == 404


def test_api_bundle_verifies_offline_and_includes_certificate(env):
    app, c, h, iid, key, _ = env
    up(c, h, iid); up(c, h, iid, data=PNG, kind="PO", name="po.png")
    r = c.get(f"/v1/invoices/{iid}/evidence/bundle", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    v = ev.verify_bundle(r.content)
    assert v["ok"] and v["files"] == 2 and v["certificate"]["ok"] is True
    m = json.loads(zipfile.ZipFile(io.BytesIO(r.content)).read("manifest.json"))
    assert m["audit_head"]["seq"] >= 1


def test_owner_screen_upload_list_download(env):
    app, c, h, iid, key, _ = env
    assert c.post("/app/login", content=f"key={key}", headers={"content-type": "application/x-www-form-urlencoded"}).status_code == 303
    page = c.get(f"/app/invoices/{iid}")
    token = re.search(r'name="csrf" value="([0-9a-f]+)"', page.text).group(1)
    assert "Evidence" in page.text and "No files yet" in page.text
    r = c.post(f"/app/invoices/{iid}/evidence", data={"csrf": token, "kind": "POD", "note": "signed"}, files={"file": ("pod.pdf", PDF, "application/pdf")})
    assert r.status_code == 303
    page = c.get(f"/app/invoices/{iid}")
    assert "pod.pdf" in page.text and "evidence/bundle" in page.text
    eid = re.search(r"/app/evidence/([0-9a-f]+)/download", page.text).group(1)
    assert c.get(f"/app/evidence/{eid}/download").content == PDF
    bad = c.post(f"/app/invoices/{iid}/evidence", data={"csrf": token, "kind": "POD"}, files={"file": ("virus.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 303 and "err=" in bad.headers["location"]
    assert c.post(f"/app/invoices/{iid}/evidence", data={"kind": "POD"}, files={"file": ("a.pdf", PDF, "application/pdf")}).status_code in (400, 403)      # no CSRF token
