import pathlib
import re
from datetime import timedelta

import pytest

from dueclock.core.metrics import REGISTRY, Registry, aggregate, alert_rules_yaml, evaluate, publish
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM


@pytest.fixture(autouse=True)
def clean():
    REGISTRY.reset()
    yield
    REGISTRY.reset()


def n(name, **kw):
    return REGISTRY.counter_sum(name, **kw)


def test_refused_amounts_are_counted_by_source_only_for_amounts(tmp_path):
    e = Env(tmp_path)
    e.sync([rec(2, amount=1e20), rec(3, amount=-1), {**rec(4), "amount_known": "maybe"}, {**rec(5), "invoice_date": "junk"}])
    assert n("dueclock_refused_amounts_total", source="sync") == 2
    iid = e.invoices()["INV/1"]["id"]
    r = e.c.post(f"/v1/invoices/{iid}/adjustments", json={"kind": "CREDIT_NOTE", "amount": 1e20, "event_date": "2027-01-05"}, headers=e.h)
    assert r.status_code == 422 and n("dueclock_refused_amounts_total", source="api") == 1
    e.c.post("/v1/credits/import", json={"text": "date,narration,deposit\n05/01/2027,NEFT X,99999999999999999999\n"}, headers=e.h)
    assert n("dueclock_refused_amounts_total", source="bank") == 1


def test_downloads_are_counted(tmp_path):
    e = Env(tmp_path)
    assert e.c.get("/v1/export/all.zip", headers=e.h).status_code == 200
    assert e.c.get("/v1/audit/export?format=csv", headers=e.h).status_code == 200
    assert e.c.get("/v1/audit/export", headers=e.h).status_code == 200            # JSON is not a download
    assert n("dueclock_exports_total") == 2


def test_an_idle_session_counts_once_per_request_and_a_forged_cookie_never(tmp_path):
    e = Env(tmp_path)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    assert e.c.get("/app").status_code == 200 and n("dueclock_sessions_expired_total") == 0
    e.now += timedelta(hours=13)
    assert e.c.get("/app").status_code != 200 and n("dueclock_sessions_expired_total") == 1
    e.c.cookies.clear()
    e.c.get("/app", headers={"Cookie": "dc_session=forged.value"})
    assert n("dueclock_sessions_expired_total") == 1


def test_refused_spike_is_a_one_hour_window():
    def add(v):
        REGISTRY.inc("dueclock_refused_amounts_total", {"source": "api"}, v)

    fired = lambda t: "RefusedAmountSpike" in [a["name"] for a in evaluate(REGISTRY, t)]
    add(50)
    assert not fired(0)
    add(1)
    assert fired(60)
    assert not fired(3700)                       # the same total an hour later is no spike
    add(30)
    assert not fired(7400)                       # slow trickle
    add(51)
    assert fired(7460)


def test_alert_file_is_current():
    assert pathlib.Path("deploy/alerts.yml").read_text(encoding="utf-8") == alert_rules_yaml()


def test_hostile_amounts_on_owner_forms_are_refused_not_a_server_error(tmp_path):
    e = Env(tmp_path)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    iid = e.invoices()["INV/1"]["id"]
    e.c.post("/v1/credits/import", json={"text": "date,narration,deposit\n05/01/2027,NEFT X,500\n"}, headers=e.h)
    cid = e.c.get("/v1/credits", headers=e.h).json()["credits"][0]["id"]
    csrf = re.search(r'name="csrf" value="(\w+)"', e.c.get(f"/app/invoices/{iid}").text).group(1)
    bad = ("inf", "-inf", "nan", "1e400", "1e20", "abc", "")
    for value in bad:
        manual = e.c.post(f"/app/credits/{cid}/manual", content=f"csrf={csrf}&invoice_id={iid}&amount={value}", headers=FORM)
        adjust = e.c.post(f"/app/invoices/{iid}/adjustments", content=f"csrf={csrf}&kind=CREDIT_NOTE&date=2027-01-05&amount={value}", headers=FORM)
        assert manual.status_code < 500 and adjust.status_code < 500, value
    assert n("dueclock_refused_amounts_total", source="owner") == 2 * 5          # the five out-of-range values, on both forms
    assert e.invoices()["INV/1"]["outstanding"] == 100000


def test_refused_amounts_add_up_across_worker_processes(tmp_path):
    other = Registry()
    other.inc("dueclock_refused_amounts_total", {"source": "bank"}, 40)
    publish(other, str(tmp_path), "worker", 2, now=100)
    REGISTRY.inc("dueclock_refused_amounts_total", {"source": "api"}, 20)
    REGISTRY.inc("dueclock_sessions_expired_total")
    both = aggregate(REGISTRY, str(tmp_path), "web", 1, now=110)
    assert both.counter_sum("dueclock_refused_amounts_total") == 60
    assert "RefusedAmountSpike" in [a["name"] for a in evaluate(both, 110)]


def test_first_check_of_a_long_running_process_does_not_report_old_refusals():
    REGISTRY.inc("dueclock_refused_amounts_total", {"source": "api"}, 500)
    REGISTRY.started -= 7 * 86400
    names = lambda t: [a["name"] for a in evaluate(REGISTRY, t)]
    now = REGISTRY.started + 7 * 86400
    assert "RefusedAmountSpike" not in names(now)
    REGISTRY.inc("dueclock_refused_amounts_total", {"source": "api"}, 51)
    assert "RefusedAmountSpike" in names(now + 60)
