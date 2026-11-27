"""Field-level encryption for personal data and secrets (F-050).

AES-256-GCM with a key derived per tenant from a master key (HKDF-SHA256), so one customer's database dump cannot be read with another
customer's key and a stolen database file alone reveals no buyer phone numbers, emails, webhook secrets or evidence files. The ciphertext is bound
to its tenant and field name (as authenticated data), so a value copied into another row or tenant fails to decrypt.

Keys: ``DUECLOCK_MASTER_KEYS="newkid:<base64 32 bytes>,oldkid:<base64 32 bytes>"``. The first is used to encrypt; all are accepted for decrypting,
so rotation is: add a new first key, run ``rekey`` per tenant, then remove the old key. With no key configured values are stored as before
(development) and production preflight warns.
Token format: ``enc:1:<kid>:<base64(nonce + ciphertext)>``.
"""
from __future__ import annotations

import base64
import os
from typing import Dict, Mapping, Optional, Union

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PREFIX = "enc:1:"


class VaultError(Exception):
    pass


def generate_key(kid: str) -> str:
    return f"{kid}:{base64.b64encode(os.urandom(32)).decode()}"


class Vault:
    def __init__(self, keys: Optional[Mapping[str, bytes]] = None, current: Optional[str] = None):
        self.keys: Dict[str, bytes] = dict(keys or {})
        for kid, k in self.keys.items():
            if len(k) != 32 or ":" in kid or not kid:
                raise VaultError(f"key '{kid}' must be 32 bytes and its id must not contain ':'")
        self.current = current if current in self.keys else (next(iter(self.keys)) if self.keys else None)
        self._derived: Dict[tuple, AESGCM] = {}

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "Vault":
        raw = (os.environ if env is None else env).get("DUECLOCK_MASTER_KEYS", "").strip()
        keys: Dict[str, bytes] = {}
        for part in filter(None, (p.strip() for p in raw.split(","))):
            kid, _, b64 = part.partition(":")
            try:
                keys[kid] = base64.b64decode(b64, validate=True)
            except ValueError:
                raise VaultError(f"DUECLOCK_MASTER_KEYS entry '{kid}' is not valid base64")
        return cls(keys)

    @property
    def enabled(self) -> bool:
        return self.current is not None

    def _aead(self, kid: str, tenant_id: str) -> AESGCM:
        k = (kid, tenant_id)
        if k not in self._derived:
            self._derived[k] = AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"dueclock|" + tenant_id.encode()).derive(self.keys[kid]))
        return self._derived[k]

    def is_encrypted(self, value: Union[str, bytes, None]) -> bool:
        v = value.decode("latin-1") if isinstance(value, (bytes, memoryview)) else value
        return isinstance(v, str) and v.startswith(PREFIX)

    def kid_of(self, token: Union[str, bytes]) -> Optional[str]:
        t = token.decode("latin-1") if isinstance(token, bytes) else token
        return t.split(":", 3)[2] if self.is_encrypted(t) else None

    def encrypt(self, tenant_id: str, field: str, plain: Union[str, bytes, None]) -> Union[str, None]:
        """None and '' pass through. With no key configured the value is returned unchanged."""
        if plain is None or plain == "" or plain == b"":
            return plain  # type: ignore[return-value]
        if not self.enabled:
            return plain  # type: ignore[return-value]
        data = plain.encode() if isinstance(plain, str) else bytes(plain)
        nonce = os.urandom(12)
        ct = self._aead(self.current, tenant_id).encrypt(nonce, data, f"{tenant_id}|{field}".encode())
        return f"{PREFIX}{self.current}:{base64.b64encode(nonce + ct).decode()}"

    def decrypt(self, tenant_id: str, field: str, token: Union[str, bytes, memoryview, None], as_bytes: bool = False):
        """Plaintext values (from before encryption was switched on) pass through unchanged."""
        if token is None:
            return token
        raw = bytes(token) if isinstance(token, memoryview) else token
        t = raw.decode("latin-1") if isinstance(raw, bytes) else raw
        if not t.startswith(PREFIX):
            return raw if as_bytes or not isinstance(raw, bytes) else raw.decode()
        try:
            _, _, kid, body = t.split(":", 3)
            blob = base64.b64decode(body)
            plain = self._aead(kid, tenant_id).decrypt(blob[:12], blob[12:], f"{tenant_id}|{field}".encode())
        except (KeyError, ValueError, InvalidTag):
            raise VaultError(f"cannot decrypt {field}: unknown key, wrong tenant or the value was altered")
        return plain if as_bytes else plain.decode()

    def needs_rekey(self, value) -> bool:
        """True for plaintext (when a key exists) and for values under an older key."""
        if value is None or value == "" or value == b"" or not self.enabled:
            return False
        return (not self.is_encrypted(value)) or self.kid_of(value if not isinstance(value, memoryview) else bytes(value)) != self.current
