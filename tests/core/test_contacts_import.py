import re

from dueclock.core import contacts_import as CI
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM

CSV = """Party Name,Mobile No,E-mail
Zenith Tooling Systems Pvt Ltd,+91 98450 12345,Accounts@Zenith.example
orbit  parts,98450 00001,
Nobody Ltd,9845000002,x@y.example
Orbit Bad,12345,
Zenith Tooling Systems Pvt Ltd,not-a-number,
,9845000003,
"""


def env_with_buyers(tmp_path):
    e = Env(tmp_path, records=[rec(1, buyer="Zenith Tooling Systems Pvt Ltd", date_="2026-12-01"), rec(2, buyer="Orbit Parts", date_="2026-12-02"),
                               {**rec(3, buyer="Orbit Bad", date_="2026-12-03"), "buyer_mobile": "9845099999"}])
    for name in ("Zenith Tooling Systems Pvt Ltd", "Orbit Parts"):                                          # the test harness gives every buyer a mobile: start these two without
        e.store.db.execute("UPDATE buyers SET mobile = NULL, email = NULL WHERE tenant_id = ? AND name = ?", (e.store.tid, name))
    return e


def test_plan_matches_names_validates_and_never_guesses(tmp_path):
    e = env_with_buyers(tmp_path)
    p = CI.plan(CSV, e.store.list_buyer_contacts())
    st = {r["name"] or "(blank)": r["status"] for r in p["rows"]}
    assert [r["status"] for r in p["rows"]] == ["update", "update", "unmatched", "invalid", "invalid", "invalid"], p["counts"]
    assert p["rows"][0]["changes"] == {"mobile": "919845012345", "email": "accounts@zenith.example"} and p["rows"][1]["changes"] == {"mobile": "919845000001"}
    assert CI.plan("", [])["error"] and "buyer column" in CI.plan("Foo,Bar\n1,2\n", [])["error"]
    two = [{"id": "a", "name": "Same", "name_key": "same", "mobile": None, "email": None}, {"id": "b", "name": "Same", "name_key": "same", "mobile": None, "email": None}]
    assert CI.plan("Name,Mobile\nSame,9845000004\n", two)["rows"][0]["status"] == "ambiguous"              # same name, different buyers: skipped
    existing = [{"id": "a", "name": "Zed", "name_key": "zed", "mobile": "919845000005", "email": None}]
    r = CI.plan("Name,Mobile\nZed,9845000006\nZed,9845000005\n", existing)["rows"]
    assert [x["status"] for x in r] == ["conflict", "same"] and "overwrite" in r[0]["reason"]
    assert CI.plan("Name,Mobile\nZed,9845000006\n", existing, overwrite=True)["rows"][0]["changes"] == {"mobile": "919845000006"}


def test_api_previews_by_default_applies_on_request_and_never_gives_consent(tmp_path):
    e = env_with_buyers(tmp_path)
    r = e.c.post("/v1/buyers/contacts/import", json={"text": CSV}, headers=e.h).json()
    assert r["applied"] is False and r["updated"] == 0 and r["counts"] == {"update": 2, "unmatched": 1, "invalid": 3}
    zen = lambda: next(b for b in e.store.list_buyer_contacts() if b["name"].startswith("Zenith"))
    assert zen()["mobile"] != "919845012345"                                                                   # preview changed nothing
    bid = e.store.get_invoice(e.invoices()["INV/1"]["id"])["buyer_id"]
    e.store.db.execute("UPDATE buyers SET opt_in_at = NULL WHERE tenant_id = ? AND id = ?", (e.store.tid, bid))     # the harness opts everyone in; this buyer has not consented
    r = e.c.post("/v1/buyers/contacts/import", json={"text": CSV, "apply": True}, headers=e.h).json()
    assert r["updated"] == 2 and zen()["mobile"] == "919845012345" and zen()["email"] == "accounts@zenith.example"
    assert any(a["action"] == "contacts.import" for a in e.store.audit_entries())
    assert not e.store.get_buyer(bid)["opt_in_at"]                                                             # a number is not consent
    again = e.c.post("/v1/buyers/contacts/import", json={"text": "Name,Mobile\nOrbit Bad,9845077777\n", "apply": True}, headers=e.h).json()
    assert again["updated"] == 0 and again["counts"] == {"conflict": 1}                                        # Orbit Bad already has a mobile: kept
    forced = e.c.post("/v1/buyers/contacts/import", json={"text": "Name,Mobile\nOrbit Bad,9845077777\n", "apply": True, "overwrite": True}, headers=e.h).json()
    assert forced["updated"] == 1
    assert e.c.post("/v1/buyers/contacts/import", json={"text": "nonsense"}, headers=e.h).status_code == 422


def test_owner_page_previews_then_applies_and_is_not_open_to_viewers(tmp_path):
    e = env_with_buyers(tmp_path)
    cp, tid = e.app.state.control, e.app.state.control.authenticate(e.h["X-API-Key"]).tenant_id
    cp.create_user(tid, "view@acme.example", "Viv", "viewer", "Sturdy-pass-2027")
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    page = e.c.get("/app/contacts").text
    csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)
    assert "Buyer contacts" in page and "Paste a CSV" in e.c.get("/app/settings").text
    from urllib.parse import quote
    body = lambda action: f"csrf={csrf}&action={action}&text={quote(CSV)}"
    prev = e.c.post("/app/contacts", content=body("preview"), headers=FORM).text
    assert "2 update" in prev and "Applied" not in prev and "no buyer with this name" in prev
    assert next(b for b in e.store.list_buyer_contacts() if b["name"].startswith("Zenith"))["mobile"] != "919845012345"
    done = e.c.post("/app/contacts", content=body("apply"), headers=FORM).text
    assert "Applied: 2 buyer(s) updated" in done
    assert next(b for b in e.store.list_buyer_contacts() if b["name"].startswith("Zenith"))["mobile"] == "919845012345"
    e.c.cookies.clear()
    e.c.post("/app/login", content="email=view%40acme.example&password=Sturdy-pass-2027", headers=FORM)
    assert e.c.post("/app/contacts", content="csrf=x&action=apply&text=a", headers=FORM).status_code == 403
