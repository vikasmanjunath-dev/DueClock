from dueclock.core.site_info import operator_footer
from tests.core.test_reminders import Env, rec


def test_legal_pages_say_they_are_not_published_and_footer_names_the_operator_when_configured(tmp_path, monkeypatch):
    for k in ("DUECLOCK_OPERATOR_NAME", "DUECLOCK_OPERATOR_ADDRESS", "DUECLOCK_SUPPORT_EMAIL", "DUECLOCK_TERMS_URL", "DUECLOCK_PRIVACY_URL"):
        monkeypatch.delenv(k, raising=False)
    e = Env(tmp_path, records=[rec(1)])
    for path in ("/privacy", "/terms"):
        r = e.c.get(path)
        assert r.status_code == 200 and "not been published yet" in r.text
    assert 'href="/terms"' in operator_footer() and "@" not in operator_footer()
    monkeypatch.setenv("DUECLOCK_OPERATOR_NAME", "Acme <Ops>")
    monkeypatch.setenv("DUECLOCK_SUPPORT_EMAIL", "help@acme.example")
    monkeypatch.setenv("DUECLOCK_TERMS_URL", "https://acme.example/terms")
    foot = operator_footer()
    assert "Acme &lt;Ops&gt;" in foot and "mailto:help@acme.example" in foot and "https://acme.example/terms" in foot and foot.count("<footer>") == 1
    iid = e.invoices()["INV/1"]["id"]
    link = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"]
    assert "help@acme.example" in e.c.get("/p/" + link.split("/p/")[1]).text
