"""Cursor tampering, cross-tenant replay and limits, dead buyer links, secrets in exports (T-173, T-178, T-179, T-181, T-183, T-185)."""
import base64
import io
import logging
import zipfile
from datetime import timedelta

import pytest

from tests.core.test_reminders import Env, rec


def second_tenant(e):
    tid, key = e.app.state.control.create_tenant("Other")
    return tid, {"X-API-Key": key}


def test_tampered_cursors_are_422_never_500(tmp_path):
    e = Env(tmp_path, records=[rec(i) for i in range(1, 4)])
    good = e.c.get("/v1/invoices?limit=1", headers=e.h).json()["next_cursor"]
    junk = [good[:-3], good + "x", "!!!", base64.urlsafe_b64encode(b"[1]").decode(), base64.urlsafe_b64encode(b'{"a":1}').decode(), base64.urlsafe_b64encode(b"\xff\xfe").decode()]
    for url in ("/v1/invoices", "/v1/credits"):
        for cursor in junk:
            assert e.c.get(url, params={"limit": 1, "cursor": cursor}, headers=e.h).status_code == 422, (url, cursor, cursor == good)


def test_an_idempotency_key_never_replays_another_tenants_answer(tmp_path):
    e = Env(tmp_path)
    _, other = second_tenant(e)
    body = {"connector_version": "0.1", "records": [rec(7)]}
    mine = e.c.post("/v1/connector/sync", json=body, headers={**e.h, "Idempotency-Key": "same"})
    theirs = e.c.post("/v1/connector/sync", json=body, headers={**other, "Idempotency-Key": "same"})
    assert mine.status_code == theirs.status_code == 200 and theirs.json()["inserted"] == 1 and mine.json()["sync_id"] != theirs.json()["sync_id"]


def test_one_tenants_rate_limit_does_not_spend_anothers(tmp_path):
    e = Env(tmp_path, api_rate_per_min=3, optin=False)          # setup spends two of e's calls
    _, other = second_tenant(e)
    assert [e.c.get("/v1/invoices", headers=e.h).status_code for _ in range(2)] == [200, 429]
    assert e.c.get("/v1/invoices", headers=other).status_code == 200


def link_token(e):
    iid = e.invoices()["INV/1"]["id"]
    return e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].rsplit("/p/", 1)[1]


@pytest.mark.parametrize("kill", ["expired", "revoked"])
def test_a_dead_link_opens_and_changes_nothing(tmp_path, kill):
    e = Env(tmp_path)
    token = link_token(e)
    assert e.c.get(f"/p/{token}/statement.csv").status_code == 200           # positive control
    if kill == "expired":
        e.now += timedelta(days=400)
    else:
        assert e.store.revoke_links(e.invoices()["INV/1"]["id"]) >= 1
    for path in ("", "/statement", "/statement.csv", "/terms", "/privacy"):
        r = e.c.get(f"/p/{token}{path}")
        assert r.status_code >= 400 and "INV/1" not in r.text and "Zenith" not in r.text, path
    before = len(e.store.db.query("SELECT id FROM audit_log WHERE tenant_id = ?", (e.tid,)))
    for path in ("/received", "/recon", "/promise", "/dispute", "/terms", "/terms/code", "/privacy"):
        r = e.c.post(f"/p/{token}{path}", content="date=2027-01-05&reason=x&kind=access", headers={"Content-Type": "application/x-www-form-urlencoded"})
        assert r.status_code >= 400, path
    assert e.c.post(f"/p/{token}/dispute/file", files={"file": ("a.txt", b"x", "text/plain")}).status_code >= 400
    assert len(e.store.db.query("SELECT id FROM audit_log WHERE tenant_id = ?", (e.tid,))) == before


def test_exports_logs_and_reads_hold_no_secrets(tmp_path, caplog):
    e = Env(tmp_path)
    with caplog.at_level(logging.DEBUG):
        made = e.c.post("/v1/webhook-endpoints", json={"url": "https://93.184.216.34/hook", "events": []}, headers=e.h).json()
        secret = made["secret"]
        reads = e.c.get("/v1/webhook-endpoints", headers=e.h).text
        z = zipfile.ZipFile(io.BytesIO(e.c.get("/v1/export/all.zip", headers=e.h).content))
    everything = reads + caplog.text + "".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())
    assert len(secret) > 16 and secret not in everything and e.h["X-API-Key"] not in everything and "scrypt$" not in everything


def test_the_public_post_map_stays_bounded_when_every_address_is_active(tmp_path):
    e = Env(tmp_path)
    seen = e.app.state.public_posts
    now = e.now.timestamp()
    seen.update({f"10.{i // 65536}.{i // 256 % 256}.{i % 256}": [now - 60 + i / 1000] for i in range(10001)})
    e.c.post("/p/nope/dispute", content="reason=x", headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert len(seen) == 8002 and "testclient" in seen and "10.0.0.0" not in seen                 # newest kept, stalest gone
