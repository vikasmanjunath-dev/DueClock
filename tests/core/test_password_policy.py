"""Password policy and hashing (T-092): length, easy-to-guess and letters-plus-digit rules; scrypt parameters at least the current floor; unique salts; constant-time verify; malformed stored values are
refused not crashed; the same accented password typed two ways is accepted (B-075)."""
import re
import unicodedata

import pytest

from dueclock.core import passwords as P


@pytest.mark.parametrize("pw,ok", [("short1", False), ("a" * 9 + "1", False), ("password1", False), ("Password1!", True), ("1234567890", False), ("abcdefghij", False), ("aaaaaaaaa1", False),
                                   ("correct horse 7", True), ("ಕನ್ನಡ-ಪಾಸ್ವರ್ಡ್-1", True), ("", False), ("ab12" * 100, False), ("abcde12345", True), ("x9" * 5, False), ("Zx9Qw" * 40, True)])
def test_policy(pw, ok):
    assert (P.policy_error(pw) == "") is ok, (pw, P.policy_error(pw))


def test_hash_cost_is_at_least_the_current_floor_and_salts_differ():
    a, b = P.hash_password("Correct-Horse-7"), P.hash_password("Correct-Horse-7")
    assert a != b and a.startswith("scrypt$16384$8$1$")                                      # N=2**14, r=8, p=1: the OWASP-acceptable minimum for interactive logins
    assert P.N >= 2 ** 14 and P.R >= 8 and P.MIN_LENGTH >= 10
    assert re.fullmatch(r"scrypt\$\d+\$\d+\$\d+\$[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+", a)


def test_verify_accepts_the_right_one_and_refuses_everything_else_without_raising():
    h = P.hash_password("Correct-Horse-7")
    assert P.verify_password("Correct-Horse-7", h) and not P.verify_password("Correct-Horse-8", h) and not P.verify_password("", h)
    for bad in ("", "x", "scrypt$1$2$3", "scrypt$a$b$c$d$e", "scrypt$16384$8$1$!!!$!!!", "bcrypt$1$2$3$4$5", None):
        assert P.verify_password("Correct-Horse-7", bad) is False
    assert P.verify_password("a\x00b-Password1", P.hash_password("a\x00b-Password1")) and not P.verify_password("a-Password1", P.hash_password("a\x00b-Password1"))


def test_the_unknown_email_dummy_costs_the_same_as_a_real_hash():
    assert P.DUMMY.startswith("scrypt$%d$%d$%d$" % (P.N, P.R, P.P))
    assert P.verify_password("anything-else-1", P.DUMMY) is False


def test_an_accent_typed_two_ways_is_the_same_password_and_old_hashes_still_work():
    composed, decomposed = unicodedata.normalize("NFC", "café-Passw0rd"), unicodedata.normalize("NFD", "café-Passw0rd")
    assert composed != decomposed
    h = P.hash_password(composed)
    assert P.verify_password(decomposed, h) and P.verify_password(composed, h)
    import base64, hashlib, os
    salt = os.urandom(16)
    legacy = "scrypt$%d$%d$%d$%s$%s" % (P.N, P.R, P.P, base64.b64encode(salt).decode(), base64.b64encode(hashlib.scrypt(decomposed.encode(), salt=salt, n=P.N, r=P.R, p=P.P, dklen=32)).decode())
    assert P.verify_password(decomposed, legacy)                                              # made before normalisation existed, from the raw form
