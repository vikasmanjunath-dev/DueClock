"""Every data table has column or row headers with a scope and a name, so a screen reader can tell them apart; contact inputs say what they hold."""
import re

from dueclock.core.polish import name_tables
from tests.core.test_reminders import Env, rec

FORM = {"content-type": "application/x-www-form-urlencoded"}
PAGES = ("/app", "/app/insights", "/app/report", "/app/settings", "/app/users", "/app/worklist", "/app/treds", "/app/approvals", "/app/privacy")


def _check(html: str, where: str):
    for attrs, inner in re.findall(r"<table((?:\s[^>]*)?)>(.*?)</table>", html, re.S):
        if "<th" not in inner:
            continue
        assert "aria-label=" in attrs or "<caption" in inner, (where, inner[:80])
        assert not re.findall(r"<th(?![a-z])(?![^>]*\bscope=)", inner), (where, inner[:120])


def test_tables_are_named_and_scoped_on_every_page(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10"), rec(2, date_="2026-12-10")])
    iid = e.c.get("/v1/invoices", headers=e.h).json()["invoices"][0]["id"]
    token = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    for url in PAGES + (f"/app/invoices/{iid}", f"/app/invoices/{iid}/certificate", f"/p/{token}", f"/p/{token}/statement"):
        r = e.c.get(url)
        assert r.status_code == 200 and "<main" in r.text, (url, r.status_code)
        _check(r.text, url)
    for url in ("/app/settings", "/app/users"):
        for tag in re.findall(r'<input[^>]*type="(?:email|tel)"[^>]*>', e.c.get(url).text):
            assert "autocomplete=" in tag, (url, tag)


def test_name_comes_from_the_heading_above_and_quotes_are_safe():
    out = name_tables('<h2>Ageing</h2><table><tr><th>A</th></tr></table><h2>Say "hi"</h2><table><tr><th scope="row">B</th><td>1</td></tr></table>')
    assert '<table aria-label="Ageing"><tr><th scope="col">A</th>' in out
    assert 'aria-label="Say &quot;hi&quot;"' in out and out.count("scope=") == 2
    assert name_tables('<table role="presentation"><tr><th>x</th></tr></table>') == '<table role="presentation"><tr><th>x</th></tr></table>'
