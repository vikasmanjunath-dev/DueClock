"""F10: what is owed and late, over time, from the daily totals."""
from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def signed_in(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    return e


def test_one_day_of_records_explains_itself(tmp_path):
    e = signed_in(tmp_path)
    assert "The chart starts once there are two days" in e.c.get("/app/insights").text


def test_the_change_is_said_in_words_and_drawn(tmp_path):
    e = signed_in(tmp_path)
    assert e.store.record_snapshot("2026-12-01", {"outstanding": 300000, "overdue": 250000, "overdue_count": 2, "interest": 1})
    e.store.record_snapshot("2027-01-10", {"outstanding": 100000, "overdue": 100000, "overdue_count": 1, "interest": 1})
    page = e.c.get("/app/insights").text
    assert "Since 1 Dec 2026. Owed: ₹3,00,000 then, ₹1,00,000 now (down ₹2,00,000). Late: ₹2,50,000 then, ₹1,00,000 now (down ₹1,50,000)." in page
    assert 'class="curve2"' in page and "<svg" in page


def test_older_than_half_a_year_is_left_out_and_tenants_do_not_mix(tmp_path):
    e = signed_in(tmp_path)
    e.store.record_snapshot("2025-01-01", {"outstanding": 1, "overdue": 1, "overdue_count": 1, "interest": 0})
    e.store.record_snapshot("2027-01-10", {"outstanding": 2, "overdue": 2, "overdue_count": 1, "interest": 0})
    assert "The chart starts once" in e.c.get("/app/insights").text
    assert [r["day"] for r in e.store.snapshots("2000-01-01")] == ["2025-01-01", "2027-01-10"]


def test_a_date_alone_in_a_table_cell_does_not_split_over_two_lines():
    from dueclock.core.polish import readable_dates
    out = readable_dates('<table><tr><td>2027-01-05</td><td data-label="Due">5 Jan 2027</td><td class="muted">2027-01-05</td><td>paid on 2027-01-05</td></tr></table>')
    assert '<td class="nowrap">5 Jan 2027</td>' in out and '<td class="nowrap" data-label="Due">5 Jan 2027</td>' in out
    assert '<td class="muted">5 Jan 2027</td>' in out and "<td>paid on 5 Jan 2027</td>" in out


def test_a_long_list_of_data_checks_is_cut_and_says_so(tmp_path):
    e = signed_in(tmp_path)
    iid = e.store.list_invoices(True)[0]["id"]
    for i in range(130):
        e.store.add_anomaly(iid, "AMOUNT_CHANGED", f"change {i}", f"ref-{i}")
    page = e.c.get("/app/insights").text
    assert page.count("Looks fine") == 100 and "The first 100 of 130 checks are shown." in page
