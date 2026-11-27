import threading

import pytest
from fastapi.testclient import TestClient

from dueclock.core import auditchain as ac
from dueclock.core.api import create_core_app
from dueclock.core.store import ControlPlane


@pytest.fixture()
def store(tmp_path):
    cp = ControlPlane(str(tmp_path))
    tid, key = cp.create_tenant("Acme")
    return cp.store_for(cp.authenticate(key))


def fill(s, n=5):
    for i in range(n):
        s.audit("seller", "buyer.opt_in", f"b{i}")


def test_chain_verifies_and_exposes_an_anchor(store):
    fill(store)
    r = store.audit_verify()
    assert r["ok"] and r["entries"] == 5 and r["head"]["seq"] == 5 and r["legacy"] == 0
    assert store.audit_verify((5, r["head"]["hash"]))["ok"]


def test_edit_in_place_is_detected(store):
    fill(store)
    store.db.execute("UPDATE audit_log SET detail = 'tampered' WHERE tenant_id = ? AND seq = 3", (store.tid,))
    r = store.audit_verify()
    assert not r["ok"] and "entry 3 was changed" in r["problem"]


def test_deleting_from_the_middle_is_detected(store):
    fill(store)
    store.db.execute("DELETE FROM audit_log WHERE tenant_id = ? AND seq = 2", (store.tid,))
    assert "entry 2 is missing" in store.audit_verify()["problem"]


def test_rewriting_a_row_and_recomputing_its_hash_is_caught_by_the_next_row(store):
    fill(store)
    row = store.db.one("SELECT * FROM audit_log WHERE tenant_id = ? AND seq = 2", (store.tid,))
    new = ac.entry_hash(row["prev_hash"], 2, row["id"], row["actor"], row["action"], "forged", row["at"])
    store.db.execute("UPDATE audit_log SET detail = 'forged', entry_hash = ? WHERE id = ?", (new, row["id"]))
    assert "entry 3 does not follow" in store.audit_verify()["problem"]


def test_cutting_back_the_tail_needs_the_anchor(store):
    fill(store)
    anchor = (5, store.audit_verify()["head"]["hash"])
    store.db.execute("DELETE FROM audit_log WHERE tenant_id = ? AND seq > 3", (store.tid,))
    assert store.audit_verify()["ok"]                                    # invisible from the database alone
    r = store.audit_verify(anchor)
    assert not r["ok"] and "cut back" in r["problem"]


def test_wrong_anchor_hash_means_history_rewritten(store):
    fill(store)
    r = store.audit_verify((3, "0" * 64))
    assert not r["ok"] and "rewritten" in r["problem"]


def test_legacy_rows_without_hashes_are_counted_not_failed(store):
    store.db.execute("INSERT INTO audit_log (id, tenant_id, actor, action, detail, at) VALUES ('old1', ?, 'seller', 'x', '', '2026-01-01T00:00:00+00:00')", (store.tid,))
    fill(store, 2)
    r = store.audit_verify()
    assert r["ok"] and r["legacy"] == 1 and r["entries"] == 2


def test_concurrent_writers_keep_one_unbroken_chain(store):
    ts = [threading.Thread(target=fill, args=(store, 8)) for _ in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    r = store.audit_verify()
    assert r["ok"] and r["entries"] == 32 and r["head"]["seq"] == 32


def test_api_and_bad_anchor(tmp_path):
    app = create_core_app(str(tmp_path))
    c = TestClient(app)
    _, key = app.state.control.create_tenant("Acme")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": "Acme", "category": "MICRO", "activity": "MANUFACTURING"}, headers=h)
    r = c.get("/v1/audit/verify", headers=h).json()
    assert r["ok"] and r["entries"] >= 1
    anchor = f"{r['head']['seq']}:{r['head']['hash']}"
    assert c.get("/v1/audit/verify", params={"anchor": anchor}, headers=h).json()["ok"]
    assert c.get("/v1/audit/verify", params={"anchor": "nonsense"}, headers=h).status_code == 422
    assert c.get("/v1/audit/verify").status_code == 401
