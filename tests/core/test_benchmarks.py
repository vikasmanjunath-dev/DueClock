import json
import math

import pytest

from dueclock.core import benchmarks as B
from tests.core.test_reminders import Env, rec

FORM = {"content-type": "application/x-www-form-urlencoded"}


def sample(group, dso=40.0, share=10.0, days=5.0):
    return {"group": group, "metrics": {"dso_days": dso, "overdue_share_pct": share, "avg_overdue_days": days}}


def test_aggregation_holds_back_small_groups_and_releases_only_quartiles():
    s = [sample("textiles", dso=30 + i) for i in range(10)] + [sample("food", dso=20 + i) for i in range(9)]
    a = B.aggregate(s)
    assert set(a["published"]) == {"textiles"} and a["held_back"] == [{"group": "food", "reason": "fewer than 10 businesses share in this group"}]
    t = a["published"]["textiles"]
    assert t["businesses"] == 10 and t["stats"]["dso_days"] == {"p25": 32.2, "median": 34.5, "p75": 36.8}
    blob = json.dumps(a)
    assert "food" in json.dumps(a["held_back"]) and '"businesses": 9' not in blob and "29" not in json.dumps(a["published"])        # the count of a held group is never released
    assert B.aggregate([sample("x")] * 9)["published"] == {} and B.aggregate([sample("x")] * 10, k=11)["published"] == {} and B.aggregate([])["published"] == {}


def test_missing_values_are_dropped_and_a_metric_needs_k_values():
    s = [{"group": "g", "metrics": {"dso_days": float("nan"), "overdue_share_pct": 10.0, "avg_overdue_days": 1.0}} for _ in range(10)]
    st = B.aggregate(s)["published"]["g"]["stats"]
    assert "dso_days" not in st and "overdue_share_pct" in st                                      # no DSO values at all: that measure is withheld, not invented
    s2 = s[:9] + [sample("g", dso=50)]
    assert "dso_days" not in B.aggregate(s2)["published"]["g"]["stats"]                          # one value is not enough to publish a measure about 10 businesses


def test_business_metrics_and_comparison_wording():
    v = lambda out, over: {"outstanding": out, "clock": {"overdue_days": over}}
    m = B.business_metrics([v(100.0, 10), v(300.0, 30), v(100.0, 0)], 42.0)
    assert m == {"dso_days": 42.0, "overdue_share_pct": 80.0, "avg_overdue_days": 25.0} and B.business_metrics([], 5.0) is None
    assert math.isnan(B.business_metrics([v(1.0, 0)], None)["dso_days"])
    grp = {"businesses": 12, "stats": {"dso_days": {"p25": 30.0, "median": 40.0, "p75": 50.0}}}
    pos = lambda x: B.compare({"dso_days": x, "overdue_share_pct": 1, "avg_overdue_days": 1}, grp)[0]["position"]
    assert pos(20) == "better than most" and pos(40) == "in the middle" and pos(60) == "worse than most" and B.compare(None, grp) == [] and B.compare(m, None) == []


def make_sector(tmp_path, n, pack="textiles", share=True):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-01")])
    cp = e.app.state.control
    keys = [e.h]
    for i in range(n - 1):
        tid, k = cp.create_tenant(f"Peer {i}")
        h = {"X-API-Key": k}
        e.c.put("/v1/supplier", json={"business_name": f"Peer {i}", "category": "MICRO", "activity": "MANUFACTURING"}, headers=h)
        e.c.post("/v1/connector/sync", json={"connector_version": "t", "records": [rec(1, buyer=f"SecretBuyer{i}", date_=f"2026-1{i % 2}-0{1 + i % 8}", amount=1000 * (i + 1))]}, headers=h)
        keys.append(h)
    for h in keys:
        e.c.put("/v1/supplier", json={"business_name": "X", "category": "MICRO", "activity": "MANUFACTURING"}, headers=h) if h is e.h else None
        e.c.put(f"/v1/packs/{pack}", headers=h)
        if share:
            e.c.put("/v1/benchmarks/sharing?enabled=true", headers=h)
    B._cache["data"] = None
    return e


def test_nothing_is_shown_below_k_and_everything_above_without_leaking(tmp_path):
    e = make_sector(tmp_path, 9)
    r = e.c.get("/v1/benchmarks", headers=e.h).json()
    assert r["group"] is None and r["comparison"] == [] and "Not enough businesses" in r["note"] and "SecretBuyer" not in json.dumps(r)
    tid, k = e.app.state.control.create_tenant("Tenth")                                              # the tenth sharing business arrives
    h = {"X-API-Key": k}
    e.c.put("/v1/supplier", json={"business_name": "Tenth", "category": "MICRO", "activity": "MANUFACTURING"}, headers=h)
    e.c.post("/v1/connector/sync", json={"connector_version": "t", "records": [rec(1, buyer="SecretBuyer9", date_="2026-11-05", amount=7000)]}, headers=h)
    e.c.put("/v1/packs/textiles", headers=h)
    e.c.put("/v1/benchmarks/sharing?enabled=true", headers=h)
    r = e.c.get("/v1/benchmarks", headers=e.h).json()
    assert r["group"] == {"businesses": 10} and {c["metric"] for c in r["comparison"]} >= {B.METRICS["overdue_share_pct"]}
    text = json.dumps(r)
    assert "SecretBuyer" not in text and "Peer" not in text and "Tenth" not in text and "X-API-Key" not in text


def test_only_sharing_businesses_count_and_stopping_removes_you(tmp_path):
    e = make_sector(tmp_path, 10)
    assert e.c.get("/v1/benchmarks", headers=e.h).json()["group"]["businesses"] == 10
    e.c.put("/v1/benchmarks/sharing?enabled=false", headers=e.h)
    r = e.c.get("/v1/benchmarks", headers=e.h).json()
    assert r["sharing"] is False and r["group"] is None and r["comparison"] == [] and "Turn on sharing" in r["note"]      # and you no longer see the group either
    e.c.put("/v1/benchmarks/sharing?enabled=true", headers=e.h)
    assert e.c.get("/v1/benchmarks", headers=e.h).json()["group"]["businesses"] == 10
    other = make_sector(tmp_path / "x", 10, pack="food", share=False)
    assert other.c.get("/v1/benchmarks", headers=other.h).json()["sharing"] is False
    assert any(a["action"] == "settings.benchmark_share" for a in e.store.audit_entries())


def test_owner_screen_shows_the_card_and_the_switch(tmp_path):
    e = make_sector(tmp_path, 10)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    page = e.c.get("/app/insights").text
    assert "How you compare with Textiles and garments" in page and "at least 10 businesses" in page and "Stop sharing" in page and "SecretBuyer" not in page
    import re
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)
    assert "msg=saved" in e.c.post("/app/settings/benchmarks", content=f"csrf={tok}&on=no", headers=FORM).headers["location"]
    assert "Share anonymously" in e.c.get("/app/insights").text


def test_band_and_stabilise_hide_a_single_join_or_leave():
    def fresh(n, med):
        return {"k": 10, "held_back": [], "published": {"g": {"businesses": n, "stats": {"dso_days": {"p25": med - 5, "median": med, "p75": med + 5}}}}}
    assert [B.band(n) for n in (10, 12, 14, 15, 29)] == [10, 10, 10, 15, 25] and B.band(3) == 10
    r1 = B.stabilise(fresh(12, 40.0), None, "2027-01")
    assert r1["groups"]["g"] == {"n": 12, "since": "2027-01", "stats": fresh(12, 40.0)["published"]["g"]["stats"]}
    r2 = B.stabilise(fresh(13, 47.0), r1, "2027-02")                       # one business joined: nothing visible changes
    assert r2["groups"]["g"]["stats"]["dso_days"]["median"] == 40.0 and r2["groups"]["g"]["n"] == 12
    r2b = B.stabilise(fresh(11, 47.0), r1, "2027-02")                      # one left: the same
    assert r2b["groups"]["g"]["stats"]["dso_days"]["median"] == 40.0
    r3 = B.stabilise(fresh(14, 47.0), r1, "2027-02")                       # two joined: the figures move, with no way to say which business did what
    assert r3["groups"]["g"]["stats"]["dso_days"]["median"] == 47.0 and r3["groups"]["g"]["since"] == "2027-02"
    r4 = B.stabilise(fresh(13, 47.0), r1, "2027-04")                       # held at most three months
    assert r4["groups"]["g"]["stats"]["dso_days"]["median"] == 47.0
    assert B.stabilise({"k": 10, "held_back": [], "published": {}}, r1, "2027-02")["groups"] == {}              # a group that falls below k disappears
    pub = B.public(r1)
    assert pub["published"]["g"]["businesses"] == 10 and '"n":' not in json.dumps(pub) and '"since"' not in json.dumps(pub)


def test_monthly_release_freezes_figures_for_the_month(tmp_path):
    class Ctl:
        def __init__(self): self.n = 10
        def list_tenants(self): return [{"id": str(i), "active": True} for i in range(self.n)]
        def context_by_id(self, i): return i
        def store_for(self, i): return type("S", (), {"get_setting": lambda self, k: "1" if k == "benchmark_share" else "g"})()
    c, path = Ctl(), str(tmp_path / "rel.json")
    metrics = lambda store: {"dso_days": 30.0, "overdue_share_pct": 20.0, "avg_overdue_days": 10.0}
    B._cache["data"] = None
    first = B.collect(c, metrics, now=1_800_000_000.0, state_path=path)
    assert first["published"]["g"]["businesses"] == 10
    c.n = 20
    B._cache["data"] = None
    assert B.collect(c, metrics, now=1_800_000_000.0 + 86400, state_path=path)["published"]["g"]["businesses"] == 10     # same month: frozen
    B._cache["data"] = None
    assert B.collect(c, metrics, now=1_800_000_000.0 + 40 * 86400, state_path=path)["published"]["g"]["businesses"] == 20  # next month: moved by 10
    assert B.release_mode({}) == "live" and B.release_mode({"DUECLOCK_ENV": "production"}) == "monthly" and B.release_mode({"DUECLOCK_ENV": "production", "DUECLOCK_BENCH_RELEASE": "live"}) == "live"
    B._cache["data"] = None
