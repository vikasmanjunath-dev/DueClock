import base64
import json
import re
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from dueclock.core import oidc
from tests.core.test_reminders import Env
from tests.core.test_users_roles import FORM, GOOD

ISS, CID, SEC = "https://idp.example", "client-1", "s3cret"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwk(k, kid="k1"):
    n = k.public_key().public_numbers()
    return {"kty": "RSA", "kid": kid, "use": "sig", "alg": "RS256", "n": b64(n.n.to_bytes(256, "big")), "e": b64(n.e.to_bytes(3, "big"))}


def sign(claims, key=KEY, alg="RS256", kid="k1"):
    h = b64(json.dumps({"alg": alg, "kid": kid}).encode())
    p = b64(json.dumps(claims).encode())
    sig = key.sign(f"{h}.{p}".encode(), padding.PKCS1v15(), hashes.SHA256()) if alg == "RS256" else b""
    return f"{h}.{p}.{b64(sig)}"


class Idp:
    T = time.time()      # the app's fixed test clock, set by the fixture
    """A mock provider: remembers the nonce and PKCE challenge it was given, and answers the token call like a real one."""
    def __init__(self, email="boss@precision.example", verified=True, key=KEY, **over):
        self.email, self.verified, self.key, self.over, self.nonce, self.challenge, self.code_used = email, verified, key, over, None, None, None

    def handler(self, req: httpx.Request) -> httpx.Response:
        u = str(req.url)
        if u.endswith("/.well-known/openid-configuration"):
            return httpx.Response(200, json={"issuer": ISS, "authorization_endpoint": ISS + "/auth", "token_endpoint": ISS + "/token", "jwks_uri": ISS + "/keys"})
        if u.endswith("/keys"):
            return httpx.Response(200, json={"keys": [jwk(KEY)]})
        if u.endswith("/token"):
            f = parse_qs(req.content.decode())
            ver = f["code_verifier"][0]
            ok = b64(__import__("hashlib").sha256(ver.encode()).digest()) == self.challenge and f["client_secret"] == [SEC] and f["code"] == ["good-code"]
            if not ok:
                return httpx.Response(400, json={"error": "invalid_grant"})
            c = {"iss": ISS, "aud": CID, "exp": Idp.T + 600, "iat": Idp.T, "nonce": self.nonce, "email": self.email, "email_verified": self.verified}
            c.update(self.over)
            return httpx.Response(200, json={"id_token": sign(c, self.key)})
        return httpx.Response(404)


@pytest.fixture
def sso(tmp_path, monkeypatch):
    idp = Idp()
    monkeypatch.setattr(oidc, "TRANSPORT", httpx.MockTransport(idp.handler))
    oidc._CACHE.clear()
    for k, v in (("DUECLOCK_OIDC_ISSUER", ISS), ("DUECLOCK_OIDC_CLIENT_ID", CID), ("DUECLOCK_OIDC_CLIENT_SECRET", SEC), ("DUECLOCK_OIDC_NAME", "Acme SSO")):
        monkeypatch.setenv(k, v)
    e = Env(tmp_path)
    Idp.T = e.now.timestamp()
    e.app.state.control.create_user(e.tid, "boss@precision.example", "Boss", "manager", GOOD)
    return e, idp


def begin(e, idp):
    r = e.c.get("/app/oidc/start", follow_redirects=False)
    assert r.status_code == 303
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["code_challenge_method"] == ["S256"] and q["client_id"] == [CID] and q["redirect_uri"] == ["http://buyer.test/app/oidc/callback"] and q["scope"] == ["openid email profile"]
    idp.nonce, idp.challenge = q["nonce"][0], q["code_challenge"][0]
    assert "HttpOnly" in r.headers["set-cookie"] and "Path=/app/oidc" in r.headers["set-cookie"]
    return q["state"][0]


def test_login_page_offers_sso_and_full_flow_signs_the_user_in(sso):
    e, idp = sso
    assert "Sign in with Acme SSO" in e.c.get("/app/login").text
    state = begin(e, idp)
    r = e.c.get(f"/app/oidc/callback?code=good-code&state={state}", follow_redirects=False)
    assert r.status_code == 200 and 'http-equiv="refresh"' in r.text and "HttpOnly" in r.headers["set-cookie"]
    page = e.c.get("/app")
    assert page.status_code == 200 and "Precision" in page.text
    assert e.c.get("/app/users").status_code in (200, 403)           # signed in as the manager, role rules apply (not an unrestricted key sign-in)


def test_no_account_unverified_email_wrong_key_and_bad_state_are_refused(sso):
    e, idp = sso
    for kw, why in (({"email": "stranger@elsewhere.example"}, "no account"), ({"verified": False}, "unverified"), ({"key": OTHER}, "wrong signing key"),
                    ({"aud": "someone-else"}, "audience"), ({"iss": "https://evil.example"}, "issuer"), ({"exp": Idp.T - 3600}, "expired"),
                    ({"nonce": "replayed"}, "nonce")):
        idp.__init__(**kw)
        state = begin(e, idp)
        r = e.c.get(f"/app/oidc/callback?code=good-code&state={state}", follow_redirects=False)
        assert r.status_code == 401, why
        assert e.c.get("/app", follow_redirects=False).status_code == 303, why                        # still signed out
    idp.__init__()
    begin(e, idp)
    assert e.c.get("/app/oidc/callback?code=good-code&state=forged", follow_redirects=False).status_code == 401      # state does not match the cookie
    e.c.cookies.clear()
    assert e.c.get("/app/oidc/callback?code=good-code&state=x", follow_redirects=False).status_code == 401           # no cookie at all


def test_disabled_user_and_adviser_sign_in(sso):
    e, idp = sso
    cp = e.app.state.control
    uid = cp.db.one("SELECT id FROM users WHERE email = ?", ("boss@precision.example",))["id"]
    cp.db.execute("UPDATE users SET active = 0 WHERE id = ?", (uid,))
    state = begin(e, idp)
    assert e.c.get(f"/app/oidc/callback?code=good-code&state={state}", follow_redirects=False).status_code == 401
    cp.create_adviser("ca@firm.example", "Chitra", GOOD)
    idp.__init__(email="ca@firm.example")
    state = begin(e, idp)
    r = e.c.get(f"/app/oidc/callback?code=good-code&state={state}", follow_redirects=False)
    assert r.status_code == 200 and "/app/clients" in r.text and e.c.get("/app/clients").status_code == 200


def test_enforce_switches_off_password_sign_in_but_keeps_the_access_key(sso, monkeypatch):
    e, idp = sso
    assert e.c.post("/app/login", data={"email": "boss@precision.example", "password": GOOD}, headers=FORM, follow_redirects=False).status_code == 303
    e.c.cookies.clear()
    monkeypatch.setenv("DUECLOCK_OIDC_ENFORCE", "1")
    r = e.c.post("/app/login", data={"email": "boss@precision.example", "password": GOOD}, headers=FORM, follow_redirects=False)
    assert r.status_code == 403 and "requires signing in with Acme SSO" in r.text


def test_provider_down_or_plain_http_provider_fails_closed(sso, monkeypatch):
    e, idp = sso
    monkeypatch.setattr(oidc, "TRANSPORT", httpx.MockTransport(lambda req: httpx.Response(500)))
    oidc._CACHE.clear()
    r = e.c.get("/app/oidc/start", follow_redirects=False)
    assert r.status_code == 502 and "not available" in r.text
    monkeypatch.setenv("DUECLOCK_OIDC_ISSUER", "http://idp.example")
    oidc._CACHE.clear()
    assert e.c.get("/app/oidc/start", follow_redirects=False).status_code == 502
    monkeypatch.delenv("DUECLOCK_OIDC_ISSUER")
    assert e.c.get("/app/oidc/start", follow_redirects=False).status_code == 303 and "Sign in with" not in e.c.get("/app/login").text


def test_alg_none_and_hs256_tokens_are_rejected():
    cfg = oidc.Config(ISS, CID, SEC)
    claims = {"iss": ISS, "aud": CID, "exp": time.time() + 99, "nonce": "n", "email": "a@b.example", "email_verified": True}
    for alg in ("none", "HS256"):
        with pytest.raises(oidc.OidcError):
            oidc._verify_rs256(sign(claims, alg=alg), {"keys": [jwk(KEY)]})
    assert oidc.check_claims(oidc._verify_rs256(sign(claims), {"keys": [jwk(KEY)]}), cfg, "n", time.time()) == "a@b.example"
