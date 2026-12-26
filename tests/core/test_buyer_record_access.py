"""G05: who may read and write on a buyer's page, and that one business never reaches another's."""
import re
from urllib.parse import urlencode

import pytest

from tests.core.test_reminders import Env, rec

FORM = {"content-type": "application/x-www-form-urlencoded"}
GOOD = "Sturdy-pass-2027"
ACTIONS = [("followups", {"kind": "call", "outcome": "note"}), ("contact", {"mobile": "9876500001", "email": ""}), ("consent", {"opt_in": "yes"}), ("followups/x/delete", {})]


def business(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    e.buyer = e.store.list_invoices(True)[0]["buyer_id"]
    return e


def untouched(e):
    """The buyer's number and consent, which none of the refused requests may change."""
    b = e.store.get_buyer(e.buyer)
    return e.store.followups(), b["mobile"], b["opt_in_at"], b["opted_out_at"]


def as_role(e, role):
    e.app.state.control.create_user(e.tid, f"{role}@acme.example", role, role, GOOD)
    r = e.c.post("/app/login", content=urlencode({"email": f"{role}@acme.example", "password": GOOD}), headers=FORM, follow_redirects=False)
    assert r.status_code == 303, r.text[:300]
    page = e.c.get(f"/app/buyers/{e.buyer}").text
    token = re.search(r'name="csrf" value="([^"]+)"', e.c.get("/app").text).group(1)
    return page, lambda path, data: e.c.post(f"/app/buyers/{e.buyer}/{path}", content=urlencode({"csrf": token, **data}), headers=FORM, follow_redirects=False)


@pytest.mark.parametrize("role", ["viewer", "accountant"])
def test_read_only_roles_see_the_page_without_forms_and_cannot_post(tmp_path, role):
    e = business(tmp_path)
    before = untouched(e)
    page, post = as_role(e, role)
    assert "Open bills" in page and "<form" not in page.split("<main", 1)[1]
    for path, data in ACTIONS:
        assert post(path, data).status_code == 403, path
    assert untouched(e) == before


def test_a_manager_can_write_a_note(tmp_path):
    e = business(tmp_path)
    page, post = as_role(e, "manager")
    assert "Write down a follow-up" in page and post("followups", {"kind": "call", "outcome": "note"}).status_code == 303 and len(e.store.followups()) == 1


def test_another_business_gets_nothing(tmp_path):
    e = business(tmp_path)
    before = untouched(e)
    _, key = e.app.state.control.create_tenant("Other Works")
    e.c.post("/app/login", content="key=" + key, headers=FORM)
    assert e.c.get(f"/app/buyers/{e.buyer}").status_code == 404
    token = re.search(r'name="csrf" value="([^"]+)"', e.c.get("/app/settings").text).group(1)
    for path, data in ACTIONS:
        r = e.c.post(f"/app/buyers/{e.buyer}/{path}", content=urlencode({"csrf": token, **data}), headers=FORM, follow_redirects=False)
        assert r.status_code == 404 or (path == "consent" and r.headers["location"] == "/app/buyers"), path
    assert untouched(e) == before


def test_without_the_form_token_nothing_changes(tmp_path):
    e = business(tmp_path)
    before = untouched(e)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    for path, data in ACTIONS:
        assert e.c.post(f"/app/buyers/{e.buyer}/{path}", content=urlencode(data), headers=FORM, follow_redirects=False).status_code in (303, 400, 403), path
    assert untouched(e) == before
