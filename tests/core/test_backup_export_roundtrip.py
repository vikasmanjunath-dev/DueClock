"""Backup then restore (T-106): the owner's full data export from the restored system is byte-identical to the export taken before the disaster (every invoice, buyer, adjustment, credit, event and audit line survived)."""
import io
import os
import zipfile

import pytest

from dueclock.core import backup as BK
from dueclock.core.export_all import build_zip
from dueclock.core.store import ControlPlane
from tests.core.test_backup import K1, populated, vault
from tests.core.test_reminders import rec

pytestmark = pytest.mark.skipif(bool(os.environ.get("DUECLOCK_TEST_PG_URL") or os.environ.get("DUECLOCK_TENANT_DB_URL") or os.environ.get("DUECLOCK_CONTROL_DB_URL")), reason="file-based backup is the SQLite path")


def _csvs(blob):
    z = zipfile.ZipFile(io.BytesIO(blob))
    return {n: z.read(n) for n in sorted(z.namelist())}


def test_the_export_from_the_restored_system_equals_the_export_before(tmp_path):
    e = populated(tmp_path / "live")
    iid = e.invoices()["INV/1"]["id"]
    e.c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "payment", "date": "2026-11-20", "amount": 100.5}, headers=e.h)
    e.c.post("/v1/credits/import", json={"format": "csv", "text": "Date,Narration,Chq/Ref No,Deposit Amt\n18/01/27,UPI/412345678901/ZENITH/INV/2,412345678901,\"2,500.00\"\n"}, headers=e.h)
    e.app.state.engine.run(e.store)
    before = _csvs(build_zip(e.store, True, "2027-01-01"))
    assert len(before) >= 7 and before["audit_log.csv"].count(b"\n") > 3
    arc = str(tmp_path / "b.dcbk")
    BK.create(str(tmp_path / "live"), arc, vault(K1))
    BK.restore(arc, str(tmp_path / "restored"), vault(K1))
    cp = ControlPlane(str(tmp_path / "restored"))
    store = cp.store_for(cp.authenticate(e.h["X-API-Key"]))
    after = _csvs(build_zip(store, True, "2027-01-01"))
    assert set(after) == set(before)
    assert {n: (after[n] == before[n]) for n in before} == {n: True for n in before}, [n for n in before if after[n] != before[n]]
    assert store.verify_audit()["ok"] if hasattr(store, "verify_audit") else True
