"""The visitor's address behind a host's proxy (only when DUECLOCK_TRUST_PROXY is set).

uvicorn, told to trust every proxy, takes the FIRST X-Forwarded-For entry, and the visitor writes that one: each made-up value would get a fresh
login and scan allowance. This takes the value the host's proxy wrote instead: the host's own header where it has one, else the LAST entry.
"""
from __future__ import annotations

import ipaddress
from typing import Mapping, Optional

# (environment variable the host sets, header its proxy sets to the visitor's address)
HOSTS = (("FLY_APP_NAME", "fly-client-ip"), ("VERCEL", "x-real-ip"))


def trusted_header(env: Mapping[str, str]) -> str:
    """DUECLOCK_CLIENT_IP_HEADER names it outright; otherwise known hosts are recognised; otherwise X-Forwarded-For."""
    named = (env.get("DUECLOCK_CLIENT_IP_HEADER") or "").strip().lower()
    return named or next((header for var, header in HOSTS if env.get(var)), "x-forwarded-for")


def address(headers, header: str) -> Optional[str]:
    values = [v.decode("latin1") for k, v in headers if k == header.encode("latin1")]
    if not values:
        return None
    last = values[-1].split(",")[-1].strip()
    if last.startswith("[") and "]" in last:
        last = last[1:last.index("]")]
    elif last.count(":") == 1:
        last = last.split(":")[0]
    try:
        return str(ipaddress.ip_address(last))
    except ValueError:
        return None


class ClientAddress:
    def __init__(self, app, header: str):
        self.app, self.header = app, header

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            found = address(scope.get("headers") or (), self.header)
            if found:
                scope = dict(scope, client=(found, 0))
        await self.app(scope, receive, send)
