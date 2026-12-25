"""Query-string fuzz (T-079): every GET route is called with hostile query parameters (negative and huge numbers, NUL, repeated keys, bad enums, 5,000-character values). No server errors."""
import re

import pytest
from fastapi.routing import APIRoute

from tests.core.test_authorization_sweep import SKIP, _signed_in
from tests.core.test_reminders import Env, rec

VALUES = ["-1", "0", "99999999999999999999", "1e309", "nan", "a\x00b", "x" * 5000, "' OR 1=1 --", "2026-02-30", "../../x", "%00", "[]", "{}", "true", "💥", "", "1&limit=2", "-9223372036854775809"]
KEYS = ["limit", "offset", "page", "days", "weeks", "as_of", "date", "from", "to", "q", "status", "size", "lang", "kind", "sort", "include_paid", "format", "month", "fy", "tone", "id", "msg", "err"]


def test_no_get_route_gives_a_server_error_on_hostile_query_strings(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    _signed_in(e, "owner")
    bad, n = [], 0
    for r in e.app.routes:
        if not isinstance(r, APIRoute) or "GET" not in r.methods or r.path.startswith(SKIP) or r.path in ("/v1/metrics",):
            continue
        url = re.sub(r"\{(\w+)\}", lambda m: tok if m.group(1) == "token" else (iid if "invoice" in m.group(1) else "x"), r.path)
        for i, v in enumerate(VALUES):
            params = [(k, v) for k in KEYS[i % 5::5]] + [("limit", "3"), ("limit", v)]            # repeated keys too
            resp = e.c.get(url, params=params, headers=e.h if r.path.startswith("/v1") else {})
            n += 1
            if resp.status_code >= 500:
                bad.append((r.path, v[:20], resp.status_code))
                break
    assert n >= 800, n
    assert bad == [], bad[:6]
