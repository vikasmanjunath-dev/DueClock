"""Deliver to the address that was checked (T-163). Checking a host name and then letting the HTTP client look it up again allows DNS rebinding: a public
answer for the check, an internal one for the connection. So the name is looked up once, that answer is validated, and the request goes to one of those
addresses with the original name kept for the Host header, TLS SNI and certificate verification."""
from __future__ import annotations

import os
from typing import Callable, List, Tuple

import httpx


def check_once(url: str, resolver: Callable[[str], List[str]], validate: Callable[..., str]) -> Tuple[str, List[str]]:
    """(reason the URL is refused or '', the addresses that were validated). ``validate`` sees exactly the answer that will be connected to."""
    addrs: List[str] = []

    def remember(host: str) -> List[str]:
        addrs[:] = resolver(httpx.URL(url).raw_host.decode("ascii"))     # the same IDNA form the request and SNI use
        return addrs

    return validate(url, remember), list(dict.fromkeys(addrs))


MAX_ADDRESSES = 3          # each try may wait a whole connect timeout: a name with dozens of dead addresses must not stall the delivery pass


def _order(addrs: List[str]) -> List[str]:
    """Alternate IPv6 and IPv4 (resolver order kept within each), so the few tries cover both families."""
    six, four = [a for a in addrs if ":" in a], [a for a in addrs if ":" not in a]
    first, second = (six, four) if addrs and ":" in addrs[0] else (four, six)
    mixed = [a for pair in zip(first, second) for a in pair]
    return (mixed + first[len(second):] + second[len(first):])[:MAX_ADDRESSES]


class PinnedTransport(httpx.HTTPTransport):
    """Connects to ``request.extensions["pin"]`` (the validated addresses) instead of looking the name up again. The next address is tried only when the
    connection itself fails: after that the receiver may already have the event. No connection is kept: one opened to a shared address under one name
    must never carry another name's request."""

    def __init__(self) -> None:
        super().__init__(limits=httpx.Limits(max_keepalive_connections=0))     # an explicit transport never reads proxy variables

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        addrs = request.extensions.get("pin") or []
        if not addrs:
            raise httpx.ConnectError("no validated address", request=request)
        url = request.url
        last: Exception = httpx.ConnectError("no validated address", request=request)
        for addr in _order(addrs):
            pinned = httpx.Request(request.method, url.copy_with(host=addr.split("%")[0]), headers=request.headers, content=request.content,
                                   extensions={**request.extensions, "sni_hostname": url.raw_host.decode("ascii")})
            try:
                return self.connect(pinned)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                last = e
        raise last

    def connect(self, request: httpx.Request) -> httpx.Response:
        return super().handle_request(request)


def client(timeout: float = 10.0) -> httpx.Client:
    """Behind an outbound proxy the proxy does the look-up, so there is nothing to pin here: keep the ordinary client."""
    if any(os.environ.get(k) for k in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy")):
        return httpx.Client(timeout=timeout, follow_redirects=False)
    return httpx.Client(timeout=timeout, follow_redirects=False, transport=PinnedTransport())
