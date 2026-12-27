"""A refused owner form comes back with what was typed still in it, and the reason beside it. Passwords and keys never come back."""
import html as H
import re
from urllib.parse import urlencode

import pytest

from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}
EVIL = '"><script>x</script> & co'


class Owner:
    def __init__(self, tmp_path):
        self.e = Env(tmp_path, records=[rec(1)], optin=False)
        self.c = self.e.c
        self.c.post("/app/login", content="key=" + self.e.h["X-API-Key"], headers=FORM)
        self.iid = self.e.invoices()["INV/1"]["id"]
        self.token = re.search(r'name="csrf" value="([0-9a-f]+)"', self.c.get("/app/settings").text).group(1)
        self.store = self.e.app.state.control.store_for(self.e.app.state.control.authenticate(self.e.h["X-API-Key"]))
        self.buyer = self.store.list_buyer_contacts()[0]["id"]

    def refused(self, path, err, **typed):
        r = self.c.post(path, content=urlencode({"csrf": self.token, **typed}, doseq=True), headers=FORM, follow_redirects=False)
        assert r.status_code == 303, r.status_code
        where = r.headers["location"]
        assert where.endswith("?err=" + err), where                       # only a code in the address, nothing personal
        return self.c.get(where).text, where


@pytest.fixture()
def owner(tmp_path):
    return Owner(tmp_path)


def form(page, action, has=""):
    found = [f for f in re.findall(r"<form\b[^>]*>.*?</form>", page, re.S) if re.search(rf'action="?{re.escape(action)}["\s>?]', f) and has in f]
    assert found, action
    return found[0]


def value(html, name):
    """What the named control would send back."""
    area = re.search(rf'<textarea\b[^>]*name="{name}"[^>]*>(.*?)</textarea>', html, re.S)
    if area:
        return H.unescape(area.group(1))
    select = re.search(rf'<select\b[^>]*name="{name}"[^>]*>(.*?)</select>', html, re.S)
    if select:
        got = re.search(r'<option(?: value="([^"]*)")? selected>([^<]*)', select.group(1))
        return got and (got.group(1) if got.group(1) is not None else got.group(2))
    tags = [t for t in re.findall(r"<input\b[^>]*>", html) if f'name="{name}"' in t]
    assert tags, name
    if 'type="checkbox"' in tags[0]:
        return " checked" in tags[0]
    got = re.search(r' value="([^"]*)"', tags[0])
    return H.unescape(got.group(1)) if got else ""


def beside(page, name):
    """The reason is once on the page beside the form, and the named field points to it."""
    assert page.count('id="err_field"') == 1
    if name:
        assert re.search(rf'<(input|select|textarea)\b[^>]*aria-invalid="true"[^>]*name="{name}"|<(input|select|textarea)\b[^>]*name="{name}"[^>]*aria-invalid="true"', page), name


def check(page, action, expected, field=None, has=""):
    f = form(page, action, has)
    for name, want in expected.items():
        assert value(f, name) == want, name
    assert "<script>x" not in page
    beside(page, field)


@pytest.mark.parametrize("path,err,typed,field", [
    ("adjustments", "invalid_amount", {"kind": "tds", "date": "2027-01-05", "amount": "12x", "note": EVIL}, "amount"),
    ("adjustments", "invalid_date", {"kind": "advance", "date": "2099-01-01", "amount": "50", "note": "cheque 12"}, "date"),
    ("terms", "invalid_days", {"days": "90", "note": EVIL}, "days"),
])
def test_invoice_entry_forms(owner, path, err, typed, field):
    action = f"/app/invoices/{owner.iid}/{path}"
    check(owner.refused(action, err, **typed)[0], action, typed, field)


def test_consent_form(owner):
    action = f"/app/invoices/{owner.iid}/optin"
    page, _ = owner.refused(action, "invalid_email", opt="yes", confirm="on", ch_sms="on", ch_email="on", email="ravi@", preferred="email")
    check(page, action, {"confirm": True, "ch_sms": True, "ch_email": True, "email": "ravi@", "preferred": "email"}, "email")
    assert "<details open" in form(page, action)


def test_dispute_resolution_form(owner):
    owner.store.db.execute("UPDATE invoices SET status = 'DISPUTED' WHERE id = ?", (owner.iid,))
    action = f"/app/invoices/{owner.iid}/dispute/resolve"
    typed = {"note": "Spoke to stores", "reply": EVIL}
    check(owner.refused(action, "invalid", outcome="zzz", **typed)[0], action, typed)


def test_evidence_upload_keeps_kind_and_note(owner):
    action = f"/app/invoices/{owner.iid}/evidence"
    r = owner.c.post(action, data={"csrf": owner.token, "kind": "PO", "note": "signed copy"}, files={"file": ("a.exe", b"MZ", "application/octet-stream")}, follow_redirects=False)
    assert r.headers["location"].endswith("err=badfile")
    check(owner.c.get(r.headers["location"]).text, action, {"kind": "PO", "note": "signed copy"})


def test_pdf_statement_upload_says_why_beside_its_form(owner):
    r = owner.c.post("/app/credits/import-pdf", data={"csrf": owner.token}, files={"file": ("s.pdf", b"no", "application/pdf")}, follow_redirects=False)
    page = owner.c.get(r.headers["location"]).text
    beside(page, None)
    assert page.index('id="err_field"') > page.index('action="/app/credits/import"')


def test_bank_csv_paste(owner):
    text = "Date,Wrong\n01/01/2027," + EVIL
    page, _ = owner.refused("/app/credits/import", "nothing_imported", text=text)
    check(page, "/app/credits/import", {"text": text})


def test_manual_bank_assignment(owner):
    csv = 'Date,Narration,Withdrawal Amt,Deposit Amt\n18/01/27,NEFT SOMEONE,,"5,000.00"\n'
    owner.c.post("/app/credits/import", content=urlencode({"csrf": owner.token, "text": csv}), headers=FORM)
    cid = owner.store.list_credits()[0]["id"]
    action = f"/app/credits/{cid}/manual"
    typed = {"invoice_id": owner.iid, "amount": "12abc"}
    check(owner.refused(action, "invalid", **typed)[0], action, typed)


@pytest.mark.parametrize("path,err,typed,field", [
    ("/app/settings/grievance", "grievance_bad", {"name": EVIL, "email": "accounts@"}, "email"),
    ("/app/settings/bot/pair", "bot_invalid", {"mobile": "98450"}, "mobile"),
])
def test_settings_forms(owner, path, err, typed, field):
    check(owner.refused(path, err, **typed)[0], path, typed, field)


def test_add_person_keeps_everything_but_the_password(owner):
    typed = {"name": "Asha " + EVIL, "email": "asha@firm.example", "role": "accountant"}
    page, where = owner.refused("/app/users", "user_password", password="short1", **typed)
    check(page, "/app/users", typed, "password")
    assert "short1" not in page and "asha" not in where
    assert "short1" not in str(owner.store.db.query("SELECT v FROM tenant_settings"))


def test_update_person(owner):
    owner.c.post("/app/users", content=urlencode({"csrf": owner.token, "name": "A", "email": "a@firm.example", "role": "viewer", "password": "Long-enough-pw-1"}), headers=FORM)
    uid = owner.e.app.state.control.list_users(owner.store.tid)[0]["id"]
    action = f"/app/users/{uid}/update"
    page, _ = owner.refused(action, "user_password", role="manager", active="no", password="short1")
    check(page, action, {"role": "manager", "active": "no"}, "password")
    assert "short1" not in page


def test_adviser_grant(owner):
    typed = {"email": "nobody@firm.example", "role": "accountant"}
    check(owner.refused("/app/advisers/grant", "adviser_unknown", **typed)[0], "/app/advisers/grant", typed, "email")


def test_privacy_decline_stays_open_with_the_reason(owner):
    owner.store.add_privacy_request(owner.buyer, "erasure", "please")
    rid = owner.store.list_privacy_requests("open")[0]["id"]
    action = f"/app/privacy/{rid}/close"
    page, _ = owner.refused(action, "privacy_reason", status="rejected", outcome="   ")
    f = form(page, action, 'value="rejected"')
    assert value(f, "outcome") == "   "
    beside(page, "outcome")
    assert '<details class="confirm" open>' in page
    assert 'aria-invalid' not in form(page, action, 'value="done"')


def test_buyer_follow_up(owner):
    action = f"/app/buyers/{owner.buyer}/followups"
    typed = {"kind": "visit", "outcome": "promised", "note": "Met Ravi. " + EVIL, "promised": "2027-01-20", "next": "2020-01-01", f"bill_{owner.iid}": "on"}
    page, _ = owner.refused(action, "invalid_date", **typed)
    check(page, action, {**typed, f"bill_{owner.iid}": True}, "next")
    assert "not in the future" not in page


def test_buyer_contact(owner):
    action = f"/app/buyers/{owner.buyer}/contact"
    typed = {"mobile": "+91 98450 99999", "email": "bad@"}
    check(owner.refused(action, "invalid_email", **typed)[0], action, typed, "email")


@pytest.mark.parametrize("back", ["", "record"])
def test_buyer_consent_is_explained_at_the_tick_box(owner, back):
    action = f"/app/buyers/{owner.buyer}/consent"
    page, _ = owner.refused(action, "consent", opt="yes", back=back)
    check(page, action, {}, "confirm")


def test_contacts_problem_is_beside_the_pasted_text(owner):
    page = owner.c.post("/app/contacts", content=urlencode({"csrf": owner.token, "text": "nothing useful"}), headers=FORM).text
    assert "nothing useful" in form(page, "/app/contacts") and 'id="ct_err"' in form(page, "/app/contacts")


def test_adviser_bulk_action_keeps_the_ticks(owner):
    control = owner.e.app.state.control
    control.create_adviser("ca@firm.example", "CA", "Long-enough-pw-1")
    control.grant_adviser(owner.store.tid, "ca@firm.example", "manager", "owner")
    owner.c.cookies.clear()
    owner.c.post("/app/login", content=urlencode({"email": "ca@firm.example", "password": "Long-enough-pw-1"}), headers=FORM)
    token = re.search(r'name="csrf" value="([0-9a-f]+)"', owner.c.get("/app/clients").text).group(1)
    page = owner.c.post("/app/clients/bulk", content=urlencode({"csrf": token, "action": "resume", "tenant": owner.store.tid}), headers=FORM).text
    assert value(page, "tenant") is True and value(form(page, "/app/clients/bulk"), "action") == "resume"
    beside(page, None)


def test_kept_values_are_used_once_and_not_by_another_session(owner):
    action = f"/app/buyers/{owner.buyer}/contact"
    r = owner.c.post(action, content=urlencode({"csrf": owner.token, "email": "typed-once@"}), headers=FORM, follow_redirects=False)
    where = r.headers["location"]
    mine = dict(owner.c.cookies)
    owner.c.cookies.clear()
    owner.c.post("/app/login", content="key=" + owner.e.h["X-API-Key"], headers=FORM)
    assert "typed-once@" not in owner.c.get(where).text
    owner.c.cookies.clear()
    owner.c.cookies.update(mine)
    assert "typed-once@" in owner.c.get(where).text
    assert "typed-once@" not in owner.c.get(where).text
    assert "typed-once@" not in str(owner.store.db.query("SELECT v FROM tenant_settings"))


def test_held_values_are_encrypted_at_rest_and_erasure_clears_them(tmp_path):
    import os

    from dueclock.core.polish import keep, take
    from dueclock.core.store import Database, TenantStore
    from dueclock.core.vault import Vault

    store = TenantStore(Database(str(tmp_path / "held.db")), "t1", vault=Vault({"k1": os.urandom(32)}))
    tid = "t1"
    keep(store, "n1", 1000, "/app/x", "invalid_mobile", {"action": "/app/x", "values": {"mobile": ["9800000123"]}})
    raw = str(store.db.query("SELECT v FROM tenant_settings WHERE tenant_id = ?", (tid,)))
    assert "9800000123" not in raw
    assert take(store, "n1", 1001, "/app/x", "invalid_mobile")["values"]["mobile"] == ["9800000123"]
    keep(store, "n2", 1000, "/app/x", "invalid_mobile", {"action": "/app/x", "values": {"mobile": ["9800000123"]}})
    store.anonymise_buyer("0" * 16)
    assert take(store, "n2", 1001, "/app/x", "invalid_mobile") is None
