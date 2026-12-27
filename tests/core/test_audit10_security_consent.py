"""Security and consent faults found by the audit of 27 December."""
import pytest

from dueclock.core import privacy
from dueclock.core.buyer_assistant import is_bare_stop
from dueclock.core.privacy import erase_buyer
from tests.core.test_reminders import Env, rec


def test_an_idempotent_replay_needs_a_working_key(tmp_path):
    e = Env(tmp_path)
    h = {**e.h, "Idempotency-Key": "k-1"}
    body = {"url": "https://example.com/hook", "events": ["payment.matched"]}
    first = e.c.post("/v1/webhook-endpoints", json=body, headers=h)
    assert first.status_code == 200, first.text
    again = e.c.post("/v1/webhook-endpoints", json=body, headers=h)
    assert again.headers.get("idempotent-replay") == "true" and again.json().get("secret") is None
    stored = e.app.state.control.db.query("SELECT body FROM idempotency WHERE scope <> 'signed-out'")
    assert first.json()["secret"] not in str(stored)
    e.app.state.control.contain_tenant(e.tid)
    assert e.c.post("/v1/webhook-endpoints", json=body, headers=h).status_code == 401


def test_a_junk_key_writes_nothing(tmp_path):
    e = Env(tmp_path)
    for i in range(3):
        e.c.post("/v1/reminders/run", headers={"X-API-Key": f"junk{i}", "Idempotency-Key": "x"})
    assert e.app.state.control.db.query("SELECT * FROM idempotency") == []


def test_a_signed_out_cookie_stays_signed_out(tmp_path):
    e = Env(tmp_path)
    r = e.c.post("/app/login", data={"key": e.h["X-API-Key"]})
    cookie = r.cookies["dc_session"]
    page = e.c.get("/app")
    assert page.status_code == 200
    csrf = page.text.split('name="csrf" value="')[1].split('"')[0]
    e.c.post("/app/logout", data={"csrf": csrf})
    e.c.cookies.set("dc_session", cookie)
    assert e.c.get("/app").status_code == 303


def test_a_huge_public_scan_is_refused_before_it_is_read(tmp_path):
    e = Env(tmp_path)
    assert e.c.post("/exposure-scan", content=b"a" * (3 * 1024 * 1024 + 1)).status_code == 413
    assert e.c.post("/v1/webhooks/whatsapp", content=(b"a" * 600_000 for _ in range(2))).status_code == 413


def test_an_adviser_email_cannot_be_taken_by_a_business_user(tmp_path):
    e = Env(tmp_path)
    cp = e.app.state.control
    cp.create_adviser("ca@example.com", "CA", "a long enough passphrase 1!")
    with pytest.raises(ValueError):
        cp.create_user(e.tid, "ca@example.com", "x", "viewer", "a long enough passphrase 2!")


def test_email_consent_does_not_move_to_a_new_address(tmp_path):
    e = Env(tmp_path)
    bid = e.invoices()["INV/1"]["buyer_id"]
    e.store.set_contact(bid, "old@example.com", "email", ["email"], "owner")
    e.store.set_buyer_contact_fields(bid, None, "other@example.com")
    assert "email" not in (e.store.get_buyer(bid)["consent_channels"] or "")


@pytest.mark.parametrize("text", ["Please stop", "stop messaging me", "Stop sending reminders", "STOP \U0001f64f", "don't send messages"])
def test_plain_requests_to_stop_are_understood(text):
    assert is_bare_stop(text)


@pytest.mark.parametrize("text", ["the truck will stop at the gate", "we will not stop payment", "stop payment of cheque"])
def test_passing_remarks_do_not_opt_anyone_out(text):
    assert not is_bare_stop(text)


def test_erasure_takes_the_name_out_of_free_text_and_bank_records(tmp_path):
    from dueclock.core import reconcile
    e = Env(tmp_path, records=[rec(1, date_="2026-12-01")], optin=False)
    bid = e.invoices()["INV/1"]["buyer_id"]
    e.c.put(f"/v1/buyers/{bid}/opt-in", json={"source": "Ramesh Kulkarni said yes"}, headers=e.h)
    text = "Date,Narration,Debit,Credit\n20/12/2026,UPI/RAMESH KULKARNI/9845012345@ybl/INV1,,100000.00\n"
    e.c.post("/v1/credits/import", json={"format": "csv", "text": text}, headers=e.h)
    credit = e.store.list_credits()[0]
    reconcile.assign_manually(e.store, credit["id"], [{"invoice_id": e.invoices()["INV/1"]["id"], "invoice_number": "INV/1", "paise": 10_000_000}], "owner")
    assert privacy.export_buyer(e.store, bid)["bank_payments_matched_to_you"]
    erase_buyer(e.store, bid, "owner")
    everything = str([e.store.db.query(f"SELECT * FROM {t} WHERE tenant_id = ?", (e.tid,)) for t in ("buyers", "bank_credits", "consent_ledger", "privacy_requests", "audit_log", "payer_aliases")])
    assert "Ramesh" not in everything and "RAMESH" not in everything and "9845012345" not in everything
    assert e.store.get_credit(credit["id"])["amount_paise"] == 10_000_000


def test_public_scan_posts_are_limited_per_address(tmp_path):
    e = Env(tmp_path, records=[rec(1)])
    codes = [e.c.post("/exposure-scan/r/x/delete", follow_redirects=False).status_code for _ in range(61)]
    assert codes[-2:] == [303, 429]
