"""Refusals on the upload, terms-code and database-reconnect paths."""
from dueclock.core.messaging import MockSender, SendResult
from dueclock.core.store import Database
from tests.core.test_reminders import Env
from tests.core.test_terms_digest_explain import accept_flow

FORM = {"content-type": "application/x-www-form-urlencoded"}


def test_pdf_upload_refuses_the_signed_out_the_broken_and_the_unreadable(tmp_path):
    e = Env(tmp_path)
    r = e.c.post("/app/credits/import-pdf", content="x", headers=FORM)
    assert r.status_code == 303 and r.headers["location"].endswith("/app/login")
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    broken = e.c.post("/app/credits/import-pdf", content="--nothing", headers={"content-type": "multipart/form-data; boundary=zzz"})
    assert broken.status_code in (303, 403) and broken.status_code != 500
    csrf = e.c.get("/app/payments").text.split('name="csrf" value="')[1].split('"')[0]
    empty = e.c.post("/app/credits/import-pdf", data={"csrf": csrf}, files={"file": ("s.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")})
    assert empty.status_code == 303 and "err=invalid" in empty.headers["location"]


def test_terms_code_without_an_offer_goes_back_and_a_failed_send_says_so(tmp_path):
    e, bid = accept_flow(tmp_path)
    inv = e.invoices()["INV/2"]["id"]
    token = e.c.post(f"/v1/invoices/{inv}/link", headers=e.h).json()["url"].split("/p/")[1]
    r = e.c.post(f"/p/{token}/terms/code", headers=FORM)
    assert r.status_code == 303 and r.headers["location"].startswith(f"/p/{token}/terms") and not e.sender.sent
    e.c.post(f"/v1/buyers/{bid}/terms?days=30", headers=e.h)
    e.sender.script = [SendResult(False, error="HTTP 500", retryable=True)]
    r = e.c.post(f"/p/{token}/terms/code", headers=FORM)
    assert r.status_code == 502 and "could not send the code" in r.text and "HTTP 500" not in r.text
    assert any(a["action"] == "terms.code_failed" for a in e.store.audit_entries())


def test_a_dropped_connection_is_reopened_once_and_the_statement_run_again(tmp_path):
    db = Database("sqlite:///" + str(tmp_path / "x.db"))
    db.execute("CREATE TABLE t (n INTEGER)")
    real, calls = db.conn, []

    class Dropped:
        def cursor(self):
            class C:
                def execute(self, *a):
                    raise ConnectionError("server closed the connection")
            return C()

    def reconnect():
        calls.append(1)
        db.conn = real

    db._lost = lambda e: isinstance(e, ConnectionError)
    db._reconnect, db.conn = reconnect, Dropped()
    assert db.execute("INSERT INTO t (n) VALUES (?)", (1,)) == 1 and calls == [1]
    assert db.query("SELECT n FROM t") == [{"n": 1}]


BUYER_POSTS = ["received", "privacy", "privacy/verify", "terms/code", "terms", "recon", "promise", "dispute", "dispute/file"]


def test_every_buyer_form_refuses_a_dead_link_the_same_way(tmp_path):
    e = Env(tmp_path)
    for path in BUYER_POSTS:
        r = e.c.post(f"/p/forged.token/{path}", content="a=b", headers=FORM)
        assert r.status_code == 404 and "<html" in r.text, (path, r.status_code)


def test_every_buyer_form_stops_after_too_many_actions(tmp_path):
    e = Env(tmp_path)
    inv = e.invoices()["INV/1"]["id"]
    token = e.c.post(f"/v1/invoices/{inv}/link", headers=e.h).json()["url"].split("/p/")[1]
    link_id = e.store.list_links(inv)[0]["id"]
    before = {p: e.c.post(f"/p/{token}/{p}", content="a=b", headers=FORM).status_code for p in BUYER_POSTS}
    assert all(code < 500 for code in before.values()), before
    for _ in range(12):
        e.store.add_event(inv, link_id, "promise", {}, at=e.now.isoformat(timespec="seconds"))
    limited = {p: e.c.post(f"/p/{token}/{p}", content="a=b", headers=FORM).status_code for p in BUYER_POSTS}
    assert sum(code == 429 for code in limited.values()) >= 6 and all(code < 500 for code in limited.values()), limited
