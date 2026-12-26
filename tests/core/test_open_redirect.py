"""Open redirects (T-088): no response may send the browser to another site. Hostile values go into every form field and query parameter of the owner screen and the buyer pages."""
import re
from urllib.parse import urlsplit

from fastapi.routing import APIRoute

from tests.core.test_authorization_sweep import SKIP, _signed_in
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM

EVIL = ["//evil.example/x", "https://evil.example", "http:evil.example", "\\\\evil.example", "/\\evil.example", "///evil.example", "javascript:alert(1)", "%2f%2fevil.example",
        "/app@evil.example", "\t//evil.example", " //evil.example", "/%09/evil.example", "data:text/html,x", "/app?next=//evil.example"]


def _offsite(resp):
    loc = resp.headers.get("location")
    if not loc:
        return False
    u = urlsplit(loc)
    return bool(u.netloc) or not loc.startswith("/") or loc.startswith("//")


def test_no_owner_or_buyer_route_redirects_off_site(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    csrf = _signed_in(e, "owner")
    bad, n = [], 0
    for r in e.app.routes:
        if not isinstance(r, APIRoute) or not r.path.startswith(("/app", "/p/")) or r.path.startswith(SKIP):
            continue
        url = re.sub(r"\{(\w+)\}", lambda m: tok if m.group(1) == "token" else (iid if "invoice" in m.group(1) else "x"), r.path)
        for evil in EVIL:
            fields = f"csrf={csrf}&next={evil}&back={evil}&redirect={evil}&return_to={evil}&url={evil}&path={evil}&msg={evil}&to={evil}&name={evil}"
            if "GET" in r.methods:
                resp = e.c.get(url, params={"next": evil, "back": evil, "redirect": evil, "return_to": evil, "url": evil, "msg": evil, "err": evil}, follow_redirects=False)
            else:
                resp = e.c.post(url, content=fields, headers=FORM, follow_redirects=False)
            n += 1
            if _offsite(resp):
                bad.append((r.path, evil, resp.headers.get("location")))
    assert n >= 300, n
    assert bad == [], bad[:5]
