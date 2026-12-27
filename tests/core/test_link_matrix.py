"""Buyer-link forging matrix (T-093): every bad token looks the same to the caller (one 404 page), so nothing reveals whether a link ever existed."""
from tests.core.test_reminders import Env, rec


def _link(e, iid):
    return e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]


def test_all_kinds_of_bad_link_give_the_same_answer(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    other = Env(tmp_path / "other", records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    good = _link(e, iid)
    assert e.c.get(f"/p/{good}").status_code == 200
    head, _, sig = good.rpartition(".")
    foreign = _link(other, other.invoices()["INV/1"]["id"])
    variants = {
        "tampered signature": f"{head}.{sig[:-2]}AA", "tampered payload": f"{head[:-3]}AAA.{sig}", "truncated": good[:-10], "empty signature": f"{head}.",
        "no dot": good.replace(".", ""), "garbage": "not-a-token", "other server": foreign, "wrong version": good.replace("v1.", "v9.", 1), "very long": "A" * 5000,
        "unicode": "टोकन.sig", "percent encoded nul": good + "%00", "double dot": good + "..",
    }
    seen = {}
    for name, tok in variants.items():
        r = e.c.get(f"/p/{tok}")
        seen[name] = (r.status_code, r.text)
    assert {v[0] for v in seen.values()} == {404}, {k: v[0] for k, v in seen.items() if v[0] != 404}
    assert len({v[1] for v in seen.values()}) == 1, "bad links answer differently"                  # identical body: no oracle


def test_revoked_and_expired_links_look_like_unknown_ones(tmp_path):
    from datetime import timedelta
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    unknown = e.c.get("/p/not-a-token")
    good = _link(e, iid)
    assert e.c.get(f"/p/{good}").status_code == 200
    e.now += timedelta(days=400)                                                       # past every link lifetime
    expired = e.c.get(f"/p/{good}")
    assert expired.status_code == 404 and expired.text == unknown.text
    e.now -= timedelta(days=400)
    assert e.c.get(f"/p/{good}").status_code == 200
    assert e.store.revoke_links(iid) >= 1
    revoked = e.c.get(f"/p/{good}")
    assert revoked.status_code == 404 and revoked.text == unknown.text
