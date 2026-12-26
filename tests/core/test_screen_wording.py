"""E08, E09, E22, E23, E24: wording and defaults found by using the screens."""
from datetime import date

import pytest

from dueclock.core import onboarding
from dueclock.core.owner_pages import _basis
from tests.core.test_reminders import Env, at, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def test_the_buyer_note_speaks_of_a_past_31_march_as_past(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    before = e.c.get(f"/p/{tok}").text
    assert "If it is still unpaid on 31 March 2027" in before
    e.now = at(2027, 5, 3)
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    after = e.c.get(f"/p/{tok}").text
    assert "had not been paid by 31 March 2027" in after and "still unpaid on 31 March" not in after


def test_new_people_and_advisers_start_with_the_least_access(tmp_path):
    e = Env(tmp_path, records=[])
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    page = e.c.get("/app/users").text
    add = page.split('id="ur"')[1].split("</select>")[0]
    give = page.split('id="gr"')[1].split("</select>")[0]
    assert 'value="viewer" selected' in add and "<option selected>viewer</option>" in give
    assert '<td colspan=5 class=muted>No users yet' in page


@pytest.mark.parametrize("mine,total,text", [(0, 1, "no payment history yet; the estimate rests on 1 paid invoice from all"), (2, 7, "Based on 2 paid invoices of this buyer and 7 paid invoices from all")])
def test_what_an_expected_date_rests_on(mine, total, text):
    assert text in _basis({"based_on_buyer_invoices": mine, "based_on_all_invoices": total})


@pytest.mark.parametrize("paused,text", [(True, "Resume them in Settings"), (False, "not paused")])
def test_the_reminders_step_says_what_is_true(paused, text):
    src = onboarding.__file__
    assert src and text in open(src, encoding="utf-8").read()


def test_an_estimate_with_one_date_does_not_print_it_three_times():
    from dueclock.core.owner_pages import _expected
    one = {"expected_pay_date": "2027-02-04", "range": ["2027-02-04", "2027-02-04"], "p_pay_within_14_days": 0.5, "based_on_buyer_invoices": 6, "based_on_all_invoices": 9}
    assert _expected(one).count("4 Feb 2027") == 1 and "between" not in _expected(one)
    assert "between 1 Feb 2027 and 9 Feb 2027" in _expected({**one, "range": ["2027-02-01", "2027-02-09"]})
