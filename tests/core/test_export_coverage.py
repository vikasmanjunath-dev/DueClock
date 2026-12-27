"""The full export holds what a business owns: every table is exported or deliberately left out, evidence files come byte for byte, and no secret leaves."""
import io
import re
import zipfile

from dueclock.core import export_all
from dueclock.core.store import TENANT_SCHEMA
from tests.core.test_export_all import env, read

EXPORTED = {"invoices", "buyers", "adjustments", "bank_credits", "matches", "reminder_events", "buyer_events", "followups", "consent_ledger", "terms_offers",
            "privacy_requests", "evidence", "suppliers", "audit_log"}
PDF = b"%PDF-1.4\n proof of delivery \n%%EOF"


def test_every_tenant_table_is_exported_or_excluded_with_a_reason():
    tables = {m.group(1) for s in TENANT_SCHEMA for m in [re.match(r"\s*CREATE TABLE IF NOT EXISTS (\w+)", s)] if m}
    assert tables == EXPORTED | set(export_all.NOT_EXPORTED), tables ^ (EXPORTED | set(export_all.NOT_EXPORTED))
    assert not EXPORTED & set(export_all.NOT_EXPORTED)


def test_reminders_consent_and_files_leave_with_the_owner(tmp_path):
    e = env(tmp_path)
    iid = e.invoices()["INV/1"]["id"]
    e.store.add_evidence(iid, "POD", "pod.pdf", "application/pdf", PDF, "signed copy", "owner", 25)
    e.run()
    z, t = read(export_all.build_zip(e.store, True, "2027-01-11"))
    assert len(t["reminders.csv"]) > 1 and len(t["consent.csv"]) > 1 and t["business.csv"][1][0] == "Precision Metal Works"
    name = [n for n in z.namelist() if n.startswith("evidence/")]
    assert len(name) == 1 and name[0].endswith("_pod.pdf") and z.read(name[0]) == PDF
    assert t["evidence.csv"][1][3] == "pod.pdf" and t["evidence.csv"][1][6] == "signed copy"


def test_without_contacts_the_files_are_listed_but_not_included(tmp_path):
    e = env(tmp_path)
    e.store.add_evidence(e.invoices()["INV/1"]["id"], "POD", "pod.pdf", "application/pdf", PDF, "", "owner", 25)
    z, t = read(export_all.build_zip(e.store, False, "2027-01-11"))
    assert not any(n.startswith("evidence/") for n in z.namelist()) and len(t["evidence.csv"]) == 2


def test_files_past_the_size_limit_are_named_instead(tmp_path, monkeypatch):
    e = env(tmp_path)
    e.store.add_evidence(e.invoices()["INV/1"]["id"], "POD", "pod.pdf", "application/pdf", PDF, "", "owner", 25)
    monkeypatch.setattr(export_all, "MAX_EVIDENCE_BYTES", 5)
    z = zipfile.ZipFile(io.BytesIO(export_all.build_zip(e.store, True, "2027-01-11")))
    assert [n for n in z.namelist() if n.startswith("evidence/")] == ["evidence/NOT_INCLUDED.txt"]


def test_no_key_secret_or_password_hash_is_in_the_export(tmp_path):
    e = env(tmp_path)
    cp = e.app.state.control
    cp.create_user(e.tid, "a@example.com", "A", "owner", "correct-horse-9!")
    hook = e.c.post("/v1/webhook-endpoints", json={"url": "https://93.184.216.34/h", "events": ["reminder.sent"]}, headers=e.h)
    assert hook.status_code in (200, 201), hook.text
    blob = export_all.build_zip(e.store, True, "2027-01-11")
    text = b"".join(zipfile.ZipFile(io.BytesIO(blob)).read(n) for n in zipfile.ZipFile(io.BytesIO(blob)).namelist()).decode("utf-8", "replace")
    hashes = [r["pw_hash"] for r in cp.db.query("SELECT pw_hash FROM users")]
    for secret in [e.h["X-API-Key"], hook.json().get("secret"), *hashes]:
        assert secret and secret not in text


def test_each_reminder_says_which_number_it_went_to_for_the_owner_only(tmp_path):
    e = env(tmp_path)
    e.run()
    _, mine = read(export_all.build_zip(e.store, True, "2027-01-11"))
    col = mine["reminders.csv"][0].index("recipient")
    assert all("98450" in row[col] for row in mine["reminders.csv"][1:]) and len(mine["reminders.csv"]) > 1
    _, other = read(export_all.build_zip(e.store, False, "2027-01-11"))
    assert "recipient" not in other["reminders.csv"][0]
