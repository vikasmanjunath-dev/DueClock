"""Password hashing for owner-screen users (F-046): scrypt with a random salt, constant-time comparison. No password is ever stored or logged."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re

N, R, P = 2 ** 14, 8, 1
MIN_LENGTH = 10
_COMMON = {"password", "password1", "1234567890", "qwertyuiop", "letmein123", "welcome123", "dueclock123"}


def policy_error(pw: str) -> str:
    if len(pw) < MIN_LENGTH:
        return f"password must be at least {MIN_LENGTH} characters"
    if pw.lower() in _COMMON or len(set(pw)) < 5:
        return "password is too easy to guess"
    if not (re.search(r"[A-Za-z]", pw) and re.search(r"[^A-Za-z]", pw)):
        return "password needs letters and at least one digit or symbol"
    return ""


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return "scrypt$%d$%d$%d$%s$%s" % (N, R, P, base64.b64encode(salt).decode(), base64.b64encode(h).decode())


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got, base64.b64decode(h))
    except Exception:
        return False


DUMMY = hash_password("not-a-real-password-0")        # verified against when the email is unknown, so timing does not reveal which emails exist
