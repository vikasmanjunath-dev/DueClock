"""Schema-driven fuzz (T-076): a hostile body is built from the OpenAPI schema of every /v1 route that takes JSON (NUL, 10,000-character, Unicode and extreme-number values in every
field). No route may answer with a server error. Run on PostgreSQL too: it rejects things SQLite accepts."""
import re

import pytest

from tests.core.test_reminders import Env, rec

STRINGS = ["a\x00b", "x" * 10_000, "नमस्ते ಕನ್ನಡ \u202e\U0001f600", "'; DROP TABLE invoices;--", "2026-02-30", "../../etc/passwd", ""]
NUMBERS = [0, -1, 2**63, 1e308, 10**25, 0.1]


def _resolve(schema, spec, depth=0):
    if "$ref" in schema:
        return _resolve(spec["components"]["schemas"][schema["$ref"].split("/")[-1]], spec, depth + 1)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            opts = [o for o in schema[key] if o.get("type") != "null"] or schema[key]
            return _resolve(opts[0], spec, depth + 1)
    return schema


def _build(schema, spec, s, n, depth=0):
    sc = _resolve(schema, spec)
    t = sc.get("type")
    if depth > 4:
        return None
    if t == "object" or "properties" in sc:
        return {k: _build(v, spec, s, n, depth + 1) for k, v in (sc.get("properties") or {}).items()}
    if t == "array":
        return [_build(sc.get("items", {}), spec, s, n, depth + 1)]
    if t == "string":
        return s
    if t in ("integer", "number"):
        return n
    if t == "boolean":
        return True
    return s


def _routes(app):
    spec = app.openapi()
    out = []
    for path, ops in spec["paths"].items():
        if not path.startswith("/v1"):
            continue
        for method, op in ops.items():
            body = (op.get("requestBody") or {}).get("content", {}).get("application/json")
            if method in ("post", "put", "patch") and body:
                out.append((method.upper(), path, body["schema"]))
    return spec, out


@pytest.mark.parametrize("variant", range(3))
def test_no_json_route_gives_a_server_error_on_hostile_schema_built_bodies(tmp_path, variant):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    spec, routes = _routes(e.app)
    assert len(routes) >= 15, len(routes)
    bad = []
    for method, path, schema in routes:
        url = re.sub(r"\{(\w+)\}", lambda m: iid if "invoice" in m.group(1) else "nope", path)
        for k in range(3):
            body = _build(schema, spec, STRINGS[(variant * 3 + k) % len(STRINGS)], NUMBERS[(variant * 2 + k) % len(NUMBERS)])
            r = e.c.request(method, url, json=body, headers=e.h)
            if r.status_code >= 500:
                bad.append((method, path, r.status_code, str(body)[:60]))
                break
    assert bad == [], bad
