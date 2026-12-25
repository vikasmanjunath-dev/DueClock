import pathlib
from datetime import timedelta

import pytest

from dueclock.core.metrics import REGISTRY, alert_rules_yaml, evaluate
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
