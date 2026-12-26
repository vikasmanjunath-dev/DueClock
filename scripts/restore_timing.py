"""Measure how long an encrypted backup, verification and full restore take for a realistic size (goals.md KR3.2: restore ≤30 min). SQLite customers only.

    python3 scripts/restore_timing.py [TENANTS] [INVOICES_PER_TENANT]      (defaults 20 and 1000)
Prints data size, archive size and the seconds each step took, plus a linear estimate for 1,000 customers of the same size. Run from the repository root."""
import os
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, ".")
from fastapi.testclient import TestClient  # noqa: E402
from dueclock.core import backup as BK  # noqa: E402
from dueclock.core.api import create_core_app  # noqa: E402
from dueclock.core.vault import Vault, generate_key  # noqa: E402

T = int(sys.argv[1]) if len(sys.argv) > 1 else 20
N = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
root = pathlib.Path(tempfile.mkdtemp())
data = str(root / "data")
vault = Vault.from_env({"DUECLOCK_MASTER_KEYS": generate_key("k1")})
os.environ["DUECLOCK_MASTER_KEYS"] = generate_key("k1")
app = create_core_app(data)
c = TestClient(app)
t0 = time.time()
for t in range(T):
    _, key = app.state.control.create_tenant(f"Customer {t}")
    h = {"X-API-Key": key}
    c.put("/v1/supplier", json={"business_name": f"Customer {t}", "category": "MICRO", "activity": "MANUFACTURING", "udyam_registration_date": "2020-01-01"}, headers=h)
    recs = [{"guid": f"g{t}-{i}", "invoice_number": f"INV/{i}", "invoice_date": f"2026-{1 + i % 11:02d}-{1 + i % 27:02d}", "buyer_name": f"Buyer {i % 150}", "amount": 1000.0 + i, "pending_amount": 1000.0 + i} for i in range(N)]
    for s in range(0, N, 1000):
        assert c.post("/v1/connector/sync", json={"connector_version": "t", "records": recs[s:s + 1000]}, headers=h).status_code == 200
print(f"built {T} customers x {N} invoices in {time.time() - t0:.1f} s")
size = sum(f.stat().st_size for f in pathlib.Path(data).rglob("*") if f.is_file())
out = str(root / "backup.dcb")
t = time.time(); BK.create(data, out, vault); t_create = time.time() - t
t = time.time(); BK.verify(out, vault); t_verify = time.time() - t
target = str(root / "restored")
t = time.time(); BK.restore(out, target, vault); t_restore = time.time() - t
print(f"data {size / 1e6:.1f} MB -> archive {os.path.getsize(out) / 1e6:.1f} MB")
print(f"backup {t_create:.1f} s | verify {t_verify:.1f} s | restore {t_restore:.1f} s")
scale = 1000 / T
print(f"linear estimate for 1,000 such customers: backup {t_create * scale / 60:.1f} min, restore {t_restore * scale / 60:.1f} min (goal: restore <= 30 min)")
