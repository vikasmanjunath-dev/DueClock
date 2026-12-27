"""Tenant isolation sweep (T-094): signed in as business A, every route that takes an id is called with business B's ids. None may answer 200 with B's data, and none may change B."""
import base64
import re

from fastapi.routing import APIRoute

from tests.core.test_authorization_sweep import SKIP, _signed_in
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM

MARK = "Zzmarker Secret Buyer"
CSV = "Date,Narration,Chq/Ref No,Withdrawal Amt,Deposit Amt\n18/01/27,UPI/412345678901/ZZMARKER/INV/1,412345678901,,\"1,00,000.00\"\n"


def _second_tenant(e):
    cp = e.app.state.control
    tid, key = cp.create_tenant("Second Business")
    h = {"X-API-Key": key}
    e.c.put("/v1/supplier", json={"business_name": "Second Business", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2024-01-10"}, headers=h)
    e.c.post("/v1/connector/sync", json={"connector_version": "t", "records": [rec(1, buyer=MARK, date_="2026-11-01")]}, headers=h)
    inv = e.c.get("/v1/invoices?include_paid=true", headers=h).json()["invoices"][0]["id"]
    e.c.post("/v1/credits/import", json={"format": "csv", "text": CSV}, headers=h)
    store = cp.store_for(cp.authenticate(key))
    cred = store.list_credits()[0]["id"]
    ev = e.c.post(f"/v1/invoices/{inv}/evidence", json={"kind": "PO", "filename": "po.pdf", "content_base64": base64.b64encode(b"%PDF-1.4 secret").decode()}, headers=h).json()
    evid = ev.get("id") or ev.get("evidence_id") or ev["evidence"]["id"]
    return store, {"invoice": inv, "credit": cred, "evidence": evid}


def _fill(path, ids):
    def pick(m):
        n = m.group(1)
        for k, v in ids.items():
            if k in n:
                return v
        return ids["invoice"]
    return re.sub(r"\{(\w+)\}", pick, path)


def _b_state(store):
    return (len(store.audit_export()), len(store.list_invoices(include_paid=True)), len(store.list_credits()), len(store.list_evidence(store.list_invoices(include_paid=True)[0]["id"])))


def test_business_a_cannot_read_or_change_business_bs_records(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    store_b, ids = _second_tenant(e)
    before = _b_state(store_b)
    csrf = _signed_in(e, "owner")
    leaks, checked = [], 0
    for r in e.app.routes:
        if not isinstance(r, APIRoute) or "{" not in r.path or r.path.startswith(SKIP) or r.path.startswith(("/p/", "/v1/webhooks", "/v1/connector")):
            continue
        for method in sorted(r.methods & {"GET", "POST", "DELETE", "PUT"}):
            url = _fill(r.path, ids)
            if r.path.startswith("/app"):
                resp = e.c.get(url) if method == "GET" else e.c.post(url, content=f"csrf={csrf}&amount=5&kind=payment&date=2026-11-20&name=x&email=a%40b.example&on=yes", headers=FORM) if method == "POST" else None
            else:
                resp = e.c.request(method, url, headers=e.h, json={"kind": "payment", "date": "2026-11-20", "amount": 5} if method in ("POST", "PUT") else None)
            if resp is None:
                continue
            checked += 1
            if MARK in resp.text or "ZZMARKER" in resp.text.upper() or "secret" in resp.text.lower() and "pdf" in resp.text.lower():
                leaks.append((method, r.path, resp.status_code, "B data in body"))
            elif resp.status_code == 200 and method != "GET" and r.path.startswith("/v1"):
                leaks.append((method, r.path, resp.status_code, "accepted"))
    assert checked >= 40, checked
    assert leaks == [], leaks
    assert _b_state(store_b) == before                                       # B's book, credits, evidence and audit log are untouched
