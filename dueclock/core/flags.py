"""Feature flags and staged rollout (F-052).

Order of precedence for a flag on a tenant: (1) the tenant's own override (``on`` / ``off``), (2) the environment, ``DUECLOCK_FLAGS="name=on,other=off"``,
(3) percentage rollout (a stable hash of the tenant id below ``rollout_pct`` turns it on: the same tenants stay in as the percentage grows), (4) the default.
Flags gate *availability* of a feature; they are for staged rollout and for switching a feature off fast if it misbehaves, not for per-user settings.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from typing import Dict, Mapping, Optional, Tuple


@dataclass(frozen=True)
class Flag:
    default: bool
    description: str
    rollout_pct: Optional[int] = None        # 0-100; None = no staged rollout


FLAGS: Dict[str, Flag] = {
    "filing_pack": Flag(True, "Filing pack dossier for a practitioner"),
    "webhooks": Flag(True, "Outbound webhooks"),
    "send_time_optimiser": Flag(True, "Send-time optimiser and its report"),
}


def bucket(tenant_id: str, name: str) -> int:
    return int(hashlib.sha256(f"{name}|{tenant_id}".encode()).hexdigest()[:8], 16) % 100


def resolve(tenant_id: str, name: str, override: Optional[str] = None, env: Optional[Mapping[str, str]] = None, flags: Optional[Dict[str, Flag]] = None) -> Tuple[bool, str]:
    reg = flags or FLAGS
    if name not in reg:
        raise KeyError(name)
    if override in ("on", "off"):
        return override == "on", "tenant override"
    raw = (os.environ if env is None else env).get("DUECLOCK_FLAGS", "")
    for part in filter(None, (p.strip() for p in raw.split(","))):
        k, _, v = part.partition("=")
        if k == name and v in ("on", "off"):
            return v == "on", "environment"
    f = reg[name]
    if f.rollout_pct is not None:
        return bucket(tenant_id, name) < f.rollout_pct, f"rollout {f.rollout_pct}%"
    return f.default, "default"
