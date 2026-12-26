"""The remaining branches: scheduler failures, weekly report, digest CSV, filing readiness, review pack entries, bank PDF rows, rule-change comparison and owner refusals."""
import csv
import io
import logging
from dataclasses import replace
from datetime import date, datetime

from dueclock.core import bank_import, digest, filing_pack, impact, review_pack
from dueclock.core.clock import InvoiceFacts, SupplierFacts
from dueclock.core.messaging import SendResult
from dueclock.core.rates import RateTable
from tests.core.test_reminders import Env

FORM = {"content-type": "application/x-www-form-urlencoded"}


def test_weekly_report_refusals_and_failures():
    class Store:
        settings = {"weekly_enabled": "1"}
        supplier = {"email": "bad"}

        def get_setting(self, k):
            return self.settings.get(k)

        def set_setting(self, k, v):
            self.settings[k] = v

        def get_supplier(self):
            return self.supplier

        def snapshot_on_or_before(self, day):
            return {"day": "2026-01-05", "totals": {}}

        def record_snapshot(self, *a):
            pass

    class Sender:
        def send_text(self, **kw):
            return SendResult(False, error="smtp 451", retryable=True)

    totals = {"outstanding": 0.0, "overdue": 0.0, "overdue_count": 0, "interest": 0.0}
    make = lambda s, d: {"totals": totals, "text": "t", "subject": "s"}
    monday = datetime(2026, 1, 5, 9, 0)
    s = Store()
    assert digest.snapshot_and_weekly(s, {"email": Sender()}, monday, make) == "no email address or no email sender"
    s.supplier = {"email": "a@b.test"}
    assert digest.snapshot_and_weekly(s, {"email": Sender()}, monday, make) == "send failed: smtp 451" and "weekly_last" not in s.settings


def test_digest_spreadsheet_leaves_out_paid_invoices():
    view = lambda n, out: {"buyer_name": "B", "invoice_number": n, "invoice_date": "2026-01-01", "outstanding": out, "status": "OPEN",
                           "clock": {"due_date": "2026-02-01", "overdue_days": 3, "interest": 1.0, "coverage": "COVERED"}}
    rows = list(csv.reader(io.StringIO(digest.receivables_csv([view("paid", 0.0), view("open", 5.0)]))))
    assert [r[1] for r in rows[1:]] == ["open"]


def test_filing_readiness_flags_missing_registration_date_and_a_dispute():
    inv = {"label": "INV/1", "evidence": [], "activity": [{"kind": "dispute"}], "certificate": {"result": {"review_flags": [], "covered": True}, "inputs": {"invoice": {"delivery_date": None, "has_written_agreement": False}}}, "reminders": []}
    text = " ".join(g["item"] for g in filing_pack.readiness({"udyam_number": "UDYAM-KA-03-0012345"}, [inv], []))
    assert "registration date is missing" in text and "raised a dispute" in text


def test_review_pack_reports_unknown_cases_and_bad_numbers(tmp_path):
    from openpyxl import load_workbook
    path = str(tmp_path / "p.xlsx")
    review_pack.build_workbook(path)
    wb = load_workbook(path)
    ws = wb["Cases"]
    header = next(r for r in range(1, 12) if any(c.value == "ID" for c in ws[r]))
    col = {c.value: c.column for c in ws[header]}
    ws.cell(row=header + 1, column=col["REVIEWER: correct interest (INR)"], value="about ten")
    ws.cell(row=header + 2, column=col["ID"], value="ZZ-99")
    wb.save(path)
    problems = " | ".join(review_pack.read_decisions(path)["problems"])
    assert "is not a number" in problems and "not a case in this version" in problems, problems


def test_bank_statement_line_without_an_amount_is_reported():
    res = bank_import.parse_pdf_text("18/01/27 UPI/1/SOMEONE\nref 889900\n19/01/27 UPI/2/OTHER 6,000.00 Cr 9,000.00")
    assert any("no amount found" in x for x in res.errors), res.errors


def test_a_rule_change_that_moves_the_due_date_is_listed():
    base = impact.Config(RateTable.default())
    from dueclock.core import rules
    stricter = replace(rules.MSMED_2006, no_agreement_days=10)
    after = impact.Config(RateTable.default(), ruleset=stricter)
    items = [("INV/1", InvoiceFacts(invoice_date=date(2026, 1, 1), outstanding=1000.0), SupplierFacts("MICRO", "MANUFACTURING", date(2024, 1, 1)))]
    res = impact.compare(items, base, after, date(2026, 6, 1))
    assert res["changed"] == 1 and res["details"][0]["due_date"] == ["2026-01-16", "2026-01-11"], res


def test_a_failing_digest_or_alert_is_logged_and_the_run_finishes(tmp_path, monkeypatch, caplog):
    from dueclock.core import alerting
    from dueclock.core.scheduler import ReminderScheduler
    e = Env(tmp_path)

    class Mail:
        def send_text(self, **kw):
            return SendResult(True)

    engine = e.app.state.engine
    engine.channel_senders["email"] = Mail()
    s = ReminderScheduler(e.app.state.control, engine, first_delay_s=0)
    s.digest_fn = lambda store, today: {}

    def broken_digest(*a):
        raise RuntimeError("digest broke")

    monkeypatch.setattr(digest, "send_if_due", broken_digest)
    monkeypatch.setenv("DUECLOCK_ALERT_EMAIL", "ops@example.test")

    def boom(*a):
        raise RuntimeError("alert broke")

    monkeypatch.setattr(alerting, "deliver", boom)
    with caplog.at_level(logging.ERROR, logger="dueclock.scheduler"):
        out = s.run_once()
    assert "digest failed for tenant" in caplog.text and "alert delivery failed" in caplog.text and out["tenants"] >= 1, (caplog.text[-600:], out)


def test_owner_screen_refusals(tmp_path):
    e = Env(tmp_path)
    iid = e.c.get("/v1/invoices", headers=e.h).json()["invoices"][0]["id"]
    for url in ("/app/contacts", "/app/users", "/app/privacy", "/app/approvals", "/app/treds", "/app/report", "/app/insights.csv", "/app/export.zip",
                "/app/worklist", "/app/ask", "/app/clients", "/app/settings", f"/app/invoices/{iid}/certificate", f"/app/invoices/{iid}/filing-pack"):
        r = e.c.get(url)
        assert r.status_code in (303, 401, 403, 404) and r.status_code != 500, (url, r.status_code)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    e.store.db.execute("UPDATE invoices SET status = 'PAID' WHERE tenant_id = ?", (e.tid,))
    r = e.c.get(f"/app/invoices/{iid}/filing-pack")
    assert r.status_code == 303 and "err=nopack" in r.headers["location"], (r.status_code, r.headers.get("location"))


def test_api_refuses_a_missing_key_an_oversized_sync_and_an_oversized_file(tmp_path, monkeypatch):
    from dueclock.core import api, evidence
    e = Env(tmp_path)
    assert e.c.get("/v1/connector/ping").status_code == 401 and e.c.get("/v1/connector/ping", headers={"X-API-Key": "dc_wrong"}).status_code == 401
    monkeypatch.setattr(api, "MAX_RECORDS", 0)
    r = e.c.post("/v1/connector/sync", json={"connector_version": "0.1", "records": [{"invoice_number": "x", "invoice_date": "2027-01-01",
                                                                                     "buyer_name": "b", "amount": 1, "pending_amount": 1}]}, headers=e.h)
    assert r.status_code == 413 and "max 0 records" in r.text, r.text
    monkeypatch.setattr(evidence, "MAX_BYTES", 4)
    iid = e.c.get("/v1/invoices", headers=e.h).json()["invoices"][0]["id"]
    r = e.c.post(f"/v1/invoices/{iid}/evidence", json={"kind": "PO", "filename": "a.pdf", "content_base64": "JVBERi0xLjQK" * 3}, headers=e.h)
    assert r.status_code in (413, 422) and "larger than" in r.text, r.text


def test_owner_cannot_demote_the_last_owner_or_set_a_weak_password(tmp_path):
    e = Env(tmp_path)
    cp = e.app.state.control
    uid = cp.create_user(e.tid, "boss@example.test", "Boss", "owner", "correct horse battery staple")
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    csrf = e.c.get("/app/users").text.split('name="csrf" value="')[1].split('"')[0]
    for body, err in (("role=viewer", "user_last_owner"), ("password=abc", "user_password")):
        r = e.c.post(f"/app/users/{uid}/update", content=f"csrf={csrf}&{body}", headers=FORM)
        assert r.status_code == 303 and f"err={err}" in r.headers["location"], (body, r.status_code, r.headers.get("location"))
