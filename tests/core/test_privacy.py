import json
import re
from datetime import datetime, timedelta, timezone

import pytest

from dueclock.core import breach as BR, privacy as PV
from dueclock.core.store import ControlPlane
from tests.core.test_buyer_page import Env as BEnv
from tests.core.test_reminders import Env, rec

FORM = {"content-type": "application/x-www-form-urlencoded"}


def ledger(store, buyer_id):
    return [(r["channel"], r["action"]) for r in store.consent_history(buyer_id)]


def test_consent_ledger_records_every_grant_and_withdrawal(tmp_path):
    e = Env(tmp_path, optin=False)
    b = next(iter(e.invoices().values()))["buyer_id"]
    e.store.set_opt_in(b, "pilot_note")
    e.store.set_contact(b, "a@b.example", "sms", ["sms", "email"], "owner")
    e.store.set_contact(b, "a@b.example", "sms", ["sms"], "owner")
    e.store.opt_out(b)
    assert ledger(e.store, b) == [("whatsapp", "granted"), ("email", "granted"), ("sms", "granted"), ("email", "withdrawn"), ("all", "withdrawn")]
    assert all(r["purpose"] == "payment_reminders" for r in e.store.consent_history(b))


def test_export_has_everything_held(tmp_path):
    e = Env(tmp_path)
    b = next(iter(e.invoices().values()))["buyer_id"]
    e.run()
    x = PV.export_buyer(e.store, b)
    assert x["buyer"]["mobile"] and x["invoices"][0]["invoice_number"] == "INV/1" and x["reminders"] and x["consent_ledger"] and "payment_reminders" in x["purposes"] and x["retention"]
    with pytest.raises(LookupError):
        PV.export_buyer(e.store, "nope")


def test_erasure_anonymises_personal_data_but_keeps_the_books(tmp_path):
    e = Env(tmp_path)
    b = next(iter(e.invoices().values()))["buyer_id"]
    iid = e.invoices()["INV/1"]["id"]
    e.store.set_contact(b, "acc@zenith.example", "email", ["email"], "owner")
    e.store.add_event(iid, None, "dispute", {"reason": "price", "note": "call Ramesh on 9845012345"})
    e.store.put_alias("zenith tooling", b)
    res = PV.erase_buyer(e.store, b, "owner@acme.example")
    assert res["removed"]["free_text_notes_removed"] == 1 and res["removed"]["payer_aliases_removed"] == 1 and "invoice numbers" in res["kept"]
    row = e.store.get_buyer(b)
    assert row["name"].startswith("Erased buyer") and row["mobile"] is None and row["email"] is None and row["opt_in_at"] is None and row["opted_out_at"]
    inv = e.invoices()["INV/1"]
    assert inv["buyer_name"].startswith("Erased buyer") and inv["outstanding"] > 0                    # the invoice and its amount remain
    ev = e.store.events_for_invoice(iid)
    assert not any("Ramesh" in json.dumps(x.get("payload")) for x in ev) and any(x["kind"] == "dispute" for x in ev)
    assert e.run()["sent"] == 0                                                                                                       # no reminders after erasure
    assert PV.erase_buyer(e.store, b, "x")["removed"]["free_text_notes_removed"] == 0                                                 # idempotent
    assert ledger(e.store, b)[-1] == ("all", "erased") and e.store.audit_verify()["ok"] and any(a["action"] == "privacy.erase" for a in e.store.audit_entries())


def test_buyer_page_requests_and_immediate_withdrawal(tmp_path):
    e = BEnv(tmp_path)
    t = e.link()
    page = e.c.get(f"/p/{t}/privacy").text
    assert "Your data and your choices" in page and "Erase my personal details" in page and "default-src 'none'" in e.c.get(f"/p/{t}/privacy").headers["content-security-policy"]
    assert "Privacy and your data" in e.get(t).text
    r = e.c.post(f"/p/{t}/privacy", content="kind=access&note=what+do+you+hold", headers=FORM)
    assert r.status_code == 303 and "done=priv" in r.headers["location"] and "30 days" in e.c.get(f"/p/{t}/privacy?done=priv").text
    reqs = e.store.list_privacy_requests("open")
    assert len(reqs) == 1 and reqs[0]["kind"] == "access" and reqs[0]["due_at"][:10] > reqs[0]["created_at"][:10]
    bid = e.store.get_invoice(e.ids["INV/1"])["buyer_id"]
    e.store.set_opt_in(bid, "x")
    r = e.c.post(f"/p/{t}/privacy", content="kind=withdraw", headers=FORM)
    assert "priv_withdraw" in r.headers["location"] and e.store.get_buyer(bid)["opted_out_at"] and e.store.list_privacy_requests("done")[0]["handled_by"] == "system"
    before = len(e.store.list_privacy_requests(None))
    assert e.c.post(f"/p/{t}/privacy", content="kind=nonsense", headers=FORM).status_code == 303 and len(e.store.list_privacy_requests(None)) == before
    assert e.c.get("/p/garbage/privacy").status_code == 404 and e.c.post("/p/garbage/privacy", content="kind=access", headers=FORM).status_code == 404
    assert "खाते" not in e.c.get(f"/p/{t}/privacy?lang=hi").text and "आपका डेटा" in e.c.get(f"/p/{t}/privacy?lang=hi").text


def test_owner_screen_handles_requests_and_only_owners_may(tmp_path):
    e = Env(tmp_path)
    cp, tid = e.app.state.control, e.app.state.control.authenticate(e.h["X-API-Key"]).tenant_id
    cp.create_user(tid, "mgr@acme.example", "Mia", "manager", "Sturdy-pass-2027")
    b = next(iter(e.invoices().values()))["buyer_id"]
    rid_a, rid_e = e.store.add_privacy_request(b, "access", ""), e.store.add_privacy_request(b, "erasure", "please")
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    page = e.c.get("/app/privacy").text
    assert "Privacy requests" in page and "Download their data" in page and "Erase personal details" in page
    exp = e.c.get(f"/app/privacy/{rid_a}/export")
    assert exp.status_code == 200 and json.loads(exp.text)["buyer"]["name"] and e.c.get("/app/privacy/nope/export").status_code == 404
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)
    r = e.c.post(f"/app/privacy/{rid_a}/close", content=f"csrf={tok}&status=rejected&outcome=", headers=FORM)
    assert "err=privacy_reason" in r.headers["location"]
    r = e.c.post(f"/app/privacy/{rid_a}/close", content=f"csrf={tok}&status=rejected&outcome=invoice+records+must+be+kept", headers=FORM)
    assert "msg=privacy_done" in r.headers["location"] and e.store.list_privacy_requests("rejected")[0]["outcome"].startswith("invoice records")
    assert "msg=privacy_done" in e.c.post(f"/app/privacy/{rid_e}/erase", content=f"csrf={tok}", headers=FORM).headers["location"]
    assert e.store.get_buyer(b)["mobile"] is None and "kept:" in e.store.list_privacy_requests("done")[0]["outcome"]
    e.c.cookies.clear()
    e.c.post("/app/login", content="email=mgr%40acme.example&password=Sturdy-pass-2027", headers=FORM)
    assert e.c.get("/app/privacy").status_code == 200 and e.c.post(f"/app/privacy/{rid_e}/close", content="csrf=x&status=done", headers=FORM).status_code == 403


def test_retention_deletes_only_old_technical_data(tmp_path):
    e = Env(tmp_path)
    iid = e.invoices()["INV/1"]["id"]
    old, new = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat(timespec="seconds"), datetime.now(timezone.utc).isoformat(timespec="seconds")
    e.store.add_event(iid, None, "view", {}, at=old); e.store.add_event(iid, None, "view", {}, at=new); e.store.add_event(iid, None, "promise", {"date": "2027-02-01"}, at=old)
    e.store.add_anomaly(iid, "DATE_CHANGED", "x", "r1"); e.store.dismiss_anomaly(e.store.list_anomalies()[0]["id"], "o")
    e.store.db.execute("UPDATE anomalies SET dismissed_at = ? WHERE tenant_id = ?", (old, e.store.tid))
    out = PV.run_retention(e.store)
    assert out == {"buyer_page_views": 1, "delivered_webhooks": 0, "dead_webhooks": 0, "dismissed_data_checks": 1}
    kinds = sorted(x["kind"] for x in e.store.events_for_invoice(iid))
    assert kinds == ["promise", "view"] and PV.run_retention(e.store) == {"buyer_page_views": 0, "delivered_webhooks": 0, "dead_webhooks": 0, "dismissed_data_checks": 0}


def test_breach_report_and_containment(tmp_path):
    e = Env(tmp_path)
    cp = e.app.state.control
    tid = cp.authenticate(e.h["X-API-Key"]).tenant_id
    cp.create_user(tid, "own@acme.example", "Olu", "owner", "Sturdy-pass-2027")
    _, extra = cp.create_key(tid, "factory", "connector")
    sec = BR.tenant_section(cp, tid, "2020-01-01T00:00:00+00:00")
    assert sec["holds"]["buyers_with_contact_details"] == 1 and sec["access"] == {"users": 1, "active_extra_keys": 1} and sec["audit_chain"]["ok"]
    md = BR.render([sec], "2020-01-01")
    assert "Containment checklist" in md and "contain-tenant" in md and "OFF: personal data is stored unencrypted" in md
    res = cp.contain_tenant(tid)
    assert cp.authenticate_scoped(extra) is None and cp.authenticate(e.h["X-API-Key"]) is None and cp.authenticate(res["new_key"]) and cp.authenticate_user("own@acme.example", "Sturdy-pass-2027") is None


def test_register_csv_shows_deadlines_lateness_and_neutralises_formulas():
    from dueclock.core import privacy as PV
    rows = [{"id": "a", "kind": "access", "buyer_name": "=cmd()", "created_at": "2027-01-01T10:00:00", "due_at": "2027-01-31T10:00:00", "status": "done", "handled_at": "2027-01-20T09:00:00", "outcome": "sent"},
            {"id": "b", "kind": "erasure", "buyer_name": "Orbit", "created_at": "2027-01-01T10:00:00", "due_at": "2027-01-31T10:00:00", "status": "done", "handled_at": "2027-02-03T09:00:00", "outcome": "kept: books"},
            {"id": "c", "kind": "correction", "buyer_name": "Orbit", "created_at": "2027-01-05T10:00:00", "due_at": "2027-02-04T10:00:00", "status": "open", "handled_at": None, "outcome": None},
            {"id": "d", "kind": "access", "buyer_name": "Orbit", "created_at": "2027-02-01T10:00:00", "due_at": "2027-03-03T10:00:00", "status": "open", "handled_at": None, "outcome": None}]
    out = list(__import__("csv").DictReader(__import__("io").StringIO(PV.register_csv(rows, "2027-02-10"))))
    assert [(r["answered_in_time"], r["days_to_close"], r["days_late_now"]) for r in out] == [("yes", "19", ""), ("no", "33", ""), ("", "", "6"), ("", "", "")]
    assert out[0]["buyer"].startswith("'") and not out[0]["buyer"].startswith("=")


def test_owner_can_download_the_register(tmp_path):
    e = Env(tmp_path)
    b = next(iter(e.invoices().values()))["buyer_id"]
    rid = e.store.add_privacy_request(b, "access", "")
    assert e.c.get("/app/privacy/register.csv").status_code in (303, 401, 403)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    r = e.c.get("/app/privacy/register.csv")
    assert r.status_code == 200 and rid in r.text and "attachment" in r.headers["content-disposition"] and "Download the full register" in e.c.get("/app/privacy").text
    assert any(a["action"] == "privacy.register_export" for a in e.store.audit_entries())


def test_one_formula_guard_covers_every_dangerous_start():
    from dueclock.core.csvsafe import cell
    assert [cell(x) for x in ("=1+1", "+1", "-2", "@SUM", "\tx", "\rx", "plain", "", 5, None, 1.5)] == ["'=1+1", "'+1", "'-2", "'@SUM", "'\tx", "'\rx", "plain", "", 5, None, 1.5]


def test_retention_removes_dead_webhook_rows_after_ninety_days_only(tmp_path):
    e = Env(tmp_path)
    e.store.add_webhook_endpoint("https://hooks.example.com/dc", ["*"])
    for _ in range(4):
        e.store.emit("webhook.test", {})
    rows = e.store.db.query("SELECT id FROM webhook_outbox WHERE tenant_id = ? ORDER BY id", (e.store.tid,))
    old, recent = (datetime.now(timezone.utc) - timedelta(days=100)).isoformat(timespec="seconds"), (datetime.now(timezone.utc) - timedelta(days=10)).isoformat(timespec="seconds")
    for (r, status, at) in zip(rows, ("dead", "dead", "pending", "sent"), (old, recent, old, old)):
        e.store.db.execute("UPDATE webhook_outbox SET status = ?, created_at = ? WHERE id = ? AND tenant_id = ?", (status, at, r["id"], e.store.tid))
    assert PV.run_retention(e.store)["dead_webhooks"] == 1
    left = sorted(r["status"] for r in e.store.db.query("SELECT status FROM webhook_outbox WHERE tenant_id = ?", (e.store.tid,)))
    assert left == ["dead", "pending", "sent"]                                  # the old dead one went; recent dead, old pending and old sent (not yet 30 d rule here) stay


def _linked(tmp_path, mobile=True):
    from tests.core.test_reminders import Env as REnv
    e = REnv(tmp_path, records=[{**rec(1, date_="2026-12-10")}] if mobile else [rec(1, date_="2026-12-10")])
    iid = e.invoices()["INV/1"]["id"]
    if not mobile:
        e.store.db.execute("UPDATE buyers SET mobile = NULL WHERE tenant_id = ?", (e.store.tid,))
    return e, e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]


def test_privacy_request_is_confirmed_with_a_phone_code_and_the_owner_sees_it(tmp_path):
    e, tok = _linked(tmp_path)
    r = e.c.post(f"/p/{tok}/privacy", content="kind=access", headers=FORM)
    assert r.status_code == 303 and "/privacy/verify?rid=" in r.headers["location"]
    rid = r.headers["location"].split("rid=")[1].split("&")[0]
    code = e.sender.sent[-1]["vars"][0]
    page = e.c.get(r.headers["location"]).text
    assert "phone ending 2345" in page and "98450" not in page and 'name="code"' in page             # last four only, never the number
    bad = e.c.post(f"/p/{tok}/privacy/verify", content=f"rid={rid}&code=000000", headers=FORM)
    assert "err=1" in bad.headers["location"] and "not right" in e.c.get(bad.headers["location"]).text
    assert e.store.get_privacy_request(rid)["verified_last4"] is None
    ok = e.c.post(f"/p/{tok}/privacy/verify", content=f"rid={rid}&code={code}", headers=FORM)
    assert "done=priv_verified" in ok.headers["location"] and "confirmed as coming from you" in e.c.get(ok.headers["location"]).text
    assert e.store.get_privacy_request(rid)["verified_last4"] == "2345" and any(a["action"] == "privacy.verified" for a in e.store.audit_entries())
    assert e.c.post(f"/p/{tok}/privacy/verify", content=f"rid={rid}&code={code}", headers=FORM).status_code == 303         # a spent code does nothing more
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    assert "Confirmed by a code sent to the buyer's phone ending 2345" in e.c.get("/app/privacy").text


def test_unconfirmed_requests_are_flagged_and_other_cases_do_not_send_codes(tmp_path):
    e, tok = _linked(tmp_path)
    n = len(e.sender.sent)
    wd = e.c.post(f"/p/{tok}/privacy", content="kind=withdraw", headers=FORM)
    assert "verify" not in wd.headers["location"] and len(e.sender.sent) == n                                          # stopping reminders needs no proof
    r = e.c.post(f"/p/{tok}/privacy", content="kind=erasure", headers=FORM)
    rid = r.headers["location"].split("rid=")[1].split("&")[0]
    skipped = e.c.get(f"/p/{tok}/privacy?done=priv")
    assert skipped.status_code == 200 and "Thank you. Your request was recorded" in skipped.text
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    assert "Not confirmed by phone code" in e.c.get("/app/privacy").text
    again = e.c.post(f"/p/{tok}/privacy/verify", content=f"rid={rid}&resend=1", headers=FORM)
    assert again.status_code == 303 and len(e.sender.sent) == n + 1                                                       # the first code was sent at request time; a resend within a minute is refused
    assert e.c.get(f"/p/{tok}/privacy/verify?rid=nope").status_code == 303 and e.c.post(f"/p/{tok}/privacy/verify", content="rid=nope&code=123456", headers=FORM).status_code == 303
    e2, tok2 = _linked(tmp_path / "nophone", mobile=False)
    r2 = e2.c.post(f"/p/{tok2}/privacy", content="kind=access", headers=FORM)
    assert "verify" not in r2.headers["location"] and not e2.sender.sent                                                  # no phone on file: works as before, flagged for the owner
