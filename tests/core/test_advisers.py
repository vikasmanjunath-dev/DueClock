import re

import pytest

from dueclock.core import rbac
from tests.core.test_reminders import Env
from tests.core.test_users_roles import FORM, GOOD, csrf, login


def two_clients(tmp_path):
    e = Env(tmp_path)
    cp = e.app.state.control
    other, _ = cp.create_tenant("Other Co")
    third, _ = cp.create_tenant("Third Co")
    ad = cp.create_adviser("CA@Firm.example", "Chitra", GOOD)
    return e, cp, e.tid, other, third, ad


def test_adviser_role_rules_and_grants(tmp_path):
    e, cp, mine, other, third, ad = two_clients(tmp_path)
    for args in (("x@y", "N", GOOD), ("a@b.example", "", GOOD), ("a@b.example", "N", "weak")):
        with pytest.raises(ValueError):
            cp.create_adviser(*args)
    with pytest.raises(ValueError):
        cp.create_adviser("ca@firm.example", "Dup", GOOD)
    with pytest.raises(ValueError):
        cp.grant_adviser(mine, "ca@firm.example", "owner", "x")                        # never an owner
    with pytest.raises(LookupError):
        cp.grant_adviser(mine, "nobody@firm.example", "viewer", "x")
    cp.grant_adviser(mine, "ca@firm.example", "accountant", "boss")
    cp.grant_adviser(other, "ca@firm.example", "viewer", "boss")
    assert {c["name"]: c["role"] for c in cp.clients_of(ad)} == {"Precision": "accountant", "Other Co": "viewer"}
    assert cp.get_grant(ad, third) is None and cp.get_grant(ad, mine) == "accountant"
    assert cp.revoke_adviser(mine, ad) and not cp.revoke_adviser(mine, ad) and cp.get_grant(ad, mine) is None
    cp.grant_adviser(mine, "ca@firm.example", "manager", "boss")                         # re-granting after revoking works and changes the role
    assert cp.get_grant(ad, mine) == "manager"
    assert cp.authenticate_adviser("ca@firm.example", GOOD)["id"] == ad and cp.authenticate_adviser("ca@firm.example", "wrong-pass-1") is None
    A = rbac.allowed
    assert A("adviser", "GET", "/app/clients") and A("adviser", "POST", "/app/clients/x/open") and not A("adviser", "GET", "/app") and not A("adviser", "GET", "/app/users")
    assert not A("owner", "GET", "/app/clients") and not A("manager", "POST", "/app/advisers/grant") and A("owner", "POST", "/app/advisers/grant")


def test_adviser_console_isolation_roles_and_attribution(tmp_path):
    e, cp, mine, other, third, ad = two_clients(tmp_path)
    cp.grant_adviser(mine, "ca@firm.example", "viewer", "boss")
    cp.grant_adviser(other, "ca@firm.example", "manager", "boss")
    assert login(e, "ca@firm.example", "wrong-pass-1").status_code == 401
    r = login(e, "ca@firm.example", GOOD)
    assert r.status_code == 303 and r.headers["location"] == "/app/clients"
    page = e.c.get("/app/clients").text
    assert "Precision" in page and "Other Co" in page and "Third Co" not in page
    assert e.c.get("/app", follow_redirects=False).status_code == 303 and e.c.get("/app/users").status_code in (303, 403)       # nothing is shown before a client is chosen
    tok = csrf(e, "/app/clients")
    assert e.c.post(f"/app/clients/{third}/open", content=f"csrf={tok}", headers=FORM).status_code == 403               # not granted
    assert e.c.post(f"/app/clients/{mine}/open", content="csrf=bad", headers=FORM).status_code == 403                    # CSRF
    r = e.c.post(f"/app/clients/{mine}/open", content=f"csrf={tok}", headers=FORM)
    assert r.status_code == 303 and r.headers["location"] == "/app"
    dash = e.c.get("/app")
    assert dash.status_code == 200 and "acting as the adviser Chitra" in dash.text
    assert e.c.get("/app/users").status_code == 403 and e.c.get("/app/clients").status_code == 403   # viewer: no owner pages, and the list is only for the console
    iid = e.invoices()["INV/1"]["id"]
    tok = csrf(e, f"/app/invoices/{iid}")
    assert e.c.post(f"/app/invoices/{iid}/optin", content=f"csrf={tok}&opt=yes&confirm=on", headers=FORM).status_code == 403   # viewers cannot act
    assert any(a["action"] == "adviser.open" and a["actor"] == "ca@firm.example" for a in e.store.audit_entries())
    cp.grant_adviser(mine, "ca@firm.example", "manager", "boss")                                                         # the grant changes: effective immediately
    assert e.c.post(f"/app/invoices/{iid}/optin", content=f"csrf={tok}&opt=yes&confirm=on", headers=FORM).status_code == 303
    assert any(a["actor"] == "ca@firm.example" and a["action"].startswith("optin") or a["actor"] == "ca@firm.example" and "opt" in a["action"] for a in e.store.audit_entries())
    cp.revoke_adviser(mine, ad)
    assert e.c.get("/app").status_code == 303                                                                            # revoked: the open session stops working
    e.c.cookies.clear()
    login(e, "ca@firm.example", GOOD)
    assert "Precision" not in e.c.get("/app/clients").text and "Other Co" in e.c.get("/app/clients").text


def test_adviser_leaves_client_and_disabled_adviser_is_locked_out(tmp_path):
    e, cp, mine, other, third, ad = two_clients(tmp_path)
    cp.grant_adviser(mine, "ca@firm.example", "accountant", "boss")
    login(e, "ca@firm.example", GOOD)
    tok = csrf(e, "/app/clients")
    e.c.post(f"/app/clients/{mine}/open", content=f"csrf={tok}", headers=FORM)
    tok = csrf(e, "/app")
    r = e.c.post("/app/clients/leave", content=f"csrf={tok}", headers=FORM)
    assert r.status_code == 303 and r.headers["location"] == "/app/clients" and e.c.get("/app").status_code == 303
    cp.db.execute("UPDATE advisers SET active = 0 WHERE id = ?", (ad,))
    assert e.c.get("/app/clients").status_code == 303 and login(e, "ca@firm.example", GOOD).status_code == 401


def test_owner_grants_and_revokes_from_the_team_page_only_owners(tmp_path):
    e, cp, mine, other, third, ad = two_clients(tmp_path)
    cp.create_user(mine, "own@acme.example", "Olu", "owner", GOOD)
    cp.create_user(mine, "mgr@acme.example", "Mia", "manager", GOOD)
    login(e, "mgr@acme.example", GOOD)
    tok = csrf(e, "/app")
    assert e.c.post("/app/advisers/grant", content=f"csrf={tok}&email=ca%40firm.example&role=viewer", headers=FORM).status_code == 403
    e.c.cookies.clear()
    login(e, "own@acme.example", GOOD)
    tok = csrf(e, "/app/users")
    for body, flash in (("email=nobody%40firm.example&role=viewer", "err=adviser_unknown"), ("email=ca%40firm.example&role=owner", "err=adviser_unknown")):
        assert flash in e.c.post("/app/advisers/grant", content=f"csrf={tok}&{body}", headers=FORM).headers["location"]
    r = e.c.post("/app/advisers/grant", content=f"csrf={tok}&email=ca%40firm.example&role=accountant", headers=FORM)
    assert "msg=adviser_granted" in r.headers["location"] and cp.get_grant(ad, mine) == "accountant"
    assert "Chitra" in e.c.get("/app/users").text
    assert e.c.post(f"/app/advisers/{ad}/revoke", content=f"csrf={tok}", headers=FORM).headers["location"].endswith("msg=adviser_revoked") and cp.get_grant(ad, mine) is None
    assert e.c.post(f"/app/advisers/{ad}/revoke", content=f"csrf={tok}", headers=FORM).status_code == 404
    acts = [a["action"] for a in e.store.audit_entries()]
    assert "adviser.grant" in acts and "adviser.revoke" in acts and e.store.audit_verify()["ok"]


def test_forged_adviser_cookie_and_contain_tenant(tmp_path):
    e, cp, mine, other, third, ad = two_clients(tmp_path)
    cp.grant_adviser(mine, "ca@firm.example", "manager", "boss")
    e.c.cookies.set("dc_session", "-:adv_" + ad + ".forged", path="/app")
    assert e.c.get("/app/clients").status_code == 303
    e.c.cookies.clear()
    cp.contain_tenant(mine)
    assert cp.get_grant(ad, mine) is None


def test_firm_wide_csv_lists_only_granted_clients_and_is_formula_safe(tmp_path):
    e, cp, mine, other, third, ad = two_clients(tmp_path)
    evil, _ = cp.create_tenant("=HYPERLINK(1)")
    cp.grant_adviser(mine, "ca@firm.example", "viewer", "boss")
    cp.grant_adviser(evil, "ca@firm.example", "manager", "boss")
    assert e.c.get("/app/clients.csv").status_code == 303                                           # not signed in
    login(e, "ca@firm.example", GOOD)
    r = e.c.get("/app/clients.csv")
    lines = r.text.strip().splitlines()
    assert r.headers["content-type"].startswith("text/csv") and lines[0].startswith("client,your_role,outstanding_rs") and len(lines) == 3
    assert any(l.startswith("Precision,viewer") for l in lines) and any(l.startswith("'=HYPERLINK") for l in lines) and "Third Co" not in r.text and "Other Co" not in r.text
    assert "clients.csv" in e.c.get("/app/clients").text
    assert any(a["action"] == "adviser.export" and a["actor"] == "ca@firm.example" for a in e.store.audit_entries()) or any(a["action"] == "adviser.export" for a in cp.store_for(cp.context_by_id(evil)).audit_entries())


def test_cross_client_overdue_report_is_scoped_sorted_formula_safe_and_audited_per_client(tmp_path):
    from tests.core.test_reminders import rec
    e = Env(tmp_path, records=[rec(1, date_="2026-10-01"), rec(2, buyer="=cmd()", date_="2026-12-20"), rec(3, buyer="Fresh", date_="2027-01-10")])
    cp = e.app.state.control
    other, key = cp.create_tenant("Other Co")
    third, key3 = cp.create_tenant("Third Co")
    for k, n in ((key, 9), (key3, 8)):
        e.c.post("/v1/connector/sync", json={"connector_version": "t", "records": [rec(n, date_="2026-09-01")]}, headers={"X-API-Key": k})
    ad = cp.create_adviser("ca@firm.example", "Chitra", GOOD)
    cp.grant_adviser(e.tid, "ca@firm.example", "viewer", "boss")
    cp.grant_adviser(other, "ca@firm.example", "accountant", "boss")                                  # third is NOT granted
    assert e.c.get("/app/clients/invoices.csv").status_code == 303
    login(e, "ca@firm.example", GOOD)
    r = e.c.get("/app/clients/invoices.csv")
    lines = r.text.strip().splitlines()
    assert r.headers["content-type"].startswith("text/csv") and lines[0].startswith("client,buyer,invoice,") and "Third Co" not in r.text
    body = [l.split(",") for l in lines[1:]]
    assert {b[0] for b in body} == {"Precision", "Other Co"} and not any("Fresh" in l for l in lines)       # only overdue ones
    days = [int(b[5]) for b in body]
    assert days == sorted(days, reverse=True) and body[0][0] == "Other Co"                                 # oldest first across clients
    assert any(l.split(",")[1].startswith("'=cmd") for l in lines) or "'=cmd()" in r.text
    for tid in (e.tid, other):
        assert any(a["action"] == "adviser.export" and a["actor"] == "ca@firm.example" and "invoices.csv" in a["detail"] for a in cp.store_for(cp.context_by_id(tid)).audit_entries())
    assert not any(a["action"] == "adviser.export" for a in cp.store_for(cp.context_by_id(third)).audit_entries())
    e.c.cookies.clear()
    login(e, "ca@firm.example", GOOD)
    assert e.c.get("/app").status_code == 303 and e.c.get("/app/clients/invoices.csv").status_code == 200   # an adviser outside any client still cannot reach the owner screen


def test_bulk_pause_resume_has_guard_rails_and_is_audited_per_client(tmp_path):
    e, cp, mine, other, third, ad = two_clients(tmp_path)
    cp.grant_adviser(mine, "ca@firm.example", "manager", "boss")
    cp.grant_adviser(other, "ca@firm.example", "accountant", "boss")                                 # not a manager: skipped
    ctx = lambda t: cp.store_for(cp.context_by_id(t))
    body = lambda tok, extra: f"csrf={tok}&action=pause&confirm=yes" + extra
    assert e.c.post("/app/clients/bulk", content="csrf=x&action=pause", headers=FORM).status_code == 303          # not signed in
    login(e, "ca@firm.example", GOOD)
    page = e.c.get("/app/clients").text
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)
    assert 'form="bulk"' in page and page.count("disabled") >= 1 and "For the ticked clients" in page
    assert e.c.post("/app/clients/bulk", content=body("wrong", f"&tenant={mine}"), headers=FORM).status_code == 403
    r = e.c.post("/app/clients/bulk", content=f"csrf={tok}&action=pause&tenant={mine}", headers=FORM)
    assert "tick the box to confirm" in r.text and ctx(mine).get_setting("reminders_paused") != "1"               # no confirmation: nothing changes
    assert "Choose pause or resume" in e.c.post("/app/clients/bulk", content=f"csrf={tok}&action=pause&confirm=yes", headers=FORM).text
    assert "Choose pause or resume" in e.c.post("/app/clients/bulk", content=f"csrf={tok}&action=delete&confirm=yes&tenant={mine}", headers=FORM).text
    r = e.c.post("/app/clients/bulk", content=body(tok, f"&tenant={mine}&tenant={other}&tenant={third}&tenant={mine}"), headers=FORM)
    assert "paused for 1 client(s)" in r.text and "2 skipped" in r.text and "reminders paused" in r.text
    assert ctx(mine).get_setting("reminders_paused") == "1" and ctx(other).get_setting("reminders_paused") != "1" and ctx(third).get_setting("reminders_paused") != "1"
    assert any(a["action"] == "adviser.bulk" and a["actor"] == "ca@firm.example" for a in ctx(mine).audit_entries()) and not any(a["action"] == "adviser.bulk" for a in ctx(other).audit_entries())
    r = e.c.post("/app/clients/bulk", content=f"csrf={tok}&action=resume&confirm=yes&tenant={mine}", headers=FORM)
    assert "resumed for 1 client(s)" in r.text and ctx(mine).get_setting("reminders_paused") == "0"
    many = "".join(f"&tenant=t{i}" for i in range(26))
    assert "at most 25" in e.c.post("/app/clients/bulk", content=body(tok, many), headers=FORM).text
