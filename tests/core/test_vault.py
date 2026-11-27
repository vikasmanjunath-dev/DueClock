import base64
import json

import pytest
from fastapi.testclient import TestClient

from dueclock.core import vault as V
from dueclock.core.api import create_core_app

K1 = "k1:" + base64.b64encode(b"1" * 32).decode()
K2 = "k2:" + base64.b64encode(b"2" * 32).decode()
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF"


def vault(*keys):
    return V.Vault.from_env({"DUECLOCK_MASTER_KEYS": ",".join(keys)})


def test_round_trip_nonce_binding_and_tamper():
    v = vault(K1)
    t = v.encrypt("tenantA", "buyers.mobile", "+91 98450 12345")
    assert t.startswith("enc:1:k1:") and "98450" not in t and v.decrypt("tenantA", "buyers.mobile", t) == "+91 98450 12345"
    assert t != v.encrypt("tenantA", "buyers.mobile", "+91 98450 12345")                     # fresh nonce each time
    for tenant, field in (("tenantB", "buyers.mobile"), ("tenantA", "buyers.email")):         # copied to another tenant or field: refused
        with pytest.raises(V.VaultError):
            v.decrypt(tenant, field, t)
    body = bytearray(base64.b64decode(t.split(":", 3)[3])); body[-1] ^= 1
    with pytest.raises(V.VaultError):
        v.decrypt("tenantA", "buyers.mobile", "enc:1:k1:" + base64.b64encode(bytes(body)).decode())
    with pytest.raises(V.VaultError):
        vault(K2).decrypt("tenantA", "buyers.mobile", t)                                      # wrong key
    assert v.encrypt("t", "f", None) is None and v.encrypt("t", "f", "") == "" and v.decrypt("t", "f", None) is None
    assert v.decrypt("t", "f", "plain old value") == "plain old value"                        # data from before encryption was switched on
    assert v.decrypt("t", "f", v.encrypt("t", "f", PDF), as_bytes=True) == PDF


def test_no_key_means_passthrough_and_bad_keys_are_rejected():
    v = V.Vault.from_env({})
    assert not v.enabled and v.encrypt("t", "f", "x") == "x" and not v.needs_rekey("x")
    for bad in ("k1:not base64!!", "k1:" + base64.b64encode(b"short").decode()):
        with pytest.raises(V.VaultError):
            V.Vault.from_env({"DUECLOCK_MASTER_KEYS": bad})
    assert V.generate_key("k9").startswith("k9:") and len(base64.b64decode(V.generate_key("k9").split(":")[1])) == 32


def test_rotation_keeps_old_data_readable_then_moves_it():
    old, new = vault(K1), vault(K2, K1)
    t = old.encrypt("t", "f", "secret")
    assert new.current == "k2" and new.decrypt("t", "f", t) == "secret" and new.needs_rekey(t) and not new.needs_rekey(new.encrypt("t", "f", "secret"))
    assert new.kid_of(new.encrypt("t", "f", "x")) == "k2"


def make(tmp_path, monkeypatch, keys=None):
    if keys:
        monkeypatch.setenv("DUECLOCK_MASTER_KEYS", keys)
    else:
        monkeypatch.delenv("DUECLOCK_MASTER_KEYS", raising=False)
    app = create_core_app(str(tmp_path))
    c = TestClient(app)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01", "phone": "+91 99999 11111", "email": "owner@acme.example"}, headers=h)
    c.post("/v1/connector/sync", json={"connector_version": "0.1", "tally_version": "x", "records": [dict(guid="a", invoice_number="I1", invoice_date="2027-01-01", delivery_date="2027-01-01", buyer_name="Zenith", buyer_mobile="+91 98450 12345", buyer_email="acc@zenith.example", amount=1000, pending_amount=1000)]}, headers=h)
    store = app.state.control.store_for(app.state.control.authenticate(key))
    return app, c, h, store


def raw_dump(store):
    rows = []
    for t in ("buyers", "suppliers", "webhook_endpoints", "evidence"):
        rows += [json.dumps({k: (bytes(v).decode("latin-1") if isinstance(v, (bytes, memoryview)) else v) for k, v in r.items()}) for r in store.db.query(f"SELECT * FROM {t} WHERE tenant_id = ?", (store.tid,))]
    return "\n".join(rows)


def test_database_holds_no_plaintext_but_the_app_still_works(tmp_path, monkeypatch):
    app, c, h, store = make(tmp_path, monkeypatch, K1)
    iid = c.get("/v1/invoices", headers=h).json()["invoices"][0]["id"]
    c.post(f"/v1/invoices/{iid}/evidence", json={"kind": "POD", "filename": "p.pdf", "content_base64": base64.b64encode(PDF).decode()}, headers=h)
    ep = store.add_webhook_endpoint("https://hooks.example.com/x", ["*"])
    dump = raw_dump(store)
    for secret in ("98450 12345", "acc@zenith.example", "9999911111", "owner@acme.example", ep["secret"], "%PDF-1.4"):
        assert secret not in dump, secret
    assert dump.count("enc:1:k1:") >= 6
    assert store.get_supplier()["phone"] == "+919999911111" and store.get_invoice(iid)["buyer_mobile"] == "+91 98450 12345" and store.get_invoice(iid)["buyer_email"] == "acc@zenith.example"
    ev = c.get(f"/v1/invoices/{iid}/evidence", headers=h).json()["evidence"][0]
    assert c.get(f"/v1/evidence/{ev['id']}/download", headers=h).content == PDF and store.get_webhook_endpoint(ep["id"])["secret"] == ep["secret"]
    assert c.get(f"/v1/invoices/{iid}/evidence/bundle", headers=h).content[:2] == b"PK"            # bundles contain readable files, encrypted only at rest


def test_enabling_encryption_later_then_rotating_with_rekey(tmp_path, monkeypatch):
    app, c, h, store = make(tmp_path, monkeypatch, None)                                           # data written before any key existed
    iid = c.get("/v1/invoices", headers=h).json()["invoices"][0]["id"]
    c.post(f"/v1/invoices/{iid}/evidence", json={"kind": "POD", "filename": "p.pdf", "content_base64": base64.b64encode(PDF).decode()}, headers=h)
    assert "98450 12345" in raw_dump(store)
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", K1)
    s1 = type(store)(store.db, store.tid)
    assert s1.get_invoice(iid)["buyer_mobile"] == "+91 98450 12345"                                # plaintext still readable
    st = s1.vault_status()["fields"]
    assert st["buyers.mobile"] == {"plaintext": 1} and st["evidence.data"] == {"plaintext": 1}
    done = s1.rekey()
    assert done["buyers.mobile"] == 1 and done["suppliers.email"] == 1 and done["evidence.data"] == 1 and "98450 12345" not in raw_dump(s1) and s1.rekey()["buyers.mobile"] == 0
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", f"{K2},{K1}")                                       # rotation: new key first, old kept
    s2 = type(store)(store.db, store.tid)
    assert s2.get_invoice(iid)["buyer_mobile"] == "+91 98450 12345" and s2.vault_status()["fields"]["buyers.mobile"] == {"k1": 1}
    assert s2.rekey()["buyers.mobile"] == 1 and s2.vault_status()["fields"]["buyers.mobile"] == {"k2": 1} and s2.vault_status()["fields"]["evidence.data"] == {"k2": 1}
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", K2)                                                 # old key retired
    s3 = type(store)(store.db, store.tid)
    assert s3.get_invoice(iid)["buyer_mobile"] == "+91 98450 12345" and s3.get_evidence(s3.list_evidence(iid)[0]["id"])["data"] == PDF
    assert any(a["action"] == "vault.rekey" for a in s3.audit_entries()) and s3.audit_verify()["ok"]
    monkeypatch.delenv("DUECLOCK_MASTER_KEYS")
    with pytest.raises(ValueError):
        type(store)(store.db, store.tid).rekey()


def test_wrong_key_fails_loudly_not_silently(tmp_path, monkeypatch):
    app, c, h, store = make(tmp_path, monkeypatch, K1)
    iid = c.get("/v1/invoices", headers=h).json()["invoices"][0]["id"]
    monkeypatch.setenv("DUECLOCK_MASTER_KEYS", K2)
    with pytest.raises(V.VaultError):
        type(store)(store.db, store.tid).get_invoice(iid)
