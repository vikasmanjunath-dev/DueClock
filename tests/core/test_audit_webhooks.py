"""Webhook targets: internal ranges are refused (including carrier-grade NAT and addresses hidden inside IPv6), a malformed URL is a reason rather than a crash,
and a passing DNS failure is retried instead of losing the event."""
from datetime import datetime, timezone

import pytest

from dueclock.core import webhooks as W


@pytest.mark.parametrize("addr", ["100.64.0.1", "100.100.100.200", "::ffff:127.0.0.1", "64:ff9b::a9fe:a9fe", "2002:7f00:1::", "169.254.169.254", "10.1.2.3", "224.0.0.1"])
def test_internal_addresses_are_refused(addr):
    assert W.validate_url("https://hook.example/x", lambda h: [addr]) == "the URL points at a private or internal address"


@pytest.mark.parametrize("addr", ["8.8.8.8", "2606:4700::1111", "64:ff9b::808:808"])
def test_public_addresses_are_accepted(addr):
    assert W.validate_url("https://hook.example/x", lambda h: [addr]) == ""


@pytest.mark.parametrize("url", ["https://[abc", "https://" + "a" * 70 + ".com/x", "https://hook.example:notaport/x", "https://hook.example:99999/x"])
def test_a_malformed_url_is_a_reason_not_an_exception(url):
    assert W.validate_url(url, W._resolve) != ""


class Outbox:
    def __init__(self):
        self.finished = []

    def due_webhooks(self, now, limit):
        return [{"id": "d1", "endpoint_id": "e1", "attempts": 0, "event_id": "v1", "event_type": "webhook.test", "created_at": now, "payload": "{}"}]

    def get_webhook_endpoint(self, _):
        return {"id": "e1", "url": "https://hook.example/x", "active": 1, "secret": "s"}

    def claim_webhook(self, row, until):
        return True

    def finish_webhook(self, *a):
        self.finished.append(a)

    def webhook_dead(self, *a):
        self.finished.append(("endpoint-counted",))

    def webhook_ok(self, _):
        pass


def _no_dns(host):
    raise OSError("temporary failure in name resolution")


def test_a_passing_dns_failure_is_retried():
    store = Outbox()
    out = W.deliver_due(store, datetime(2026, 1, 1, tzinfo=timezone.utc), client=object(), resolver=_no_dns)
    assert out == {"sent": 0, "retry": 1, "dead": 0} and store.finished[0][1] == "pending", (out, store.finished)


def test_an_internal_target_at_delivery_time_is_still_dropped():
    store = Outbox()
    out = W.deliver_due(store, datetime(2026, 1, 1, tzinfo=timezone.utc), client=object(), resolver=lambda h: ["10.0.0.5"])
    assert out["dead"] == 1
