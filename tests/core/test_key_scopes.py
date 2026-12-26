import logging
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from dueclock.core import redact
from dueclock.core.api import create_core_app
from dueclock.core.store import ControlPlane


@pytest.fixture()
def cp(tmp_path):
    return ControlPlane(str(tmp_path))


def test_extra_keys_authenticate_with_scope_expiry_and_revocation(cp):
    tid, full = cp.create_tenant("Acme")
    kid, ck = cp.create_key(tid, "factory PC", "connector", ttl_days=10)
    assert cp.authenticate_scoped(full)[1] == "full" and cp.authenticate_scoped(ck)[1] == "connector"
    assert cp.authenticate(ck) is None                               # the legacy path never accepts extra keys
    later = (datetime.now(timezone.utc) + timedelta(days=11)).isoformat(timespec="seconds")
    assert cp.authenticate_scoped(ck, later) is None                  # expired
    assert cp.revoke_key(kid) and cp.authenticate_scoped(ck) is None and not cp.revoke_key(kid)
    assert [k["revoked_at"] is not None for k in cp.list_keys(tid)] == [True] and "key_hash" not in cp.list_keys(tid)[0]


def test_create_key_validation_and_deactivated_tenant(cp):
    tid, _ = cp.create_tenant("Acme")
    for args in (("nope", "x", "full"), (tid, "", "full"), (tid, "x", "root")):
        with pytest.raises(ValueError):
            cp.create_key(*args)
    _, k = cp.create_key(tid, "x", "full")
    cp.deactivate(tid)
    assert cp.authenticate_scoped(k) is None


def test_api_enforces_scopes(tmp_path):
    app = create_core_app(str(tmp_path))
    cp, c = app.state.control, TestClient(app)
    tid, full = cp.create_tenant("Acme")
    _, conn = cp.create_key(tid, "pc", "connector")
    _, ro = cp.create_key(tid, "viewer", "read")
    h = lambda k: {"X-API-Key": k}
    assert c.get("/v1/connector/ping", headers=h(conn)).status_code == 200
    assert c.get("/v1/invoices", headers=h(conn)).status_code == 403
    assert c.get("/v1/invoices", headers=h(ro)).status_code == 200
    assert c.put("/v1/supplier", headers=h(ro), json={}).status_code == 403
    assert c.get("/v1/invoices", headers=h(full)).status_code == 200
    assert c.get("/v1/invoices", headers=h("dc_wrong")).status_code == 401


def test_redaction_covers_keys_urls_and_tokens():
    s = redact.redact("key dc_" + "A" * 40 + " url postgresql://u:hunter2pw@h/db header X-API-Key: abcdef123456 Bearer abcdefghijklmnop1234 sb_secret_abcdefghijk")  # scan-secrets: allow (made-up value)
    for leak in ("A" * 40, "hunter2pw", "abcdef123456", "abcdefghijklmnop1234", "abcdefghijk"):
        assert leak not in s
    assert "postgresql://u:[redacted]@h/db" in s


def test_log_filter_redacts_message_args_and_exceptions():
    class Cap(logging.Handler):
        def __init__(self): super().__init__(); self.out = []
        def emit(self, r): self.out.append(self.format(r))
    h, lg = Cap(), logging.getLogger("redact-test")
    h.addFilter(redact.RedactFilter()); lg.addHandler(h); lg.setLevel(logging.INFO)
    lg.info("sync with key %s", "dc_" + "B" * 40)
    try:
        raise RuntimeError("connect postgresql://u:topsecretpw@h/db failed")  # scan-secrets: allow (made-up value)
    except RuntimeError:
        lg.exception("boom")
    assert all("B" * 40 not in o and "topsecretpw" not in o for o in h.out) and len(h.out) == 2


def test_secret_scanner_catches_a_planted_secret_and_hides_the_value(tmp_path):
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    bad, ok = tmp_path / "bad.py", tmp_path / "ok.py"
    bad.write_text('KEY = "dc_' + "x" * 40 + '"\nURL = "postgresql://svc:Sup3rSecretPw@db.example.com/p"\n')  # scan-secrets: allow (made-up value)
    ok.write_text('KEY = "dc_' + "x" * 40 + '"  # scan-secrets: allow\nURL = "postgresql://user:<password>@host/db"\n')
    run = lambda p: subprocess.run([sys.executable, os.path.join(root, "scripts", "scan_secrets.py"), str(p)], capture_output=True, text=True, cwd=str(tmp_path))
    r = run(bad)
    assert r.returncode == 1 and "x" * 40 not in r.stdout and "Sup3rSecretPw" not in r.stdout and r.stdout.count("bad.py") == 2
    assert run(ok).returncode == 0


def test_secret_scanner_run_without_paths_reads_the_tracked_files(tmp_path):           # how CI runs it
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    def run(cwd):
        return subprocess.run([sys.executable, os.path.join(root, "scripts", "scan_secrets.py")], capture_output=True, text=True, cwd=str(cwd))
    repo, empty = tmp_path / "repo", tmp_path / "empty"
    repo.mkdir(), empty.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
    (repo / "data").mkdir()
    for name in ("app.py", "data/seed é.py"):                                            # tracked files count wherever they are and however they are named
        (repo / name).write_text('KEY = "dc_' + "y" * 40 + '"\n', encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
    r = run(repo)
    assert r.returncode == 1 and "app.py:1" in r.stdout and "2 possible secret(s)" in r.stdout and "y" * 40 not in r.stdout
    nothing = run(empty)
    assert nothing.returncode == 2 and "no files were scanned" in nothing.stdout


def test_redaction_also_covers_personal_data_and_buyer_link_tokens():
    r = redact.redact
    tok = "v1." + "eyJ0IjoiYWJjIn0" + ".sig_ABC-123"
    assert r(f'GET /p/{tok}/dispute HTTP/1.1 200') == "GET /p/[redacted]/dispute HTTP/1.1 200" and r("GET /p/short HTTP/1.1") == "GET /p/short HTTP/1.1"
    assert r("sent to asha.rao+dc@acme-co.example.com failed") == "sent to [email] failed"
    for phone in ("9845012345", "+91 98450 12345", "+91-98450-12345", "91 9845012345", "98450 12345"):
        assert r(f"call {phone} now") == "call [phone] now", phone
    assert r("buyer 27AAPFU0939F1ZV missing") == "buyer [gstin] missing"
    assert r("invoice 12345 amount 100000 on 2027-01-11") == "invoice 12345 amount 100000 on 2027-01-11"            # ordinary numbers and dates are left alone
    assert r("postgresql://u:hunter2pw@db.example.com/x") == "postgresql://u:[redacted]@db.example.com/x"  # scan-secrets: allow (made-up value)
