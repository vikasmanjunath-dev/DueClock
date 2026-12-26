"""Data that must not be lost or invented: unreadable bills are not "paid", changed delivery dates are sent, a split batch survives a crash,
a wrong address does not throw data away, and a mistyped config is an error message."""
import json
from datetime import datetime, timezone

import httpx
import pytest

from dueclock.connector.cli import main as cli_main
from dueclock.connector.config import ConfigError, ConnectorConfig
from dueclock.connector.local_store import LocalStore
from dueclock.connector.service import ConnectorService, record_hash
from dueclock.connector.uploader import Uploader
from dueclock.core.tally_parse import ParseResult

T0 = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)
KEY = "dc_" + "y" * 40


def rec(n, **kw):
    return {"invoice_number": f"I{n}", "invoice_date": "2026-10-01", "buyer_name": "B", "amount": 100.0, "pending_amount": 100.0, "guid": f"g{n}", **kw}


class Tally:
    def __init__(self, records, errors=()):
        self.result = ParseResult(list(records), list(errors))

    def probe(self):
        return type("P", (), {"running": True, "product": "TallyPrime", "message": ""})()

    def fetch_bills(self, company):
        return self.result


class Up:
    def flush(self, now):
        return type("S", (), {"records_sent": 0, "retried": 0, "dead": 0, "notes": []})()


def service(tally, **kw):
    cfg = ConnectorConfig(cloud_url="http://testserver", api_key=KEY, state_path=":memory:", **kw).validate()
    return ConnectorService(cfg, LocalStore(":memory:"), tally, Up())


def test_bills_that_cannot_be_read_are_not_reported_as_paid():
    svc = service(Tally([rec(1), rec(2)]))
    svc.run_once(now=T0)
    svc.tally = Tally([rec(1)], ["bill 2: missing reference, party, date or amount"])
    r = svc.run_once(now=T0)
    assert (r.settled_reported, r.held_vanished, r.status) == (0, 1, "held"), r
    assert svc.store.snapshot("(open company)")["g2"]["pending"] == 100.0
    r = service_after = svc.run_once(now=T0, confirm_vanished=True)
    assert service_after.settled_reported == 1


@pytest.mark.parametrize("field,value", [("delivery_date", "2026-10-05"), ("buyer_email", "a@b.test"), ("amount_known", False)])
def test_a_change_the_cloud_uses_is_sent(field, value):
    assert record_hash(rec(1)) != record_hash(rec(1, **{field: value}))


def test_absent_optional_fields_keep_the_old_hash():
    assert record_hash(rec(1)) == record_hash(rec(1, delivery_date=None, buyer_email=None, amount_known=None))


def test_splitting_a_batch_is_one_transaction(tmp_path):
    s = LocalStore(str(tmp_path / "s.db"))
    bid = s.enqueue({"records": [rec(1), rec(2)]}, T0)
    with pytest.raises(TypeError):
        s.replace_batch(bid, [{"records": [rec(1)]}, {"records": [object()]}], T0)        # the second part cannot be written
    assert [b["id"] for b in s.due_batches(T0)] == [bid]


@pytest.mark.parametrize("code", [301, 307, 404, 405, 408])
def test_a_wrong_or_redirecting_address_keeps_the_batch(code):
    cfg = ConnectorConfig(cloud_url="http://testserver", api_key=KEY).validate()
    s = LocalStore(":memory:")
    s.enqueue({"records": [rec(1)]}, T0)
    out = Uploader(cfg, s, httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(code)))).flush(T0)
    assert (out.retried, out.dead) == (1, 0) and s.queue_stats()["pending"] == 1


def test_a_rejected_payload_is_still_dead_and_can_be_queued_again(tmp_path, capsys):
    path = str(tmp_path / "s.db")
    s = LocalStore(path)
    s.mark_dead(s.enqueue({"records": [rec(1)]}, T0), "HTTP 422")
    s.close()
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"cloud_url": "http://testserver", "api_key": KEY, "state_path": path}))
    assert cli_main(["requeue", "--config", str(cfg)]) == 0 and "1 batch" in capsys.readouterr().out
    assert LocalStore(path).queue_stats() == {"pending": 1, "sent": 0, "dead": 0, "pending_records": 1}


@pytest.mark.parametrize("extra", [{"companies": "Acme"}, {"tally_port": "9000"}, {"schedule_hour": "2"}, {"batch_size": None}, {"mass_settlement_ratio": "half"}])
def test_a_mistyped_setting_is_a_config_error(tmp_path, extra):
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"cloud_url": "http://testserver", "api_key": KEY, **extra}))
    with pytest.raises(ConfigError):
        ConnectorConfig.load(str(cfg))
