"""A refused owner form says which field, marks it, and opens whatever it was folded inside."""
import re

import pytest

from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


@pytest.fixture()
def page(tmp_path):
    e = Env(tmp_path, records=[rec(1)], optin=False)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    iid = e.invoices()["INV/1"]["id"]
    token = re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get(f"/app/invoices/{iid}").text).group(1)

    def submit(path, body):
        r = e.c.post(f"/app/invoices/{iid}/{path}", content=f"csrf={token}&{body}", headers=FORM)
        assert r.status_code == 303, r.status_code
        return e.c.get(r.headers["location"]).text

    return submit


@pytest.mark.parametrize("path,body,field", [
    ("adjustments", "kind=payment&date=2099-01-01&amount=5", "ad"),
    ("adjustments", "kind=payment&date=2027-01-05&amount=x", "aa"),
    ("adjustments", "kind=payment&date=2027-01-05&amount=0", "aa"),
    ("terms", "days=90", "td"),
    ("optin", "opt=yes", "cf"),
    ("optin", "opt=yes&confirm=on&ch_email=on", "em"),
])
def test_the_failing_field_is_marked_and_explained(page, path, body, field):
    html = page(path, body)
    assert re.search(rf'id="{field}" aria-invalid="true" aria-describedby="err_field" autofocus', html)
    assert html.count('id="err_field"') == 1
    at = html.index(f'id="{field}" aria-invalid')
    start = html.rfind("<details", 0, at)
    if start > html.rfind("</details>", 0, at):
        assert html[start:].startswith("<details open")
