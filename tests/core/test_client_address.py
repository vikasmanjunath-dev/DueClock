"""Behind a proxy, the visitor cannot choose the address the login and scan limits count."""
import asyncio

import pytest
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from dueclock.core import clientip as CI


def seen(headers, env=None, peer="10.0.0.1"):
    """The address the app sees, through uvicorn's trust-everything layer and then ours, as in production."""
    got = {}

    async def app(scope, receive, send):
        got["ip"] = scope["client"][0]

    chain = ProxyHeadersMiddleware(CI.ClientAddress(app, CI.trusted_header(env or {})), trusted_hosts="*")
    scope = {"type": "http", "client": (peer, 5), "headers": [(k.encode(), v.encode()) for k, v in headers]}
    asyncio.run(chain(scope, None, None))
    return got["ip"]


def test_a_made_up_first_entry_is_ignored():
    assert seen([("x-forwarded-for", "6.6.6.6, 203.0.113.9")]) == "203.0.113.9"
    assert seen([("x-forwarded-for", "6.6.6.6"), ("x-forwarded-for", "203.0.113.9")]) == "203.0.113.9"


@pytest.mark.parametrize("env,header", [({"FLY_APP_NAME": "dueclock"}, "fly-client-ip"), ({"VERCEL": "1"}, "x-real-ip"),
                                        ({"DUECLOCK_CLIENT_IP_HEADER": "CF-Connecting-IP", "VERCEL": "1"}, "cf-connecting-ip")])
def test_a_hosts_own_header_wins(env, header):
    assert seen([("x-forwarded-for", "6.6.6.6, 66.241.1.1"), (header, "203.0.113.9")], env) == "203.0.113.9"


@pytest.mark.parametrize("value,want", [("203.0.113.9:4431", "203.0.113.9"), ("[2001:db8::1]:443", "2001:db8::1"), ("2001:db8::1", "2001:db8::1")])
def test_ports_and_ipv6(value, want):
    assert seen([("x-forwarded-for", value)]) == want


@pytest.mark.parametrize("value", ["", "not-an-address", "203.0.113.9, "])
def test_junk_is_not_taken_as_an_address(value):
    assert CI.address([(b"x-forwarded-for", value.encode())], "x-forwarded-for") is None


def test_the_app_uses_it_only_when_the_proxy_is_trusted(tmp_path, monkeypatch):
    from dueclock.core.api import create_core_app
    monkeypatch.delenv("DUECLOCK_TRUST_PROXY", raising=False)
    assert not any(m.cls is CI.ClientAddress for m in create_core_app(str(tmp_path / "a")).user_middleware)
    monkeypatch.setenv("DUECLOCK_TRUST_PROXY", "1")
    assert create_core_app(str(tmp_path / "b")).user_middleware[0].cls is CI.ClientAddress      # outermost: before any limit counts
