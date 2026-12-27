from tests.core.test_reminders import Env, rec


def test_etag_round_trip_and_change(tmp_path):
    e = Env(tmp_path)
    iid = e.invoices()["INV/1"]["id"]
    for url in ("/v1/invoices", f"/v1/invoices/{iid}"):
        first = e.c.get(url, headers=e.h)
        tag = first.headers["etag"]
        assert first.status_code == 200 and tag.startswith('W/"') and e.c.get(url, headers=e.h).headers["etag"] == tag
        for sent in (tag, tag[2:], f'"x", {tag}', "*"):
            again = e.c.get(url, headers={**e.h, "If-None-Match": sent})
            assert again.status_code == 304 and again.content == b"" and again.headers["etag"] == tag and again.headers["x-request-id"]
        e.sync([rec(1, pending=500 if "?" not in url and url.endswith("invoices") else 400)])
        changed = e.c.get(url, headers={**e.h, "If-None-Match": tag})
        assert changed.status_code == 200 and changed.headers["etag"] != tag and changed.json()


def test_etag_never_answers_without_a_key_and_not_elsewhere(tmp_path):
    e = Env(tmp_path)
    assert e.c.get("/v1/invoices", headers={"If-None-Match": "*"}).status_code == 401
    assert e.c.get("/v1/invoices/nope", headers={**e.h, "If-None-Match": "*"}).status_code == 404
    assert "etag" not in e.c.get("/v1/worklist", headers=e.h).headers
    big = e.c.get("/v1/invoices", headers={**e.h, "Accept-Encoding": "gzip"})
    assert big.json()["invoices"] and big.headers["etag"]


def test_etag_with_a_read_only_key_and_under_the_rate_limit(tmp_path):
    e = Env(tmp_path, api_rate_per_min=4, optin=False)                        # setup uses two calls
    reader = {"X-API-Key": e.app.state.control.create_key(e.tid, "reports", "read")[1]}
    tag = e.c.get("/v1/invoices", headers=reader).headers["etag"]
    codes = [e.c.get("/v1/invoices", headers={**reader, "If-None-Match": tag}).status_code for _ in range(5)]
    assert codes[0] == 304 and codes[-1] == 429                               # a 304 costs a request like any other; a refused one is never turned into a 304
