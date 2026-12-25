"""Spoofed addresses, evidence downloads, bad command lines (T-180, T-184, T-196)."""
import base64
import io
import zipfile
import subprocess
import sys

import pytest

from tests.core.test_reminders import Env
from tests.core.test_users_roles import FORM


def test_forwarded_for_cannot_dodge_the_public_form_limit(tmp_path):
    e = Env(tmp_path)
    head = {"Content-Type": "application/x-www-form-urlencoded"}
    codes = [e.c.post("/p/x/dispute", content="reason=x", headers={**head, "X-Forwarded-For": f"10.0.0.{i}", "Forwarded": f"for=10.1.0.{i}"}).status_code for i in range(61)]
    assert codes[-1] == 429 and 429 not in codes[:60]


@pytest.mark.parametrize("name,body", [("a.pdf", b"%PDF-1.4 <script>alert(1)</script>"), ("a.txt", b"<html><script>alert(1)</script>"), ("a.png", b"\x89PNG\r\n\x1a\n<script>")])
def test_an_uploaded_file_is_downloaded_never_rendered(tmp_path, name, body):
    e = Env(tmp_path)
    iid = e.invoices()["INV/1"]["id"]
    up = e.c.post(f"/v1/invoices/{iid}/evidence", json={"kind": "OTHER", "filename": name, "content_base64": base64.b64encode(body).decode()}, headers=e.h)
    assert up.status_code == 200, up.text
    r = e.c.get(f"/v1/invoices/{iid}/evidence/bundle", headers=e.h)          # the only way files leave: inside a zip
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip" and r.headers["content-disposition"].startswith("attachment")
    assert r.headers["x-content-type-options"] == "nosniff"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert any(z.read(n) == body for n in z.namelist())
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)                  # the owner screen's single-file download
    eid = e.c.get(f"/v1/invoices/{iid}/evidence", headers=e.h).json()["evidence"][0]["id"]
    one = e.c.get(f"/app/evidence/{eid}/download")
    assert one.status_code == 200 and one.content == body and one.headers["content-disposition"].startswith("attachment")
    assert one.headers["x-content-type-options"] == "nosniff" and "text/html" not in one.headers["content-type"]


@pytest.mark.parametrize("args", [["nope"], [], ["list-tenants", "--bogus"], ["serve", "--port", "abc"], ["create-key", "x", "--scope", "root"], ["create-key", "x", "--days", "soon"]])
def test_a_bad_command_line_exits_2_without_a_traceback(tmp_path, args):
    r = subprocess.run([sys.executable, "-m", "dueclock.core.cli", *args, "--data-dir", str(tmp_path)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 2 and "Traceback" not in r.stderr and "error" in r.stderr, (r.returncode, r.stderr[-300:])
