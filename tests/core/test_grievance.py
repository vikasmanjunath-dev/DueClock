import re

from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM


def login(e):
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    return re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get("/app/settings").text).group(1)


def test_owner_sets_the_grievance_contact_shown_to_buyers(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    assert "support@dueclock.example" in e.c.get(f"/p/{tok}").text
    csrf = login(e)
    assert "Who buyers write to about their data" in e.c.get("/app/settings").text
    bad = e.c.post("/app/settings/grievance", content=f"csrf={csrf}&name=Asha&email=", headers=FORM)
    assert "err=grievance_bad" in bad.headers["location"]
    assert "err=grievance_bad" in e.c.post("/app/settings/grievance", content=f"csrf={csrf}&email=not-an-email", headers=FORM).headers["location"]
    ok = e.c.post("/app/settings/grievance", content=f"csrf={csrf}&name=Asha+Rao%2C+Accounts&email=privacy%40acme.example", headers=FORM)
    assert "msg=saved" in ok.headers["location"]
    page = e.c.get(f"/p/{tok}").text
    assert "Asha Rao, Accounts, privacy@acme.example" in page and "support@dueclock.example" not in page
    assert any(a["action"] == "settings.grievance" for a in e.store.audit_entries())
    e.c.post("/app/settings/grievance", content=f"csrf={csrf}&name=&email=", headers=FORM)
    assert "support@dueclock.example" in e.c.get(f"/p/{tok}").text                                        # empty returns to the default


def test_digest_to_chosen_team_members_once_a_day_after_eight(tmp_path):
    from datetime import datetime
    from dueclock.core import digest as DG
    from dueclock.core.channels import MockChannel
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    cp = e.app.state.control
    asha = cp.create_user(e.store.tid, "asha@acme.example", "Asha", "accountant", "Good-pass-12345")
    ravi = cp.create_user(e.store.tid, "ravi@acme.example", "Ravi", "viewer", "Good-pass-12345")
    people = [u for u in cp.list_users(e.store.tid)]
    mail, make = MockChannel(), e.app.state.digest
    morning = datetime(2027, 1, 11, 9, 0)
    assert DG.send_to_people(e.store, people, {"email": mail}, morning, make) == 0                       # nobody chosen
    csrf = login(e)
    assert "Daily digest to asha@acme.example" in e.c.get("/app/users").text
    assert e.c.post(f"/app/users/{asha}/digest", content=f"csrf={csrf}&on=yes", headers=FORM).status_code == 303
    assert e.c.post("/app/users/nope/digest", content=f"csrf={csrf}&on=yes", headers=FORM).status_code == 404
    assert DG.send_to_people(e.store, people, {"email": mail}, datetime(2027, 1, 11, 7, 0), make) == 0   # too early
    assert DG.send_to_people(e.store, people, {"email": mail}, morning, make) == 1
    assert [m["to"] for m in mail.sent] == ["asha@acme.example"]                                          # Ravi was not chosen
    assert DG.send_to_people(e.store, people, {"email": mail}, morning, make) == 0                        # once a day
    assert DG.send_to_people(e.store, people, {"email": mail}, datetime(2027, 1, 12, 9, 0), make) == 1
    e.c.post(f"/app/users/{asha}/digest", content=f"csrf={csrf}&on=no", headers=FORM)
    assert DG.send_to_people(e.store, people, {"email": mail}, datetime(2027, 1, 13, 9, 0), make) == 0
    assert any(a["action"] == "user.digest" for a in e.store.audit_entries()) and any(a["action"] == "digest.sent_person" for a in e.store.audit_entries())
