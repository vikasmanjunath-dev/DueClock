"""Every method of the single-file Python client against the real app, so a renamed route or field breaks here and not in a customer's script (T-115)."""
import inspect
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "sdk" / "python"))
from dueclock_client import ApiError, DueClock, verify_webhook  # noqa: E402

from tests.core.test_owner_ui import Env  # noqa: E402

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF"


def test_every_client_method_gets_a_good_answer(tmp_path, monkeypatch):
    e = Env(tmp_path)
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 0))])
    dc = DueClock("http://testserver", e.key, http=e.c)
    called = set()

    def call(name, *a, **kw):
        called.add(name)
        return getattr(dc, name)(*a, **kw)
    iid = next(i["id"] for i in call("invoices", include_paid=True, as_of="2027-01-11")["invoices"] if i["invoice_number"] == "INV/1")
    assert call("invoice", iid)["invoice_number"] == "INV/1"
    assert call("certificate", iid)
    assert call("settlement", iid)
    assert call("add_adjustment", iid, "tds", "2027-01-05", 10.0)
    assert call("upload_evidence", iid, "POD", "proof.pdf", PDF)
    assert call("evidence_bundle", iid)[:2] == b"PK"
    for name in ("worklist", "forecast", "analytics"):
        assert call(name)
    hook = call("create_webhook", "https://hooks.example.com/dc")
    assert call("webhooks")
    assert call("delete_webhook", hook.get("id") or hook["endpoint"]["id"])
    public = {n for n, _ in inspect.getmembers(DueClock, inspect.isfunction) if not n.startswith("_")}
    assert public - called == set()


def test_a_refusal_is_raised_with_its_status(tmp_path):
    e = Env(tmp_path)
    with pytest.raises(ApiError) as err:
        DueClock("http://testserver", e.key, http=e.c).invoice("nope")
    assert err.value.status == 404


@pytest.mark.parametrize("header", ["", "t=1", "v1=abc", "t=x,v1=a", "t=100,v1=é", "garbage,,=", "t=100,v1=" + "f" * 64])
def test_a_bad_signature_header_is_false_never_an_exception(header):
    assert verify_webhook("secret", b"{}", header, now=100) is False
