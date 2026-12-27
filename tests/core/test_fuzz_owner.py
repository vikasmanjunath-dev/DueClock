"""Hostile form input on every owner-screen POST route (audit): whatever a signed-in owner (or a script with their cookie) sends, the answer is a normal page, redirect or
refusal, never a server error. Complements test_fuzz_public (buyer pages) and test_authorization_sweep (who may call what)."""
import re
import urllib.parse

import pytest
from fastapi.routing import APIRoute

from tests.core.test_authorization_sweep import SKIP, _signed_in
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM

NASTY = ["", " ", "0", "-1", "-0.01", "1e309", "NaN", "99999999999999999999", "x" * 5000, "\x00", "../../etc/passwd", "<script>alert(1)</script>", "'; DROP TABLE invoices;--",
         "=HYPERLINK(\"http://evil.example\")", "\u202e\u0000rtl", "₹१२३", "2026-02-30", "9999-12-31", "0001-01-01", "%00", "\ud800".encode("utf-8", "surrogatepass").decode("latin-1")]
FIELDS = ["name", "email", "password", "amount", "date", "note", "kind", "role", "status", "gstin", "mobile", "language", "reason", "value", "on", "which", "outcome", "days", "pct", "q", "text", "url",
          "business_name", "category", "activity", "udyam_registration_date", "upi_vpa", "code", "phone", "label", "scope", "events", "filename"]


def _body(csrf, value):
    return "&".join([f"csrf={csrf}"] + [f"{f}={urllib.parse.quote(value, safe='')}" for f in FIELDS])


def test_no_owner_post_route_returns_a_server_error_on_hostile_input(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01"), rec(2, buyer="Kaveri Castings", date_="2026-11-03")])
    iid = e.invoices()["INV/1"]["id"]
    csrf = _signed_in(e, "owner")
    routes = sorted({r.path for r in e.app.routes if isinstance(r, APIRoute) and r.path.startswith("/app") and not r.path.startswith(SKIP) and "POST" in r.methods})
    assert len(routes) >= 30, len(routes)
    skip_logout = ("/app/users", "/app/advisers", "/app/settings/business")          # may rename or lock the signed-in owner; covered by their own tests
    bad = []
    for path in routes:
        if path.startswith(skip_logout):
            continue
        url = re.sub(r"\{(\w+)\}", lambda m: iid if "invoice" in m.group(1) else "nope", path)
        for v in NASTY:
            r = e.c.post(url, content=_body(csrf, v), headers=FORM)
            if r.status_code >= 500:
                bad.append((path, repr(v[:20]), r.status_code))
                break
    assert bad == [], bad


def test_hostile_multipart_and_json_bodies_are_refused_not_crashed(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    csrf = _signed_in(e, "owner")
    for path in ("/app/payments/import", f"/app/invoices/{iid}/evidence", "/app/contacts"):
        for ctype, data in (("multipart/form-data; boundary=x", b"--x\r\nContent-Disposition: form-data; name=\"file\"; filename=\"../../a.csv\"\r\n\r\n\x00\xff\xfe\r\n--x--\r\n"),
                            ("multipart/form-data", b"garbage"), ("application/json", b"{\"csrf\":\"" + csrf.encode() + b"\"}"), ("application/x-www-form-urlencoded", b"%ZZ&=&&csrf")):
            r = e.c.post(path, content=data, headers={"content-type": ctype})
            assert r.status_code < 500, (path, ctype, r.status_code)


def test_a_nul_character_is_dropped_before_it_reaches_the_database(tmp_path):
    """PostgreSQL refuses NUL in text (found by CI); the wrapper strips it for every backend so a name or note never crashes a request."""
    from dueclock.core.store import Database, _no_nul
    assert _no_nul(("a\x00b", 3, b"\x00", None)) == ("ab", 3, b"\x00", None)
    db = Database(str(tmp_path / "t.db"))
    db.execute("CREATE TABLE t (id TEXT PRIMARY KEY, v TEXT)")
    db.execute("INSERT INTO t VALUES (?, ?)", ("k\x001", "na\x00me"))
    assert db.insert_unique("INSERT INTO t VALUES (?, ?)", ("k2", "x\x00y")) is True
    assert db.query("SELECT id, v FROM t ORDER BY id") == [{"id": "k1", "v": "name"}, {"id": "k2", "v": "xy"}]
    assert db.one("SELECT v FROM t WHERE id = ?", ("k\x002",))["v"] == "xy"                  # lookups drop it too, so the same text finds the same row
