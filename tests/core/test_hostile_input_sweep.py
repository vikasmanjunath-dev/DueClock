"""Hostile values into every owner form, date field and query parameter; hostile names onto every page (T-170, T-171, T-172, T-175)."""
import re
from urllib.parse import quote

import pytest

from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM

BAD = ["inf", "-inf", "nan", "1e400", "9" * 10000, "-1", "0000-00-00", "0001-01-01", "9999-12-31", "2027-02-31", "%00", "\u202e\U0001F600", "'\"><x>", ""]
FIELDS = ("amount date days pay_amount pay_on waive discount kind note invoice_id credit_id agreed_days limit q since until as_of language "
          "source reason name email mobile text url role password label size cursor format sort page").split()


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    e = Env(tmp_path_factory.mktemp("sweep"))
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    inv = e.invoices()["INV/1"]
    e.c.post("/v1/credits/import", json={"text": "date,narration,deposit\n05/01/2027,NEFT X,500\n"}, headers=e.h)
    ids = {"invoice_id": inv["id"], "buyer_id": inv["buyer_id"], "credit_id": e.c.get("/v1/credits", headers=e.h).json()["credits"][0]["id"]}
    e.csrf = re.search(r'name="csrf" value="(\w+)"', e.c.get(f"/app/invoices/{inv['id']}").text).group(1)
    e.fill = lambda p: re.sub(r"\{(\w+)\}", lambda m: ids.get(m.group(1), "x"), p)
    return e


def routes(app, method, prefix):
    return sorted({r.path for r in app.routes if method in (getattr(r, "methods", None) or ()) and r.path.startswith(prefix)})


def test_no_owner_form_answers_with_a_server_error(world):
    e, failed = world, []
    paths = [p for p in routes(e.app, "POST", "/app") if p not in ("/app/logout", "/app/login")]
    assert len(paths) >= 20
    for p in paths:
        for bad in BAD:
            body = f"csrf={e.csrf}&confirm=yes&" + "&".join(f"{k}={quote(bad)}" for k in FIELDS)
            try:
                code = e.c.post(e.fill(p), content=body, headers=FORM).status_code
            except Exception as x:                                    # noqa: BLE001 - the test client re-raises server errors
                code = type(x).__name__
            if not isinstance(code, int) or code >= 500:
                failed.append((p, bad[:20], code))
        e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    assert failed == []


def test_no_get_parameter_causes_a_server_error(world):
    e, failed = world, []
    for p in routes(e.app, "GET", "/"):
        if p.startswith(("/docs", "/redoc", "/openapi")):
            continue
        for bad in BAD:
            try:
                code = e.c.get(e.fill(p), params={k: bad[:300] for k in FIELDS + ["include_paid", "prev", "month", "year"]}, headers=e.h).status_code
            except Exception as x:                                    # noqa: BLE001
                code = type(x).__name__
            if not isinstance(code, int) or code >= 500 and p != "/v1/ready":
                failed.append((p, bad[:20], code))
    assert failed == []


def test_hostile_names_are_escaped_on_every_page(tmp_path):
    evil = '<script>alert(1)</script>"\'><img src=x onerror=y>'
    e = Env(tmp_path, records=[{**rec(1, buyer=evil), "invoice_number": "INV<b>1"}])
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    inv = next(iter(e.invoices().values()))
    link = e.c.post(f"/v1/invoices/{inv['id']}/link", headers=e.h).json()
    token = link["url"].rsplit("/p/", 1)[1]
    pages = [p.replace("{invoice_id}", inv["id"]) for p in routes(e.app, "GET", "/app") if "{" not in p or p.count("{") == 1 and "{invoice_id}" in p]
    pages += [f"/p/{token}", f"/p/{token}/statement", f"/p/{token}/recon"]
    seen = 0
    for p in pages:
        r = e.c.get(p)
        if r.headers.get("content-type", "").startswith("text/html"):
            seen += 1
            assert "<script>alert" not in r.text and "<img src=x" not in r.text and "INV<b>1" not in r.text, p
    assert seen >= 15
