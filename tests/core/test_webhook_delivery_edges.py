"""T-186..T-188: proxy variables, international host names and the pass time budget."""
import httpx
import pytest

from dueclock.core import pinned


def test_plain_http_proxy_does_not_switch_off_pinning(monkeypatch):
    for k in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid:3128")
    with pinned.client() as c:
        assert isinstance(c._transport_for_url(httpx.URL("https://hooks.example.com/x")), pinned.PinnedTransport)


@pytest.mark.parametrize("host,ascii_", [("straße.example", "xn--strae-oqa.example"), ("bücher.example", "xn--bcher-kva.example")])
def test_the_name_looked_up_is_the_name_connected_to(host, ascii_):
    asked = []

    def resolver(h):
        asked.append(h)
        return ["93.184.216.34"]
    bad, addrs = pinned.check_once(f"https://{host}/hook", resolver, lambda url, r: (r(host), "")[1])
    assert (bad, asked, addrs) == ("", [ascii_], ["93.184.216.34"])


def test_each_attempt_is_capped_by_the_remaining_budget(tmp_path):
    from dueclock.core.api import create_core_app
    from dueclock.core.webhooks import deliver_due
    control = create_core_app(str(tmp_path)).state.control
    tid, _ = control.create_tenant("Acme")
    store = control.store_for(control.context_by_id(tid))
    store.add_webhook_endpoint("https://hooks.example.com/x", ["reminder.sent"])
    store.emit("reminder.sent", {"invoice_id": "i"})
    seen, ticks = [], iter([0.0, 87.0, 87.0, 87.0])

    def handler(request):
        seen.append(request.extensions["timeout"]["connect"])
        return httpx.Response(200)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert deliver_due(store, client=client, resolver=lambda h: ["93.184.216.34"], clock=lambda: next(ticks))["sent"] == 1
    assert seen == [3.0]
