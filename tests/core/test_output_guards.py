"""Spreadsheet formula guard on exports, internal-address refusal for webhooks, and link tampering (T-103..T-105)."""
import pytest

from dueclock.core.tokens import TokenSigner, _unb64
from dueclock.core.webhooks import validate_url
from tests.core.test_owner_ui import Env


@pytest.mark.parametrize("addr", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "100.100.100.200", "100.64.0.1", "0.0.0.0", "::1", "::ffff:127.0.0.1", "::ffff:169.254.169.254", "fd00::1", "192.0.2.1"])
def test_webhooks_refuse_every_address_that_is_not_public(addr):
    assert validate_url("https://hooks.example.com/x", resolver=lambda h: [addr])


def test_webhooks_accept_a_public_address():
    assert validate_url("https://hooks.example.com/x", resolver=lambda h: ["93.184.216.34"]) == ""


def test_audit_exports_never_hand_a_spreadsheet_a_formula(tmp_path):
    e = Env(tmp_path)
    e.store.audit("=actor()", "test.action", "=cmd()")
    text = e.c.get("/v1/audit/export", headers=e.h, params={"format": "csv"}).text
    assert ",=" not in text and "'=" in text


def test_a_changed_link_is_refused():
    signer = TokenSigner(b"k" * 32)
    token = signer.issue("tenant", "link", 2_000_000_000)
    assert signer.verify(token, 1_000)
    for i, ch in enumerate(token):
        forged = token[:i] + ("A" if ch != "A" else "B") + token[i + 1:]
        same_bytes = forged.rsplit(".", 1)[0] == token.rsplit(".", 1)[0] and _unb64(forged.rsplit(".", 1)[1]) == _unb64(token.rsplit(".", 1)[1])      # unused padding bits
        assert same_bytes or signer.verify(forged, 1_000) is None, i
