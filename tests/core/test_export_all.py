"""Full-data export (T-061): one zip of six spreadsheets, safe to open, contacts for the owner only, every export audited."""
import csv
import io
import zipfile

from dueclock.core import export_all
from tests.core.test_authorization_sweep import _signed_in
from tests.core.test_reminders import Env, rec


def read(zbytes):
    z = zipfile.ZipFile(io.BytesIO(zbytes))
    return z, {n: list(csv.reader(io.StringIO(z.read(n).decode("utf-8")))) for n in z.namelist() if n.endswith(".csv")}


def env(tmp_path):
    e = Env(tmp_path, records=[rec(1, buyer="=HYPERLINK(\"http://evil.example\")", mobile="+91 98450 12345", amount=1234.56, date_="2026-11-01"), rec(2, buyer="Kaveri Castings", amount=500, date_="2026-11-05")])
    iid = e.invoices()["INV/1"]["id"]
    r = e.c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "payment", "date": "2026-11-20", "amount": 100.5}, headers=e.h)
    assert r.status_code == 200, r.text
    return e


def test_the_zip_lists_six_spreadsheets_with_rupee_amounts_and_formula_safe_text(tmp_path):
    e = env(tmp_path)
    r = e.c.get("/v1/export/all.zip", headers=e.h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip" and r.headers["cache-control"] == "no-store"
    z, t = read(r.content)
    assert sorted(z.namelist()) == sorted(["README.txt", *export_all.FILES])
    inv = {row[1]: row for row in t["invoices.csv"][1:]}
    assert inv["INV/1"][7] == "1234.56" and inv["INV/2"][7] == "500.00"                       # exact rupees from paise
    assert inv["INV/1"][5].startswith("'=")                                                    # the formula guard: stays text in Excel and Sheets
    assert any(row[1] == "INV/1" for row in t["invoices.csv"][1:]) and len(t["invoices.csv"]) == 3
    assert [row[4] for row in t["adjustments.csv"][1:]] == ["100.50"], t["adjustments.csv"]
    assert t["audit_log.csv"][0][:4] == ["seq", "at", "actor", "action"] and len(t["audit_log.csv"]) > 1
    assert t["buyers.csv"][0][-2:] == ["mobile", "email"] and any("98450 12345" in c or "9845012345" in c for row in t["buyers.csv"] for c in row)
    assert any(row[3] == "data.export" for row in read(e.c.get("/v1/export/all.zip", headers=e.h).content)[1]["audit_log.csv"])      # the first export was audited


def test_contacts_are_left_out_when_not_asked_for_and_the_key_must_be_full(tmp_path):
    e = env(tmp_path)
    z, t = read(export_all.build_zip(e.store, False, "2027-01-11"))
    assert "mobile" not in t["buyers.csv"][0] and not any("98450" in c for row in t["buyers.csv"] for c in row)
    assert "NOT included" in z.read("README.txt").decode()
    cp = e.app.state.control
    _, read_key = cp.create_key(e.tid, "auditor", "read", None)
    _, conn_key = cp.create_key(e.tid, "pc", "connector", None)
    assert e.c.get("/v1/export/all.zip", headers={"X-API-Key": read_key}).status_code == 403
    assert e.c.get("/v1/export/all.zip", headers={"X-API-Key": conn_key}).status_code == 403
    assert e.c.get("/v1/export/all.zip").status_code == 401


def test_owner_screen_download_is_owner_only_and_audited(tmp_path):
    for role, expected in (("viewer", 403), ("accountant", 403), ("manager", 403), ("owner", 200)):
        e = env(tmp_path / role)
        _signed_in(e, role)
        r = e.c.get("/app/export.zip")
        assert r.status_code == expected, (role, r.status_code)
        if expected == 200:
            assert r.headers["content-type"] == "application/zip" and "INV/1" in read(r.content)[1]["invoices.csv"][1][1]
            assert any(row[3] == "data.export" for row in read(e.c.get("/app/export.zip").content)[1]["audit_log.csv"])


def test_rupees_uses_integer_arithmetic():
    assert [export_all.rupees(p) for p in (0, 5, 100, 123456, -250, None)] == ["0.00", "0.05", "1.00", "1234.56", "-2.50", "0.00"]


def test_settings_links_the_export_for_the_owner_only(tmp_path):
    for role, shown in (("owner", True), ("manager", False), ("accountant", False), ("viewer", False)):
        e = env(tmp_path / role)
        _signed_in(e, role)
        r = e.c.get("/app/settings")
        assert r.status_code == 200
        assert ('href="/app/export.zip"' in r.text) is shown, role
