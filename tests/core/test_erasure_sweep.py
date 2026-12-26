"""Privacy audit: after an erasure request is carried out, none of the buyer's personal strings remains in ANY table of the business's database, except where the law or the books require it (and then only the GSTIN)."""
import json

from dueclock.core import privacy as PV
from tests.core.test_reminders import Env, rec

NAME, MOBILE, EMAIL, PERSON = "Zenith Tooling Systems", "9845012345", "accounts@zenith-tooling.example", "Ramesh Kulkarni"


def dump(store, skip=()) -> str:
    """Every row of every table that holds this business's data, as one string (bytes decoded, so encrypted-at-rest columns are checked in clear too)."""
    out = []
    sql = "SELECT name FROM sqlite_master WHERE type = 'table'" if store.db.kind == "sqlite" else "SELECT table_name AS name FROM information_schema.tables WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'"
    for t in [r["name"] for r in store.db.query(sql) if r["name"] not in skip]:
        colsql = f"PRAGMA table_info({t})" if store.db.kind == "sqlite" else f"SELECT column_name AS name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = '{t}'"
        mine = "tenant_id" in {c["name"] for c in store.db.query(colsql)}                         # shared-schema runs hold other tests' businesses too: look at this one only
        for row in (store.db.query(f'SELECT * FROM "{t}" WHERE tenant_id = ?', (store.tid,)) if mine else store.db.query(f'SELECT * FROM "{t}"')):
            out.append(json.dumps({k: (bytes(v).decode("utf-8", "ignore") if isinstance(v, (bytes, memoryview)) else v) for k, v in dict(row).items()}, default=str))
    return "\n".join(out)


def test_erasure_leaves_no_trace_of_the_buyer_anywhere_in_the_database(tmp_path):
    e = Env(tmp_path, records=[{**rec(1, buyer=NAME, date_="2026-11-01"), "buyer_mobile": MOBILE, "buyer_email": EMAIL}])
    iid = e.invoices()["INV/1"]["id"]
    b = e.store.get_invoice(iid)["buyer_id"]
    e.store.set_contact(b, EMAIL, "email", ["email", "whatsapp"], "owner")
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    e.c.post(f"/p/{tok}/dispute", content=f"reason=Other&note=call+{PERSON.replace(' ', '+')}+on+{MOBILE}+or+{EMAIL}", headers={"content-type": "application/x-www-form-urlencoded"})
    e.c.post(f"/p/{tok}/dispute/file", files={"file": ("receipt.txt", f"Signed by {PERSON}, {NAME}".encode(), "text/plain")}, data={"note": f"from {PERSON}"})
    e.c.post(f"/v1/buyers/{b}/terms?days=30", headers=e.h)
    e.run()
    e.store.put_alias("zenith tooling systems", b)
    before = dump(e.store)
    assert MOBILE in before and EMAIL in before and PERSON in before and NAME in before            # the test data really is in the database
    PV.erase_buyer(e.store, b, "owner@acme.example")
    after = dump(e.store, skip=("evidence", "terms_offers"))                                      # evidence FILES and ACCEPTED agreements are kept on purpose (proof for the limitation period); see below
    leaks = {s: after.count(s) for s in (MOBILE, EMAIL, PERSON, NAME) if s in after}
    where = [ln[:300] for ln in after.splitlines() if any(x in ln for x in leaks)]
    assert leaks == {}, (leaks, where)
    files = e.store.list_evidence(iid)
    assert len(files) == 1 and files[0]["note"] == "" and files[0]["filename"] == "receipt.txt"       # the file stays, the buyer's note about it goes
    assert "BUYER" == files[0]["kind"] and f"Signed by {PERSON}" in e.store.get_evidence(files[0]["id"])["data"].decode()      # documented limit: the file's own content is kept
    assert e.store.list_terms(b) == []                                                                # the unaccepted proposal and its codes are gone


def test_an_accepted_agreement_is_kept_through_erasure_as_documented(tmp_path):
    e = Env(tmp_path, records=[rec(1, buyer=NAME, date_="2026-11-01")])
    b = e.store.get_invoice(e.invoices()["INV/1"]["id"])["buyer_id"]
    oid = e.c.post(f"/v1/buyers/{b}/terms?days=30", headers=e.h).json()["offer_id"]
    assert e.store.accept_terms(oid, "Asha Rao", "iphash", "uahash", "2027-01-11T10:00:00+00:00")
    other = e.c.post(f"/v1/buyers/{b}/terms?days=45", headers=e.h)                                   # a second, unaccepted proposal (the first is accepted so this may be refused)
    res = PV.erase_buyer(e.store, b, "owner@acme.example")
    kept = e.store.list_terms(b)
    assert [t["status"] for t in kept] == ["accepted"] and kept[0]["accepted_name"] == "Asha Rao"      # proof of the agreement stays
    assert "accepted payment-terms agreements" in res["kept"]
    assert e.store.get_buyer(b)["name"].startswith("Erased buyer") and e.store.audit_verify()["ok"]


def test_erasure_also_clears_the_name_copied_into_approvals_and_tally_exports(tmp_path):
    e = Env(tmp_path, records=[rec(1, buyer=NAME)])
    iid = e.invoices()["INV/1"]["id"]
    b = e.store.get_invoice(iid)["buyer_id"]
    e.store.request_approval("firm_step", f"{iid}:S4", f"{NAME} / INV/1: firm reminder S4", "system")
    e.store.db.execute("INSERT INTO tally_batch_rows (batch_id, tenant_id, invoice_id, invoice_number, buyer, remote_id, amount_paise, voucher_date) VALUES ('b1',?,?,'INV/1',?,'r1',100,'2027-01-11')",
                       (e.tid, iid, NAME))
    PV.erase_buyer(e.store, b, "owner@acme.example")
    assert NAME not in dump(e.store)
    assert "INV/1: firm reminder" in e.store.db.one("SELECT summary FROM approvals WHERE tenant_id = ?", (e.tid,))["summary"]


def test_links_stop_working_after_erasure(tmp_path):
    e = Env(tmp_path, records=[rec(1, buyer=NAME)])
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    assert e.c.get(f"/p/{tok}").status_code == 200
    PV.erase_buyer(e.store, e.store.get_invoice(iid)["buyer_id"], "owner@acme.example")
    assert e.c.get(f"/p/{tok}").status_code == 404
