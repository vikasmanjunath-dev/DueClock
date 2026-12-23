from dueclock.core import a11y
from tests.core.test_advisers import two_clients
from tests.core.test_disputes import disputed
from tests.core.test_users_roles import FORM, GOOD, login


def test_pages_added_since_the_first_audit_pass_the_automated_checks(tmp_path):
    e, iid = disputed(tmp_path)
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    for lang in ("en", "hi", "kn"):
        page = e.c.get(f"/p/{tok}?lang={lang}").text                                              # disputed: status line and the file form
        assert "dispute/file" in page and a11y.check_html(page) == [], (lang, a11y.check_html(page))
    e.c.put(f"/v1/invoices/{iid}/dispute", json={"resolved": True, "outcome": "paid"}, headers=e.h)
    assert a11y.check_html(e.c.get(f"/p/{tok}").text) == []                                        # closed notice
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    for path in ("/app/insights", "/app/settings", "/app/users", "/app/privacy", "/app/ask?q=top+3&prev=top+5+buyers", f"/app/invoices/{iid}"):
        problems = a11y.check_html(e.c.get(path).text)
        assert problems == [], (path, problems)


def test_adviser_client_list_with_the_bulk_form_passes(tmp_path):
    e, cp, mine, other, third, ad = two_clients(tmp_path)
    cp.grant_adviser(mine, "ca@firm.example", "manager", "boss")
    cp.grant_adviser(other, "ca@firm.example", "viewer", "boss")
    login(e, "ca@firm.example", GOOD)
    page = e.c.get("/app/clients").text
    assert 'form="bulk"' in page and a11y.check_html(page) == [], a11y.check_html(page)


def test_keyboard_checks_catch_forms_without_submit_and_unreachable_controls():
    shell = '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>t</title></head><body><a href="#m">skip</a><main id="m"><h1>x</h1>{}</main></body></html>'
    ok = lambda body: a11y.check_html(shell.format(body))
    assert ok('<form><label for="a">A</label><input id="a"><button>Go</button></form>') == []
    assert ok('<form id="f"><label for="a">A</label><input id="a"></form><button form="f">Go</button>') == []                       # a button tied by form=id counts
    assert ok('<form><button type="button">Not submit</button><input aria-label="a"></form>') == ["a form has no submit button, so a keyboard user cannot send it"]
    assert ok('<form><input aria-label="a"></form>') == ["a form has no submit button, so a keyboard user cannot send it"]
    assert any("taken out of keyboard focus" in p for p in ok('<button tabindex="-1">x</button>')) and ok('<div tabindex="-1">panel</div>') == []
    assert any("cannot be reached by keyboard" in p for p in ok('<div role="button">x</div>')) and ok('<div role="button" tabindex="0">x</div>') == []


def test_privacy_code_page_passes_the_automated_checks_in_every_language(tmp_path):
    from tests.core.test_privacy import _linked
    e, tok = _linked(tmp_path)
    loc = e.c.post(f"/p/{tok}/privacy", content="kind=access", headers=FORM).headers["location"]
    for lang in ("en", "hi", "kn"):
        page = e.c.get(loc.split("&lang=")[0] + f"&lang={lang}").text
        assert 'name="code"' in page and a11y.check_html(page) == [], (lang, a11y.check_html(page))


def test_buyer_contacts_page_with_a_preview_passes_the_automated_checks(tmp_path):
    from tests.core.test_contacts_import import CSV, env_with_buyers
    from urllib.parse import quote
    e = env_with_buyers(tmp_path)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    import re
    csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get("/app/contacts").text).group(1)
    assert a11y.check_html(e.c.get("/app/contacts").text) == []
    prev = e.c.post("/app/contacts", content=f"csrf={csrf}&action=preview&text={quote(CSV)}", headers=FORM).text
    assert "Preview" in prev and a11y.check_html(prev) == [], a11y.check_html(prev)


def test_inline_style_attributes_are_reported_because_the_security_policy_drops_them():
    shell = '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>t</title></head><body><a href="#m">skip</a><main id="m"><h1>x</h1>{}</main></body></html>'
    assert any("inline style attribute" in p for p in a11y.check_html(shell.format('<input aria-label="a" style="width:100%">')))
    assert a11y.check_html(shell.format('<input aria-label="a" class="w100">')) == []
