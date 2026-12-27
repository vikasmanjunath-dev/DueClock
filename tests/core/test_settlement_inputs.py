"""B-097: the settlement what-if page refuses impossible numbers and dates with a message, the same way the API does."""
import pytest

from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    e = Env(tmp_path_factory.mktemp("s"), records=[rec(1)])
    iid = e.invoices()["INV/1"]["id"]
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    return lambda q: e.c.get(f"/app/invoices/{iid}/settlement?{q}")


@pytest.mark.parametrize("query", ["pay_on=9999-12-31", "pay_on=not-a-date", "pay_amount=inf", "pay_amount=nan", "pay_amount=1e300", "pay_amount=-5", "pay_amount=abc",
                                   "waive=nan", "waive=500", "discount=-1"])
def test_impossible_input_gets_the_form_back_with_a_message(page, query):
    r = page(query)
    assert r.status_code == 400 and "Please check the numbers" in r.text


@pytest.mark.parametrize("query", ["", "pay_amount=1,000&waive=10", "pay_on=2027-02-01&discount=2"])
def test_ordinary_input_is_worked_out(page, query):
    assert page(query).status_code == 200
