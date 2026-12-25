"""Concurrent syncs (T-104): four connectors push overlapping batches to one business at the same time; nothing is duplicated, nothing deadlocks, final counts are exact."""
import threading

from tests.core.test_reminders import Env, rec


def test_overlapping_parallel_syncs_leave_exact_counts(tmp_path):
    e = Env(tmp_path, records=[rec(0, date_="2026-11-01")])
    batches = [[rec(i, buyer=f"Buyer {i % 5} Pvt Ltd", date_="2026-11-01") for i in range(start, start + 30)] for start in (1, 11, 21, 31)]     # 4 batches, 10-record overlaps
    barrier, results, errors = threading.Barrier(4), [], []

    def push(batch):
        try:
            barrier.wait(timeout=10)
            r = e.sync(batch)
            results.append((r.status_code, r.json().get("status")))
        except Exception as ex:                                       # noqa: BLE001
            errors.append(repr(ex))

    ts = [threading.Thread(target=push, args=(b,)) for b in batches]
    [t.start() for t in ts]
    [t.join(120) for t in ts]
    assert not any(t.is_alive() for t in ts), "a sync is stuck (deadlock?)"
    assert errors == [] and all(code == 200 for code, _ in results), (errors, results)
    inv = e.invoices()
    assert len(inv) == 61 and {f"INV/{i}" for i in range(0, 61)} == set(inv), len(inv)         # 0..60, each exactly once
    buyers = e.store.list_buyer_contacts()
    assert len(buyers) == len({b["name_key"] for b in buyers}) and len(buyers) <= 6          # five buyers + the first record's, no duplicates


def test_the_same_batch_sent_four_times_at_once_counts_once(tmp_path):
    e = Env(tmp_path, records=[rec(0, date_="2026-11-01")])
    batch = [rec(i, date_="2026-11-01") for i in range(1, 21)]
    barrier, codes = threading.Barrier(4), []

    def push():
        barrier.wait(timeout=10)
        codes.append(e.sync(batch).status_code)

    ts = [threading.Thread(target=push) for _ in range(4)]
    [t.start() for t in ts]
    [t.join(120) for t in ts]
    assert codes == [200] * 4 and len(e.invoices()) == 21
