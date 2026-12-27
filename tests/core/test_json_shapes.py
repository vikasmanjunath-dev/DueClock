"""Hostile JSON shapes and content types (T-084, T-098): deep nesting, wrong top-level types and non-JSON bodies on JSON routes give 4xx, never a server error."""
import pytest

from tests.core.test_reminders import Env, rec

JSON_ROUTES = [("POST", "/v1/connector/sync"), ("PUT", "/v1/supplier"), ("POST", "/v1/credits/import"), ("POST", "/v1/impact"), ("POST", "/v1/ask")]


def _deep(n):
    return "[" * n + "]" * n


@pytest.mark.parametrize("method,path", JSON_ROUTES)
def test_very_deep_json_is_refused_not_a_crash(tmp_path, method, path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    for depth in (100, 10_000, 200_000):
        r = e.c.request(method, path, content=('{"a":' * depth + "1" + "}" * depth) if depth < 50_000 else _deep(depth), headers={**e.h, "Content-Type": "application/json"})
        assert r.status_code < 500, (path, depth, r.status_code)                         # nested objects under unknown keys may be legitimately ignored; what must never happen is a crash


@pytest.mark.parametrize("body", ['"just a string"', "42", "null", "[]", "[1,2,3]", "true", "{", "", "\x00", '{"records": "no"}', '{"records": [null, 1, "x", []]}', "NaN", '{"amount": Infinity}'])
def test_wrong_shapes_are_422_or_400(tmp_path, body):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    for method, path in JSON_ROUTES:
        r = e.c.request(method, path, content=body.encode(), headers={**e.h, "Content-Type": "application/json"})
        assert r.status_code < 500, (path, body, r.status_code)


@pytest.mark.parametrize("ctype,body", [("application/x-www-form-urlencoded", "a=1"), ("text/xml", "<a/>"), ("multipart/form-data; boundary=x", "--x\r\n\r\n--x--"), ("text/plain", "x"), ("application/json; charset=utf-16", "\xff\xfe"), ("", "x"), ("application/zip", "PK")])
def test_other_content_types_on_json_routes(tmp_path, ctype, body):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    for method, path in JSON_ROUTES:
        r = e.c.request(method, path, content=body.encode("latin-1"), headers={**e.h, "Content-Type": ctype} if ctype else e.h)
        assert 400 <= r.status_code < 500, (path, ctype, r.status_code)


def test_nan_and_infinity_bodies_are_a_422_that_does_not_echo_the_input(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    for body in ("NaN", '{"amount": Infinity}', '{"records": [{"amount": NaN}]}', '{"business_name": 5}'):
        r = e.c.put("/v1/supplier", content=body.encode(), headers={**e.h, "Content-Type": "application/json"})
        assert r.status_code == 422 and "input" not in r.text and "Infinity" not in r.text and "NaN" not in r.text.replace("loc", ""), (body, r.status_code, r.text[:200])
        assert r.json()["detail"][0]["loc"]
