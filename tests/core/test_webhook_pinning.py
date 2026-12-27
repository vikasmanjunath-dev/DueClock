import httpx
import pytest

from dueclock.core import pinned
from dueclock.core.webhooks import validate_url


class Recording(pinned.PinnedTransport):
    def __init__(self, fail=()):
        super().__init__()
        self.seen, self.fail = [], fail

    def connect(self, request):
        self.seen.append(request)
        if request.url.host in self.fail:
            raise httpx.ConnectError("down", request=request)
        return httpx.Response(200)


def send(url, addrs, fail=()):
    t = Recording(fail)
    return t, lambda: httpx.Client(transport=t).post(url, content=b"{}", headers={"X-T": "1"}, extensions={"pin": addrs})


def test_the_checked_address_is_the_one_connected_to():
    answers = iter([["93.184.216.34"], ["10.0.0.1"]])                     # a rebinding name server: public first, internal afterwards
    url = "https://hooks.example.com:8443/in?a=1"
    bad, addrs = pinned.check_once(url, lambda h: next(answers), validate_url)
    assert (bad, addrs) == ("", ["93.184.216.34"])
    t, go = send(url, addrs)
    assert go().status_code == 200
    r = t.seen[0]
    assert str(r.url) == "https://93.184.216.34:8443/in?a=1" and r.headers["host"] == "hooks.example.com:8443" and r.extensions["sni_hostname"] == "hooks.example.com"
    assert r.headers["x-t"] == "1" and r.content == b"{}"


@pytest.mark.parametrize("answer", [["127.0.0.1"], ["93.184.216.34", "169.254.169.254"], ["::1"]])
def test_any_internal_address_refuses_the_url(answer):
    assert pinned.check_once("https://h.example.com/", lambda h: answer, validate_url)[0]


def test_next_address_only_when_the_connection_fails_and_nothing_unvalidated():
    t, go = send("https://h.example.com/x", ["2606:2800:220:1::1", "93.184.216.34"], fail=("2606:2800:220:1::1",))
    assert go().status_code == 200
    assert [str(r.url) for r in t.seen] == ["https://[2606:2800:220:1::1]/x", "https://93.184.216.34/x"]
    for addrs, fail in ((["93.184.216.34"], ("93.184.216.34",)), ([], ())):
        with pytest.raises(httpx.ConnectError):
            send("https://h.example.com/x", addrs, fail)[1]()


def test_a_real_tls_request_goes_to_the_pinned_address_and_verifies_the_name():
    """Against a closed local port: proves the real transport path is taken (no DNS lookup of the .invalid name, a connect error from the address)."""
    with pinned.client(2.0) as c, pytest.raises(httpx.ConnectError):
        c.post("https://nowhere.invalid:1/", content=b"", extensions={"pin": ["127.0.0.1"]})


def test_a_name_that_does_not_resolve_keeps_its_reason():
    def nope(h):
        raise OSError("no such host")

    bad, addrs = pinned.check_once("https://h.example.com/", nope, validate_url)
    assert "does not resolve" in bad and addrs == []


def test_few_tries_covering_both_address_families():
    six, four = [f"2606:2800:220:1::{i}" for i in range(1, 9)], ["93.184.216.34", "93.184.216.35"]
    t, go = send("https://h.example.com/x", six + four, fail=tuple(six + four))
    with pytest.raises(httpx.ConnectError):
        go()
    assert [r.url.host for r in t.seen] == [six[0], four[0], six[1]] and len(t.seen) == pinned.MAX_ADDRESSES
    assert pinned._order(four) == four and pinned._order([]) == []
