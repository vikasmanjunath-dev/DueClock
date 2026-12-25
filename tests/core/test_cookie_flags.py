"""Cookie flags (T-084): every set_cookie / delete_cookie in the server code carries HttpOnly, SameSite and (for sessions) a Secure value tied to https. Source-level so a new cookie cannot slip in without them."""
import ast
import pathlib

CORE = pathlib.Path(__file__).resolve().parents[2] / "dueclock" / "core"


def _calls(name):
    for p in sorted(CORE.glob("*.py")):
        for n in ast.walk(ast.parse(p.read_text())):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == name:
                yield p.name, n.lineno, {k.arg: k.value for k in n.keywords if k.arg}


def test_every_cookie_set_is_httponly_with_samesite_and_a_secure_flag():
    found = list(_calls("set_cookie"))
    assert len(found) >= 6, found
    bad = []
    for f, ln, kw in found:
        if not (isinstance(kw.get("httponly"), ast.Constant) and kw["httponly"].value is True):
            bad.append((f, ln, "httponly"))
        if not (isinstance(kw.get("samesite"), ast.Constant) and kw["samesite"].value in ("strict", "lax")):
            bad.append((f, ln, "samesite"))
        if "secure" not in kw:
            bad.append((f, ln, "secure"))
    assert bad == [], bad


def test_cookie_removal_uses_the_same_path_so_the_browser_really_drops_it():
    for f, ln, kw in _calls("delete_cookie"):
        assert "path" in kw, (f, ln)


def test_the_real_session_cookie_is_httponly_and_strict(tmp_path):
    from tests.core.test_authorization_sweep import _signed_in
    from tests.core.test_reminders import Env, rec
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    _signed_in(e, "owner")
    jar = [c for c in e.c.cookies.jar if c.name.startswith("dc")]
    assert jar, "no session cookie"
    for c in jar:
        rest = {k.lower(): v for k, v in c._rest.items()}
        assert "httponly" in rest and rest.get("samesite", "").lower() == "strict", (c.name, rest)
