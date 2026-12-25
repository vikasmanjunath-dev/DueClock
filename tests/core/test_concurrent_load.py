"""8 threads writing and reading one business at once (T-222, T-223): no 500 (503 with Retry-After at worst), nothing lost."""
import logging
import time
from concurrent.futures import ThreadPoolExecutor

from dueclock.core.metrics import REGISTRY, evaluate
from tests.core.test_reminders import Env, rec


def test_writers_readers_and_metrics_together(tmp_path, caplog):
    e = Env(tmp_path, api_rate_per_min=0)

    def work(n):
        out = []
        for i in range(12):
            k = 100 + n * 100 + i
            w = e.sync([rec(k)])
            r = e.c.get("/v1/invoices", headers=e.h)
            c = e.c.get("/v1/invoices", headers={**e.h, "If-None-Match": r.headers.get("etag", "")})
            REGISTRY.inc("dueclock_refused_amounts_total", {"source": "api"})
            evaluate(REGISTRY, time.time())
            out += [(w.status_code, k, w.headers), (r.status_code, None, r.headers), (c.status_code, None, c.headers)]
        return out

    with caplog.at_level(logging.ERROR), ThreadPoolExecutor(8) as pool:
        results = [x for f in [pool.submit(work, n) for n in range(8)] for x in f.result()]
    codes = {c for c, _, _ in results}
    assert codes <= {200, 304, 503}, (codes, caplog.text[-600:])
    assert all("retry-after" in h for c, _, h in results if c == 503)
    stored = {i["invoice_number"] for i in e.invoices().values()}
    assert {f"INV/{k}" for c, k, _ in results if c == 200 and k} <= stored          # every accepted write is there
