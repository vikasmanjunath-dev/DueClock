"""F02: a double click, a resent form or a retried upload must not count anything twice."""
from urllib.parse import urlencode

from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}
CSV = "Date,Narration,Debit,Credit\n10/01/2027,NEFT ZENITH TOOLING INV/1,,40000.00\n"


def setup(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10"), rec(2, date_="2026-10-10")])
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    e.iid = e.invoices()["INV/1"]["id"]
    e.buyer = e.store.get_invoice(e.iid)["buyer_id"]
    e.csrf = e.c.get(f"/app/invoices/{e.iid}").text.split('name="csrf" value="')[1].split('"')[0]
    return e


def post(e, path, **data):
    return e.c.post(path, content=urlencode({"csrf": e.csrf, **data}, doseq=True), headers=FORM, follow_redirects=False)


def state(e):
    rows = e.store.export_rows(True)
    return {t: len(v) for t, v in rows.items() if t not in ("audit", "audit_log")}, sorted((i["invoice_number"], i["status"], i["outstanding_paise"], int(i.get("unposted_paise") or 0)) for i in e.store.list_invoices(True))


def twice(e, action):
    first = action()
    assert first.status_code < 400, first.text
    after_one = state(e)
    second = action()
    assert second.status_code < 500
    return after_one, state(e)


def check(e, action):
    one, two = twice(e, action)
    assert one == two


def test_bank_statement_imported_twice(tmp_path):
    e = setup(tmp_path)
    check(e, lambda: e.c.post("/v1/credits/import", json={"format": "csv", "text": CSV}, headers=e.h))


def test_match_confirmed_and_rejected_twice(tmp_path):
    e = setup(tmp_path)
    e.c.post("/v1/credits/import", json={"format": "csv", "text": CSV}, headers=e.h)
    m = e.store.matches_for_credit(e.store.list_credits()[0]["id"])[0]["id"]
    check(e, lambda: post(e, f"/app/matches/{m}/confirm"))
    check(e, lambda: post(e, f"/app/matches/{m}/unconfirm"))


def test_credit_note_entered_twice(tmp_path):
    e = setup(tmp_path)
    check(e, lambda: post(e, f"/app/invoices/{e.iid}/adjustments", kind="credit_note", date="2027-01-05", amount="10000"))


def test_follow_up_saved_twice(tmp_path):
    e = setup(tmp_path)
    check(e, lambda: post(e, f"/app/buyers/{e.buyer}/followups", kind="call", outcome="promised", note="Says Friday", promised="2027-01-15", **{"bill_" + e.iid: "on"}))


def test_consent_and_contact_saved_twice(tmp_path):
    e = setup(tmp_path)
    check(e, lambda: post(e, f"/app/buyers/{e.buyer}/consent", opt_in="yes", back="record"))
    check(e, lambda: post(e, f"/app/buyers/{e.buyer}/contact", mobile="9876500001", email="a@example.com"))


def test_dispute_raised_and_resolved_twice(tmp_path):
    e = setup(tmp_path)
    tok = e.c.post(f"/v1/invoices/{e.iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    check(e, lambda: e.c.post(f"/p/{tok}/dispute", content="reason=Other&note=short", headers=FORM, follow_redirects=False))
    check(e, lambda: post(e, f"/app/invoices/{e.iid}/dispute/resolve", outcome="not_valid", note="", reply="Signed challan"))


def test_buyer_promise_sent_twice(tmp_path):
    e = setup(tmp_path)
    tok = e.c.post(f"/v1/invoices/{e.iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    check(e, lambda: e.c.post(f"/p/{tok}/promise", content="date=2027-01-20", headers=FORM, follow_redirects=False))


def test_reminders_run_twice(tmp_path):
    e = setup(tmp_path)
    check(e, lambda: e.c.post("/v1/reminders/run", headers=e.h))


def test_the_same_amount_again_with_another_note_is_a_second_entry(tmp_path):
    e = setup(tmp_path)
    body = {"kind": "credit_note", "date": "2027-01-05", "amount": 10000, "note": "CN-1"}
    url = f"/v1/invoices/{e.iid}/adjustments"
    assert e.c.post(url, json=body, headers=e.h).status_code == 200
    assert e.c.post(url, json=body, headers=e.h).status_code == 409
    assert e.c.post(url, json={**body, "note": "CN-2"}, headers=e.h).status_code == 200
    assert len(e.store.list_adjustments(e.iid)) == 2
    page = post(e, f"/app/invoices/{e.iid}/adjustments", kind="credit_note", date="2027-01-05", amount="10000", note="CN-1")
    assert "err=already_recorded" in page.headers["location"]


def test_part_of_a_credit_assigned_by_hand_twice(tmp_path):
    e = setup(tmp_path)
    e.c.post("/v1/credits/import", json={"format": "csv", "text": "Date,Narration,Debit,Credit\n10/01/2027,NEFT UNKNOWN,,40000.00\n"}, headers=e.h)
    cid = e.store.list_credits()[0]["id"]
    check(e, lambda: post(e, f"/app/credits/{cid}/manual", invoice_id=e.iid, amount="10000"))
