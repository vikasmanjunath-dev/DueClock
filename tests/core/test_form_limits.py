"""E18: the browser refuses what the server would refuse, so a filled form is not lost to a round trip."""
from dueclock.core.passwords import MIN_LENGTH
from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def test_new_passwords_and_payment_dates_carry_the_server_limits(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    e.app.state.control.create_user(e.tid, "v@example.com", "V", "viewer", "correct-horse-9!")
    users = e.c.get("/app/users").text
    assert users.count(f'minlength="{MIN_LENGTH}"') == 2 and "{PASSWORD_MIN}" not in users
    invoice = e.c.get(f"/app/invoices/{e.invoices()['INV/1']['id']}").text
    assert f'name="date" max="{e.now.date().isoformat()}"' in invoice


def test_declining_a_data_request_takes_two_presses_and_a_reason(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    tok = e.c.post(f"/v1/invoices/{e.invoices()['INV/1']['id']}/link", headers=e.h).json()["url"].split("/p/")[1]
    assert e.c.post(f"/p/{tok}/privacy", content="kind=erasure", headers=FORM).status_code == 303
    page = e.c.get("/app/privacy").text
    assert '<details class="confirm"><summary>Decline request…</summary>' in page and 'name="outcome" required' in page
