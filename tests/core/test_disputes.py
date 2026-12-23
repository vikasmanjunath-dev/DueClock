import re
from datetime import datetime, timedelta, timezone

import pytest

from dueclock.core import disputes as DP
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM


def ev(kind, at, **p):
    return {"kind": kind, "at": at, "payload": p}


def test_age_level_and_reopen_logic():
    now = datetime(2027, 2, 1, tzinfo=timezone.utc)
    assert DP.age_days([], now) is None and DP.level(None) == ""
    e = [ev("dispute", "2027-01-20T10:00:00+00:00")]
    assert DP.age_days(e, now) == 11 and DP.level(11) == "amber" and DP.level(3) == "new" and DP.level(21) == "red"
    closed = e + [ev("dispute_resolved", "2027-01-25T10:00:00+00:00", outcome="paid")]
    assert DP.age_days(closed, now) is None                                                              # resolved: no timer
    again = closed + [ev("dispute", "2027-01-30T10:00:00+00:00")]
    assert DP.age_days(again, now) == 1                                                                  # a new dispute starts a new clock
    assert DP.summary([closed, [ev("dispute_resolved", "x")]]) == {"paid": 1, "unrecorded": 1}


def test_outcome_validation_and_labels():
    assert DP.resolution_payload(None, "ignored") == {} and DP.resolution_payload("paid", "x" * 999)["note"] == "x" * 300
    with pytest.raises(ValueError):
        DP.resolution_payload("whatever", "")
    assert DP.label({"outcome": "credit_note", "note": "CN-7"}) == "Dispute marked resolved: Settled by a credit note (CN-7)" and DP.label({}) == "Dispute marked resolved"


def disputed(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01"), rec(2, date_="2026-11-02", buyer="Orbit")])
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    assert e.c.post(f"/p/{tok}/dispute", content="reason=Wrong+amount", headers=FORM).status_code == 303
    return e, iid


def test_timer_shows_in_worklist_digest_and_invoice_page_and_outcome_is_recorded(tmp_path):
    e, iid = disputed(tmp_path)
    assert "Resolve the dispute: reminders are on hold" in str(e.c.get("/v1/worklist", headers=e.h).json())                 # day 0: no age shown
    e.now += timedelta(days=9)
    items = e.c.get("/v1/worklist", headers=e.h).json()["items"]
    assert "open 9 days" in str(items) and "dispute(s) open for a week or more" in e.app.state.digest(e.store, e.now.date())["text"]
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    page = e.c.get(f"/app/invoices/{iid}").text
    assert "9 days ago" in page and "How did it end?" in page and "Settled by a credit note" in page
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)
    r = e.c.post(f"/app/invoices/{iid}/dispute/resolve", content=f"csrf={tok}&outcome=credit_note&note=CN-7", headers=FORM, follow_redirects=False)
    assert "msg=resolved" in r.headers["location"]
    ev_ = [x for x in e.store.events_for_invoice(iid) if x["kind"] == "dispute_resolved"][0]
    assert ev_["payload"] == {"outcome": "credit_note", "note": "CN-7"}
    assert "Dispute marked resolved: Settled by a credit note (CN-7)" in e.c.get(f"/app/invoices/{iid}").text
    assert any(a["action"] == "dispute.resolve" and "credit_note" in a["detail"] for a in e.store.audit_entries())
    assert "dispute(s) open" not in e.app.state.digest(e.store, e.now.date())["text"]


def test_api_outcome_optional_and_validated_and_bad_form_outcome_is_refused(tmp_path):
    e, iid = disputed(tmp_path)
    assert e.c.put(f"/v1/invoices/{iid}/dispute", json={"resolved": True, "outcome": "nonsense"}, headers=e.h).status_code == 422
    assert e.store.get_invoice(iid)["status"] == "DISPUTED"
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get(f"/app/invoices/{iid}").text).group(1)
    assert "err=invalid" in e.c.post(f"/app/invoices/{iid}/dispute/resolve", content=f"csrf={tok}&outcome=zzz", headers=FORM).headers["location"] and e.store.get_invoice(iid)["status"] == "DISPUTED"
    assert e.c.put(f"/v1/invoices/{iid}/dispute", json={"resolved": True, "outcome": "withdrawn", "note": "called us"}, headers=e.h).json() == {"resolved": True}
    assert DP.summary([e.store.events_for_invoice(iid)]) == {"withdrawn": 1}


def test_stats_pairs_openings_with_closings():
    now = datetime(2027, 2, 1, tzinfo=timezone.utc)
    evs = [{"invoice_id": "a", **ev("dispute", "2027-01-01T10:00:00+00:00", reason="Wrong amount")},
           {"invoice_id": "a", **ev("dispute_resolved", "2027-01-05T10:00:00+00:00", outcome="paid")},
           {"invoice_id": "a", **ev("dispute", "2027-01-10T10:00:00+00:00", reason="Quality issue")},
           {"invoice_id": "b", **ev("dispute", "2027-01-02T10:00:00+00:00", reason="Wrong amount")},
           {"invoice_id": "b", **ev("dispute", "2027-01-03T10:00:00+00:00", reason="Other")},          # a second click while open is not a new dispute
           {"invoice_id": "b", **ev("dispute_resolved", "2027-01-12T10:00:00+00:00")},
           {"invoice_id": "c", **ev("dispute_resolved", "2027-01-12T10:00:00+00:00", outcome="paid")}]  # a close with no opening is ignored
    s = DP.stats(evs, now)
    assert s == {"raised": 3, "resolved": 2, "open": 1, "open_oldest_days": 21, "median_days_to_resolve": 7.0,
                 "by_outcome": {"paid": 1, "unrecorded": 1}, "by_reason": {"Wrong amount": 2, "Quality issue": 1}}
    assert DP.stats([], now)["median_days_to_resolve"] is None


def test_buyer_sees_dispute_status_and_closure_and_owner_sees_statistics(tmp_path):
    e, iid = disputed(tmp_path)
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    assert "You raised this on" in e.c.get(f"/p/{tok}").text and "Wrong amount" in e.c.get(f"/p/{tok}").text
    assert e.c.get("/v1/disputes/summary", headers=e.h).json()["open"] == 1
    assert e.c.put(f"/v1/invoices/{iid}/dispute", json={"resolved": True, "outcome": "paid"}, headers=e.h).status_code == 200
    page = e.c.get(f"/p/{tok}").text
    assert "closed by the supplier" in page and "You raised this on" not in page
    s = e.c.get("/v1/disputes/summary", headers=e.h).json()
    assert s["raised"] == 1 and s["resolved"] == 1 and s["by_outcome"] == {"paid": 1} and s["open"] == 0


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50


def test_buyer_adds_files_to_an_open_dispute_only_safe_small_few(tmp_path):
    e, iid = disputed(tmp_path)
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    url = f"/p/{tok}/dispute/file"
    assert 'enctype="multipart/form-data"' in e.c.get(f"/p/{tok}").text
    r = e.c.post(url, files={"file": ("damaged goods.png", PNG, "image/png")}, data={"note": "box was crushed"}, follow_redirects=False)
    assert r.status_code == 303 and "done=dispute_file" in r.headers["location"]
    assert "Thank you. The supplier will see your file." in e.c.get(r.headers["location"]).text
    files = e.c.get(f"/v1/invoices/{iid}/evidence", headers=e.h).json()
    files = files["evidence"]
    assert len(files) == 1 and files[0]["kind"] == "BUYER" and files[0]["note"] == "box was crushed"
    for name, data in (("run.exe", b"MZ" + b"0" * 20), ("fake.png", b"not a png"), ("sheet.xlsx", b"PK" + b"0" * 20), ("big.pdf", b"%PDF" + b"0" * (2 * 1024 * 1024 + 10)), ("empty.txt", b"")):
        assert e.c.post(url, files={"file": (name, data, "application/octet-stream")}).status_code == 400, name
    assert e.c.post(url, files={"file": ("b.png", PNG + b"1", "image/png")}).status_code == 303
    e.c.post(url, files={"file": ("c.png", PNG + b"2", "image/png")})
    assert e.c.post(url, files={"file": ("d.png", PNG + b"3", "image/png")}).status_code == 400            # a fourth file is refused
    assert len([x for x in e.store.list_evidence(iid) if x["kind"] == "BUYER"]) == 3
    assert e.c.put(f"/v1/invoices/{iid}/dispute", json={"resolved": True, "outcome": "paid"}, headers=e.h).status_code == 200
    r = e.c.post(url, files={"file": ("e.png", PNG + b"4", "image/png")}, follow_redirects=False)
    assert r.status_code == 303 and len(e.store.list_evidence(iid)) == 3                                  # closed dispute: nothing stored


def test_buyer_file_needs_a_valid_link(tmp_path):
    e, iid = disputed(tmp_path)
    assert e.c.post("/p/nonsense/dispute/file", files={"file": ("a.png", PNG, "image/png")}).status_code == 404


def test_buyer_file_upload_without_a_declared_size_is_refused(tmp_path):
    e, iid = disputed(tmp_path)
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    boundary = "xBOUNDARYx"
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n').encode() + PNG + f"\r\n--{boundary}--\r\n".encode()
    r = e.c.post(f"/p/{tok}/dispute/file", content=iter([body[:40], body[40:]]), headers={"content-type": f"multipart/form-data; boundary={boundary}"})     # chunked: no Content-Length
    assert r.status_code == 411 and not [x for x in e.store.list_evidence(iid) if x["kind"] == "BUYER"]
    r = e.c.post(f"/p/{tok}/dispute/file", content=body, headers={"content-type": f"multipart/form-data; boundary={boundary}"})
    assert r.status_code == 303                                                                                                                                   # the same body with a length is fine


def test_oversized_and_undeclared_bodies_are_refused_before_reading(tmp_path):
    e, iid = disputed(tmp_path)
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    big = b"a=" + b"x" * (3 * 1024 * 1024 + 10)
    assert e.c.post(f"/p/{tok}/promise", content=big, headers=FORM).status_code == 413
    assert e.c.post(f"/p/{tok}/promise", content=iter([b"date=2027-01-20"]), headers=FORM).status_code == 411
    assert e.c.post(f"/p/{tok}/promise", content=b"date=2027-01-20", headers=FORM).status_code == 303                       # ordinary forms are untouched
    assert e.c.post("/app/login", content=b"key=" + b"x" * (13 * 1024 * 1024), headers=FORM).status_code == 413


def test_worklist_says_when_the_buyer_added_files_to_a_dispute(tmp_path):
    e, iid = disputed(tmp_path)
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    assert "added" not in str(e.c.get("/v1/worklist", headers=e.h).json()["items"])
    e.c.post(f"/p/{tok}/dispute/file", files={"file": ("p.png", PNG, "image/png")})
    e.c.post(f"/p/{tok}/dispute/file", files={"file": ("q.png", PNG + b"1", "image/png")})
    assert "the buyer added 2 file(s): read them" in str(e.c.get("/v1/worklist", headers=e.h).json()["items"])


def test_the_api_refuses_oversized_and_undeclared_size_bodies_too(tmp_path):
    e, iid = disputed(tmp_path)
    big = b'{"connector_version":"t","records":[],"pad":"' + b"x" * (26 * 1024 * 1024) + b'"}'
    r = e.c.post("/v1/connector/sync", content=big, headers={**e.h, "content-type": "application/json"})
    assert r.status_code == 413
    r = e.c.post("/v1/connector/sync", content=iter([b'{"connector_version":"t","records":[]}']), headers={**e.h, "content-type": "application/json"})
    assert r.status_code == 411                                                                                 # a streamed body without a declared size
    ok = e.c.post("/v1/connector/sync", json={"connector_version": "t", "records": []}, headers=e.h)
    assert ok.status_code == 200                                                                                # ordinary syncs are untouched


def test_provider_callbacks_may_stream_but_their_declared_size_is_still_capped(tmp_path):
    e, iid = disputed(tmp_path)
    streamed = e.c.post("/v1/webhooks/sms", content=iter([b"{}"]), headers={"content-type": "application/json"})
    assert streamed.status_code != 411                                                                          # reaches the handler (which then checks its own signature)
    huge = e.c.post("/v1/webhooks/sms", content=b"x" * (26 * 1024 * 1024), headers={"content-type": "application/json"})
    assert huge.status_code == 413
