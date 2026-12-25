"""T-221 (and the bound behind T-218): made-up paths add no series, and counting from many threads loses nothing."""
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from dueclock.core.api import create_core_app
from dueclock.core.metrics import REGISTRY, evaluate


def test_unknown_paths_do_not_grow_the_metrics_page(tmp_path):
    """The series are bounded by the route table: probing made-up paths adds none."""
    REGISTRY.reset()
    app = create_core_app(str(tmp_path))
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        c.get("/nowhere-0")
        before = len(REGISTRY.render().splitlines())
        for i in range(1, 500):
            c.get(f"/nowhere-{i}")
    text = REGISTRY.render()
    assert "nowhere" not in text and len(text.splitlines()) - before <= 8        # a slower request may fill another latency bucket, never a new route


def test_eight_threads_lose_no_counts():
    REGISTRY.reset()

    def hammer(n):
        for i in range(2000):
            REGISTRY.inc("dueclock_exports_total", {"route": "/x"})
            REGISTRY.observe("dueclock_http_request_seconds", 0.01, {"route": f"/r{i % 5}"})
            if i % 200 == 0:
                REGISTRY.render()
                evaluate(REGISTRY, 1000.0 + i)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(hammer, range(8)))
    assert REGISTRY.counter_sum("dueclock_exports_total") == 16000
    REGISTRY.reset()
