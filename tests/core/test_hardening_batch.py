"""Concurrency, backup, waiver and silent-failure checks."""
import os
import random
import sqlite3
import threading
import pytest

from datetime import date

from dueclock.core import backup as BK
from dueclock.core.vault import Vault
from tests.core.test_reminders import Env, rec


def _vault():
    import base64
    return Vault.from_env({"DUECLOCK_MASTER_KEYS": "k1:" + base64.b64encode(b"k" * 32).decode()})


def test_twenty_threads_claiming_one_reminder_step_get_exactly_one_winner(tmp_path):
    e = Env(tmp_path)
    iid = e.invoices()["INV/1"]["id"]
    got, gate = [], threading.Barrier(20)

    def claim():
        gate.wait()
        got.append(e.store.claim_step(iid, "probe", "whatsapp", "t", "en", "2027-01-11T10:00:00+00:00"))
    threads = [threading.Thread(target=claim) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(got) == 20 and sum(1 for g in got if g) == 1


def test_the_same_idempotency_key_sent_at_once_acts_once(tmp_path):
    e = Env(tmp_path)
    iid = e.invoices()["INV/1"]["id"]
    out, gate = [], threading.Barrier(8)
    body = {"kind": "tds", "date": "2027-01-05", "amount": 10.0}

    def post():
        gate.wait()
        out.append(e.c.post(f"/v1/invoices/{iid}/adjustments", json=body, headers={**e.h, "Idempotency-Key": "same-key-123"}).status_code)
    threads = [threading.Thread(target=post) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [s for s in out if s >= 500] == [], out
    assert len(e.store.list_adjustments(iid)) == 1, out


@pytest.mark.skipif(bool(os.environ.get("DUECLOCK_TEST_PG_URL")), reason="compares SQLite files; the PostgreSQL backup has its own round-trip tests in test_pgbackup.py")
def test_a_backup_holds_every_table_and_every_row_of_every_database(tmp_path):
    data = tmp_path / "data"
    Env(data, records=[rec(1), rec(2)])
    v = _vault()
    BK.create(str(data), str(tmp_path / "b.bak"), v)
    BK.restore(str(tmp_path / "b.bak"), str(tmp_path / "restored"), v)

    def shape(root):
        out = {}
        for p in [root / "control.db"] + sorted((root / "tenants").glob("*.db")):
            c = sqlite3.connect(str(p))
            names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            out[p.name] = {n: c.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}
            c.close()
        return out
    before = shape(data)
    assert shape(tmp_path / "restored") == before
    assert sum(sum(t.values()) for t in before.values()) > 5


def test_a_waiver_or_discount_never_raises_the_payable_and_stays_within_what_is_owed(tmp_path):
    e = Env(tmp_path)
    iid = e.invoices()["INV/1"]["id"]
    rng = random.Random(3)

    def ask(**kw):
        r = e.c.post(f"/v1/invoices/{iid}/settlement", json=kw, headers=e.h)
        assert r.status_code == 200, r.text
        return r.json()
    owed = ask()["owed_on_pay_date"]["total"]
    for _ in range(25):
        w, d = rng.choice([0, 100, rng.uniform(0, 100)]), rng.choice([0, 100, rng.uniform(0, 100)])
        s = ask(waive_interest_pct=w, early_discount_pct=d)["full_settlement"]
        assert -0.01 <= s["payable"] <= owed + 0.01, (w, d, s)
        assert abs(s["payable"] + s["seller_gives_up"] - owed) < 0.02, (w, d, s)
    full = ask(waive_interest_pct=100)
    assert abs(full["full_settlement"]["payable"] - full["owed_on_pay_date"]["principal"]) < 0.01      # all interest waived: principal only
