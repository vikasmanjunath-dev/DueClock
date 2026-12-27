import os
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
import verify_deployment as VD  # noqa: E402

from dueclock.core.api import create_core_app  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def clean_metrics():
    from dueclock.core.metrics import REGISTRY
    REGISTRY.reset()                                                      # the registry is process-wide: another test's failed reminder run must not show up as an alert here
    yield
    REGISTRY.reset()


def _levels(results):
    return {name: level for level, name, _ in results}


def test_a_correctly_configured_server_passes_and_a_bad_one_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("DUECLOCK_METRICS_TOKEN", "tok")
    app = create_core_app(str(tmp_path), public_base_url="https://dueclock.example.com")
    _, key = app.state.control.create_tenant("Acme")
    c = TestClient(app, base_url="https://dueclock.example.com")
    res = VD.run(c, "https://dueclock.example.com", api_key=key, metrics_token="tok")
    lv = _levels(res)
    assert all(v == "PASS" for k, v in lv.items() if k != "response time"), [r for r in res if r[0] != "PASS"]          # the timing line depends on how busy the machine is, not on the server
    assert {"/v1/health", "/v1/ready", "API needs a key", "metrics are not public", "audit chain (with key)", "alerts firing"} <= set(lv)
    http_only = TestClient(app, base_url="http://dueclock.example.com")                              # a public address served over plain http
    assert _levels(VD.run(http_only, "http://dueclock.example.com"))["served over https"] == "FAIL"
    monkeypatch.delenv("DUECLOCK_METRICS_TOKEN")
    assert _levels(VD.run(c, "https://dueclock.example.com"))["metrics are not public"] == "PASS"     # off entirely counts as closed
    assert _levels(VD.run(c, "https://dueclock.example.com", metrics_token="tok"))["metrics with the token"] == "FAIL"   # asking for it with a token while it is off is a failure
    assert VD.main(["x"]) == 2


def test_a_server_that_answers_wrongly_is_reported_not_crashed():
    import httpx
    def handler(request):
        if request.url.path == "/v1/health":
            return httpx.Response(500, text="boom")
        if request.url.path == "/v1/metrics":
            return httpx.Response(200, text="dueclock_x 1")                                          # public metrics
        raise httpx.ConnectError("refused")
    res = VD.run(httpx.Client(transport=httpx.MockTransport(handler)), "https://x.example.com")
    lv = _levels(res)
    assert lv["/v1/health"] == "FAIL" and lv["/v1/ready"] == "FAIL" and lv["metrics are not public"] == "FAIL" and lv["headers on /exposure-scan"] == "FAIL"
    assert any("ConnectError" in d for _, _, d in res)
