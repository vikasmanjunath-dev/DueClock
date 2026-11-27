import re

import pytest

from dueclock.core import passwords as PW, rbac
from dueclock.core.store import ControlPlane
from tests.core.test_reminders import Env, rec

FORM = {"content-type": "application/x-www-form-urlencoded"}
GOOD = "Sturdy-pass-2027"


def test_password_policy_and_hashing():
    for bad in ("short1!", "password", "aaaaaaaaaaaa", "onlylettershere"):
        assert PW.policy_error(bad)
    assert not PW.policy_error(GOOD)
    h = PW.hash_password(GOOD)
    assert h.startswith("scrypt$") and PW.verify_password(GOOD, h) and not PW.verify_password(GOOD + "x", h) and h != PW.hash_password(GOOD) and not PW.verify_password("x", "garbage")


def test_role_matrix():
    A = rbac.allowed
    assert all(A(r, "GET", "/app") and A(r, "GET", "/app/invoices/x") for r in rbac.ROLES)
    assert A("owner", "GET", "/app/users") and not any(A(r, "GET", "/app/users") for r in ("manager", "accountant", "viewer"))
    assert A("owner", "POST", "/app/users") and not any(A(r, "POST", "/app/users/abc/update") for r in ("manager", "accountant", "viewer"))
    assert not A("manager", "POST", "/app/settings/business") and A("manager", "POST", "/app/invoices/x/optin") and A("manager", "POST", "/app/approvals/x/decide")
    assert A("accountant", "POST", "/app/payments/c1/confirm") and A("accountant", "POST", "/app/invoices/x/adjustments") and A("accountant", "POST", "/app/invoices/x/evidence")
    assert not A("accountant", "POST", "/app/invoices/x/optin") and not A("accountant", "POST", "/app/approvals/x/decide") and not A("accountant", "POST", "/app/settings/approvals")
    assert not A("viewer", "POST", "/app/invoices/x/optin") and A("viewer", "POST", "/app/logout") and not A("stranger", "GET", "/app")


def test_user_accounts_and_the_last_owner_guard(tmp_path):
    cp = ControlPlane(str(tmp_path))
    tid, _ = cp.create_tenant("Acme")
    o = cp.create_user(tid, "Boss@Acme.example", "Boss", "owner", GOOD)
    for args in (("x@y", "N", "owner", GOOD), ("a@b.example", "", "owner", GOOD), ("a@b.example", "N", "god", GOOD), ("a@b.example", "N", "owner", "weak")):
        with pytest.raises(ValueError):
            cp.create_user(tid, *args)
    with pytest.raises(ValueError):
        cp.create_user(tid, "boss@acme.example", "Dup", "viewer", GOOD)                    # emails are unique, case-insensitively
    assert cp.authenticate_user("boss@acme.example", GOOD)[1]["role"] == "owner" and cp.authenticate_user("boss@acme.example", "wrong-pass-1") is None and cp.authenticate_user("nobody@x.example", GOOD) is None
    for kw in ({"role": "viewer"}, {"active": False}):
        with pytest.raises(ValueError):
            cp.update_user(tid, o, **kw)                                                       # the only owner
    m = cp.create_user(tid, "mgr@acme.example", "Mgr", "manager", GOOD)
    cp.update_user(tid, m, role="owner")                                                      # a second owner exists now
    cp.update_user(tid, o, role="viewer")                                                     # so the first can step down
    with pytest.raises(ValueError):
        cp.update_user(tid, m, active=False)                                                  # but not the last one again
    cp.update_user(tid, o, active=False)
    assert cp.authenticate_user("boss@acme.example", GOOD) is None                           # disabled users cannot sign in
    cp.update_user(tid, o, active=True, password="Another-pass-99")
    assert cp.authenticate_user("boss@acme.example", "Another-pass-99") and cp.authenticate_user("boss@acme.example", GOOD) is None
    with pytest.raises(LookupError):
        cp.update_user(tid, "nope", role="viewer")


def login(e, email, pw):
    return e.c.post("/app/login", content=f"email={email}&password={pw}", headers=FORM)


def csrf(e, path="/app"):
    return re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get(path).text).group(1)


def test_sign_in_roles_enforced_and_disabled_sessions_die(tmp_path):
    e = Env(tmp_path, optin=False)
    cp = e.app.state.control
    tid = cp.authenticate(e.h["X-API-Key"]).tenant_id
    cp.create_user(tid, "view@acme.example", "Viv", "viewer", GOOD)
    mgr = cp.create_user(tid, "mgr@acme.example", "Mia", "manager", GOOD)
    cp.create_user(tid, "own@acme.example", "Olu", "owner", GOOD)
    iid = e.invoices()["INV/1"]["id"]
    assert login(e, "view@acme.example", "wrong-pass-1").status_code == 401 and login(e, "view@acme.example", GOOD).status_code == 303
    assert e.c.get(f"/app/invoices/{iid}").status_code == 200 and e.c.get("/app/users").status_code == 403
    tok = csrf(e, f"/app/invoices/{iid}")
    assert e.c.post(f"/app/invoices/{iid}/optin", content=f"csrf={tok}&opt=yes&confirm=on", headers=FORM).status_code == 403
    assert e.c.post("/app/logout", content=f"csrf={tok}", headers=FORM).status_code == 303
    login(e, "mgr@acme.example", GOOD)
    tok = csrf(e, f"/app/invoices/{iid}")
    r = e.c.post(f"/app/invoices/{iid}/optin", content=f"csrf={tok}&opt=yes&confirm=on", headers=FORM)
    assert r.status_code == 303 and "msg=optin" in r.headers["location"] and e.c.get("/app/users").status_code == 403
    assert e.c.post("/app/settings/business", content=f"csrf={tok}&business_name=X", headers=FORM).status_code == 403
    cp.update_user(tid, mgr, active=False)
    assert e.c.get("/app").status_code == 303                                                   # the cookie stops working the moment the user is disabled
    e.c.cookies.clear()
    login(e, "own@acme.example", GOOD)
    assert e.c.get("/app/users").status_code == 200 and "Mia" in e.c.get("/app/users").text
    tok = csrf(e, "/app/users")
    r = e.c.post("/app/users", content=f"csrf={tok}&name=Ann&email=ann%40acme.example&role=accountant&password=weak", headers=FORM)
    assert "err=user_password" in r.headers["location"]
    r = e.c.post("/app/users", content=f"csrf={tok}&name=Ann&email=ann%40acme.example&role=accountant&password={GOOD}", headers=FORM)
    assert "msg=user_created" in r.headers["location"] and cp.authenticate_user("ann@acme.example", GOOD)[1]["role"] == "accountant"
    csv_r = e.c.get("/app/audit.csv")
    assert csv_r.status_code == 200 and "user.create" in csv_r.text and "own@acme.example" in csv_r.text and e.store.audit_verify()["ok"]


def test_company_key_still_signs_in_as_owner(tmp_path):
    e = Env(tmp_path)
    assert e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM).status_code == 303 and e.c.get("/app/users").status_code == 200


def test_firm_reminders_wait_for_a_second_person(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])                                    # 17 days overdue: the S4 step is due
    cp, tid = e.app.state.control, e.app.state.control.authenticate(e.h["X-API-Key"]).tenant_id
    cp.create_user(tid, "mgr@acme.example", "Mia", "manager", GOOD)
    cp.create_user(tid, "acc@acme.example", "Ann", "accountant", GOOD)
    e.store.set_setting("approval_firm_steps", "1")
    r = e.run()
    assert r["sent"] == 0 and any(w["reason"] == "AWAITING_APPROVAL" for w in r["waiting"]) and len(e.sender.sent) == 0
    login(e, "acc@acme.example", GOOD)
    tok = csrf(e, "/app/approvals")
    aid = e.store.list_approvals("pending")[0]["id"]
    assert e.c.post(f"/app/approvals/{aid}/decide", content=f"csrf={tok}&decision=approve", headers=FORM).status_code == 403          # accountants cannot approve
    e.c.cookies.clear()
    login(e, "mgr@acme.example", GOOD)
    page = e.c.get("/app/approvals").text
    assert "firm reminder S4" in page and "Approve" in page
    tok = csrf(e, "/app/approvals")
    r = e.c.post(f"/app/approvals/{aid}/decide", content=f"csrf={tok}&decision=approve", headers=FORM)
    assert "msg=approval_done" in r.headers["location"]
    assert e.run()["sent"] == 1 and len(e.sender.sent) == 1
    assert any(a["action"] == "approval.approve" and a["actor"] == "mgr@acme.example" for a in e.store.audit_entries())


def test_rejected_firm_reminder_is_never_sent_and_a_requester_cannot_approve_their_own(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    e.store.set_setting("approval_firm_steps", "1")
    e.run()
    aid = e.store.list_approvals("pending")[0]["id"]
    assert e.store.decide_approval(aid, False, "boss@acme.example") and e.run()["sent"] == 0 and any(s["reason"] == "APPROVAL_REJECTED" for s in e.run()["skipped"])
    e.store.request_approval("manual", "x", "manual thing", "mia@acme.example")
    mid = next(a["id"] for a in e.store.list_approvals("pending") if a["kind"] == "manual")
    with pytest.raises(PermissionError):
        e.store.decide_approval(mid, True, "mia@acme.example")
    assert e.store.decide_approval(mid, True, "other@acme.example") and not e.store.decide_approval(mid, True, "other@acme.example")


def test_audit_export_api(tmp_path):
    e = Env(tmp_path)
    j = e.c.get("/v1/audit/export", headers=e.h).json()
    assert j["chain"]["ok"] and j["entries"] and {"seq", "actor", "entry_hash"} <= set(j["entries"][0])
    assert e.c.get("/v1/audit/export?format=csv", headers=e.h).text.startswith("seq,at,actor") and e.c.get("/v1/audit/export").status_code == 401 and e.c.get("/v1/audit/export?format=xml", headers=e.h).status_code == 422


def test_every_owner_screen_edit_is_attributed_to_the_signed_in_person(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    cp = e.app.state.control
    cp.create_user(e.tid, "mgr@acme.example", "Maya", "manager", GOOD)
    iid = e.invoices()["INV/1"]["id"]
    before = len(e.store.audit_export())
    assert login(e, "mgr@acme.example", GOOD).status_code in (200, 303)
    c = csrf(e, f"/app/invoices/{iid}")
    posts = [(f"/app/invoices/{iid}/pause", {}), (f"/app/invoices/{iid}/link", {}), (f"/app/invoices/{iid}/link/revoke", {}),
             (f"/app/invoices/{iid}/adjustments", {"kind": "part_payment", "date": "2027-01-05", "amount": "100", "note": "x"}),
             (f"/app/invoices/{iid}/agreement", {"value": "yes", "days": "45"}), (f"/app/invoices/{iid}/optin", {"email": "b@buyer.example"}),
             (f"/app/invoices/{iid}/dispute/resolve", {}), ("/app/settings/reminders", {"pause": "1"})]
    for path, data in posts:
        r = e.c.post(path, content="&".join(f"{k}={v}" for k, v in {"csrf": c, **data}.items()), headers=FORM, follow_redirects=False)
        assert r.status_code == 303, (path, r.status_code)
    new = e.store.audit_export()[before:]
    assert new and all(r["actor"] == "mgr@acme.example" for r in new), [(r["actor"], r["action"]) for r in new if r["actor"] != "mgr@acme.example"]
    assert e.store.audit_verify()["ok"]


def test_recorded_names_in_columns_and_ledgers_are_the_person_too(tmp_path):
    from dueclock.core.store import SIGNED_IN_ACTOR, who
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    iid = e.invoices()["INV/1"]["id"]
    bid = e.store.get_invoice(iid)["buyer_id"]
    assert who("owner screen") == "owner screen" and who("auto") == "auto"                      # nobody signed in: unchanged
    tok = SIGNED_IN_ACTOR.set("mgr@acme.example")
    try:
        assert who("seller") == "mgr@acme.example" and who("owner screen") == "mgr@acme.example" and who("auto") == "auto" and who("buyer") == "buyer"
        e.store.set_contact(bid, "b@buyer.example", "email", ["email"], "owner screen")
        oid = e.store.create_terms_offer(bid, 30, "", "seller", "Precision")
        ev = e.store.add_evidence(iid, "po", "po.txt", "text/plain", b"hello", "", "owner screen", 10)
    finally:
        SIGNED_IN_ACTOR.reset(tok)
    assert "mgr@acme.example" in {r["actor"] for r in e.store.consent_history(bid)} and "owner screen" not in {r["actor"] for r in e.store.consent_history(bid)}
    assert e.store.list_terms(bid)[0]["offered_by"] == "mgr@acme.example" and ev["uploaded_by"] == "mgr@acme.example" and oid
