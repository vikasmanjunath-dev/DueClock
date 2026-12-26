"""T-125: every webhook event is documented, the generated page is current, and real events carry only documented fields."""
import json
import pathlib

from dueclock.core import webhooks
from tests.core.test_reminders import Env, rec

ROOT = pathlib.Path(__file__).resolve().parents[2]
FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def test_the_generated_page_is_current():
    assert (ROOT / "docs" / "Webhook_Events.md").read_text(encoding="utf-8") == webhooks.catalogue_markdown(), "run python3 scripts/make_docs.py"


def test_real_events_carry_only_documented_fields(tmp_path):
    e = Env(tmp_path, records=[])
    assert e.c.post("/v1/webhook-endpoints", json={"url": "https://93.184.216.34/h", "events": ["*"]}, headers=e.h).status_code == 200
    e.sync([rec(7)])
    iid = e.invoices()["INV/7"]["id"]
    e.sync([rec(7, amount=60000)])
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    e.c.post(f"/p/{tok}/dispute", content="reason=Other&note=short", headers=FORM)
    e.c.post(f"/p/{tok}/received", content="date=2026-10-05", headers=FORM)
    e.c.post("/v1/webhook-endpoints/test", headers=e.h)
    e.sync([{**rec(7), "pending_amount": 0}])
    seen = {}
    for row in e.store.db.query("SELECT event_type, payload FROM webhook_outbox WHERE tenant_id = ?", (e.tid,)):
        seen.setdefault(row["event_type"], set()).update(json.loads(row["payload"]))
    assert {"invoice.created", "invoice.paid", "buyer.dispute"} <= set(seen), sorted(seen)
    for name, fields in seen.items():
        assert fields <= set(webhooks.CATALOGUE[name][1]), (name, fields)
