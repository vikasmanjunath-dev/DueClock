"""E20: screens stay a size a phone can open however many invoices there are."""
from dueclock.core import owner_pages
from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def test_long_tables_are_cut_and_say_so(tmp_path, monkeypatch):
    monkeypatch.setattr(owner_pages, "SHOWN_ROWS", 3)
    e = Env(tmp_path, records=[rec(i, buyer=f"Buyer {i}", mobile=f"+91 98450{i:05d}", date_="2026-09-10") for i in range(1, 7)])
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    treds = e.c.get("/app/treds").text
    assert "The first 3 of 6 invoices are shown" in treds and treds.count('data-label="Ready?"') == 3
    insights = e.c.get("/app/insights").text
    assert "The first 3 of 6 buyers are shown" in insights and "The first 3 of 6 buyers at risk are shown" in insights
    assert len(e.c.get("/app/insights.csv").text.strip().splitlines()) == 7                  # the download is not cut
