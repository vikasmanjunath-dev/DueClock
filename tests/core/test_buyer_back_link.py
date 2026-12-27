"""E10: when a buyer's entry is refused, the page offers the way back, in their language."""
import pytest

from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


@pytest.mark.parametrize("lang,text", [("en", "Back to the invoice"), ("hi", "इनवॉइस पर वापस जाएँ"), ("kn", "ಇನ್‌ವಾಯ್ಸ್‌ಗೆ ಹಿಂತಿರುಗಿ")])
def test_a_refused_date_leads_back(tmp_path, lang, text):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    tok = e.c.post(f"/v1/invoices/{e.invoices()['INV/1']['id']}/link", headers=e.h).json()["url"].split("/p/")[1]
    r = e.c.post(f"/p/{tok}/promise?lang={lang}", content="date=2020-01-01", headers=FORM)
    assert r.status_code == 400 and f'<a href="/p/{tok}?lang={lang}">{text}</a>' in r.text
