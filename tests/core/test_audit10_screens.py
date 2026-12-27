"""Screen faults found by the audit of 27 December."""
from tests.core.test_reminders import Env, rec


def signed_in(tmp_path, **kw):
    e = Env(tmp_path, **kw)
    e.c.post("/app/login", data={"key": e.h["X-API-Key"]})
    csrf = e.c.get("/app/payments").text.split('name="csrf" value="')[1].split('"')[0]
    return e, csrf


def test_an_import_that_read_nothing_says_so(tmp_path):
    e, csrf = signed_in(tmp_path)
    r = e.c.post("/app/credits/import", data={"csrf": csrf, "text": "garbage"})
    assert r.headers["location"] == "/app/payments?err=nothing_imported"
    good = "Date,Narration,Debit,Credit\n05/01/2027,NEFT X,,500.00\n"
    assert e.c.post("/app/credits/import", data={"csrf": csrf, "text": good}).headers["location"].endswith("msg=imported")
    assert e.c.post("/app/credits/import", data={"csrf": csrf, "text": good}).headers["location"].endswith("msg=imported_before")


def test_the_report_rounds_rupees_and_shows_no_codes(tmp_path):
    e, _ = signed_in(tmp_path, records=[rec(1, amount=100000.75, date_="2026-10-01")])
    page = e.c.get("/app/report").text
    assert "1,00,001" in page
    for code in ("acceptance_date", "registration_missing", "rate_policy", "payment_allocation"):
        assert code not in page


def test_a_failed_exposure_scan_keeps_what_was_typed(tmp_path):
    e = Env(tmp_path)
    r = e.c.post("/exposure-scan", data={"ledger": "only,my,typing", "format": "csv", "default_days": "45", "as_of": "2027-01-11"})
    assert r.status_code == 400 and "only,my,typing</textarea>" in r.text and 'value="45" selected' in r.text


def test_a_long_pasted_statement_is_imported_whole_or_refused(tmp_path):
    e, csrf = signed_in(tmp_path)
    rows = "".join(f"05/01/2027,NEFT PAYER NUMBER {i} REFERENCE ABCDEFGHIJ{i:06d},,{100 + i}.00\n" for i in range(6000))
    text = "Date,Narration,Debit,Credit\n" + rows
    assert len(text) > 300_000
    assert e.c.post("/app/credits/import", data={"csrf": csrf, "text": text}).status_code == 303
    assert e.store.db.one("SELECT COUNT(*) AS n FROM bank_credits WHERE tenant_id = ?", (e.tid,))["n"] == 6000
    assert e.c.post("/app/credits/import", data={"csrf": csrf, "text": text * 8}).status_code == 413
