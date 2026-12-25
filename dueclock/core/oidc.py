"""Single sign-on with OpenID Connect (F-046). Authorization-code flow with PKCE against any standards-following provider (Google Workspace, Microsoft Entra,
Okta, Keycloak, ...). Sign-in only: it replaces the password for people the owner has ALREADY added (users, advisers) and never creates an account; the email
in a verified ID token must match one. Only RS256 ID tokens are accepted, checked for signature (provider's published keys), issuer, audience, expiry and nonce,
and ``email_verified`` must be true. Set DUECLOCK_OIDC_ISSUER, DUECLOCK_OIDC_CLIENT_ID, DUECLOCK_OIDC_CLIENT_SECRET (and optionally DUECLOCK_OIDC_NAME for the
button text, DUECLOCK_OIDC_ENFORCE=1 to switch off email+password sign-in for people so they can only use SSO; the company access key stays as break-glass).
The redirect URI to register at the provider is ``<public base URL>/app/oidc/callback``.
"""
from __future__ import annotations
from .tokens import same

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional
from urllib.parse import urlencode, urlparse

import httpx

TRANSPORT: Optional[httpx.BaseTransport] = None            # tests inject a mock provider here
_CACHE: Dict[str, Any] = {}


class OidcError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    issuer: str
    client_id: str
    client_secret: str
    name: str = "single sign-on"
    enforce: bool = False

    @staticmethod
    def from_env(env: Any) -> Optional["Config"]:
        iss, cid, sec = (env.get("DUECLOCK_OIDC_ISSUER") or "").rstrip("/"), env.get("DUECLOCK_OIDC_CLIENT_ID"), env.get("DUECLOCK_OIDC_CLIENT_SECRET")
        if not (iss and cid and sec):
            return None
        return Config(iss, cid, sec, (env.get("DUECLOCK_OIDC_NAME") or "single sign-on")[:40], str(env.get("DUECLOCK_OIDC_ENFORCE", "")).lower() in ("1", "true", "yes"))


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _client() -> httpx.Client:
    return httpx.Client(transport=TRANSPORT, timeout=8.0, follow_redirects=False)


def _https(url: str) -> str:
    u = urlparse(url)
    if u.scheme != "https" and not (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1")):
        raise OidcError("the provider must use https")
    return url


def discover(cfg: Config) -> Dict[str, Any]:
    hit = _CACHE.get(cfg.issuer)
    if hit and hit[0] > time.time():
        return hit[1]
    with _client() as c:
        d = c.get(_https(cfg.issuer + "/.well-known/openid-configuration")).raise_for_status().json()
    if d.get("issuer", "").rstrip("/") != cfg.issuer:
        raise OidcError("the provider's issuer does not match the configured one")
    for k in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        _https(d.get(k) or "")
    _CACHE[cfg.issuer] = (time.time() + 3600, d)
    return d


def new_flow() -> Dict[str, str]:
    """State (CSRF), nonce (replay) and PKCE verifier: all random, kept only in a short-lived signed cookie."""
    return {"state": secrets.token_urlsafe(24), "nonce": secrets.token_urlsafe(24), "verifier": secrets.token_urlsafe(48)}


def authorize_url(cfg: Config, redirect_uri: str, flow: Dict[str, str]) -> str:
    chal = base64.urlsafe_b64encode(hashlib.sha256(flow["verifier"].encode()).digest()).rstrip(b"=").decode()
    q = urlencode({"response_type": "code", "client_id": cfg.client_id, "redirect_uri": redirect_uri, "scope": "openid email profile", "state": flow["state"],
                   "nonce": flow["nonce"], "code_challenge": chal, "code_challenge_method": "S256"})
    return discover(cfg)["authorization_endpoint"] + ("&" if "?" in discover(cfg)["authorization_endpoint"] else "?") + q


def _verify_rs256(token: str, jwks: Dict[str, Any]) -> Dict[str, Any]:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    try:
        h, p, s = token.split(".")
        head, claims = json.loads(_b64d(h)), json.loads(_b64d(p))
    except Exception:                                                   # noqa: BLE001
        raise OidcError("the ID token is malformed") from None
    if head.get("alg") != "RS256":
        raise OidcError("only RS256 ID tokens are accepted")            # never "none", never HS256 keyed with a public value
    keys = [k for k in jwks.get("keys", []) if k.get("kty") == "RSA" and (not head.get("kid") or k.get("kid") == head.get("kid")) and k.get("use", "sig") == "sig"]
    for k in keys:
        pub = rsa.RSAPublicNumbers(int.from_bytes(_b64d(k["e"]), "big"), int.from_bytes(_b64d(k["n"]), "big")).public_key()
        try:
            pub.verify(_b64d(s), f"{h}.{p}".encode(), padding.PKCS1v15(), hashes.SHA256())
            return claims
        except InvalidSignature:
            continue
    raise OidcError("the ID token's signature does not match the provider's keys")


def check_claims(claims: Dict[str, Any], cfg: Config, nonce: str, now: float) -> str:
    """Validate the claims and return the verified, lower-cased email."""
    if str(claims.get("iss", "")).rstrip("/") != cfg.issuer:
        raise OidcError("wrong issuer")
    aud = claims.get("aud")
    if cfg.client_id not in (aud if isinstance(aud, list) else [aud]) or (isinstance(aud, list) and len(aud) > 1 and claims.get("azp") != cfg.client_id):
        raise OidcError("the token was issued for a different application")
    if float(claims.get("exp", 0)) <= now - 30 or float(claims.get("iat", now)) > now + 300:
        raise OidcError("the token has expired")
    if not same(str(claims.get("nonce", "")), nonce):
        raise OidcError("nonce mismatch")
    email = str(claims.get("email", "")).strip().lower()
    if not email or claims.get("email_verified") not in (True, "true"):
        raise OidcError("the provider has not verified this email address")
    return email


def complete(cfg: Config, redirect_uri: str, code: str, flow: Dict[str, str], now: Optional[float] = None) -> str:
    """Exchange the code (with the PKCE verifier) and return the verified email, or raise OidcError."""
    d = discover(cfg)
    with _client() as c:
        r = c.post(d["token_endpoint"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri, "client_id": cfg.client_id,
                                              "client_secret": cfg.client_secret, "code_verifier": flow["verifier"]}, headers={"Accept": "application/json"})
        if r.status_code != 200 or "id_token" not in r.json():
            raise OidcError("the provider refused the sign-in")
        jwks = c.get(d["jwks_uri"]).raise_for_status().json()
    return check_claims(_verify_rs256(r.json()["id_token"], jwks), cfg, flow["nonce"], now if now is not None else time.time())
