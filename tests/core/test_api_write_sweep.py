"""Hostile values in every API write body (T-174): never a 500."""
import re

from tests.core.test_reminders import Env

BAD = ["\x00", "\u202e\U0001F600", "\ud800", "x" * 100_000, "", -1, 1e400, 10**30, None, True, [], {}, [None], {"a": {}}, "0001-01-01", "9999-12-31"]
FIELDS = ("amount date days kind note url events records rows text format content_base64 filename name mobile email language source reason business_name category activity "
          "udyam_registration_date upi_vpa gstin as_of pay_on pay_amount invoice_id allocations paise label scope q limit agreed_days buyer contacts csv outcome on").split()


def test_no_api_write_answers_with_a_server_error(tmp_path):
    e = Env(tmp_path, api_rate_per_min=0)      # the limiter would answer 429 before any code ran
    inv = e.invoices()["INV/1"]
    ids = {"invoice_id": inv["id"], "buyer_id": inv["buyer_id"]}
    routes = sorted({(m, r.path) for r in e.app.routes for m in (getattr(r, "methods", None) or ()) if m in ("POST", "PUT", "PATCH", "DELETE") and r.path.startswith("/v1/")})
    assert len(routes) >= 20
    import json
    failed, seen = [], {}
    for method, path in routes:
        url = re.sub(r"\{(\w+)\}", lambda m: ids.get(m.group(1), "x"), path)
        bodies = [json.dumps({k: v for k in FIELDS}) for v in BAD] + [json.dumps({"records": [{k: v for k in ("guid", "invoice_number", "invoice_date", "buyer_name", "amount", "pending_amount")}]}) for v in BAD]
        for body in bodies + ["[]", "null", "1", "{", ""]:
            try:
                code = e.c.request(method, url, content=body, headers={**e.h, "Content-Type": "application/json"}).status_code
            except Exception as x:                                    # noqa: BLE001 - the test client re-raises server errors
                code = type(x).__name__
            seen[code] = seen.get(code, 0) + 1
            if not isinstance(code, int) or code >= 500 and code != 503:
                failed.append((method, path, body[:60], code))
    assert failed == []
    assert 429 not in seen and seen.get(422, 0) > 100 and seen.get(200, 0) > 0, seen
