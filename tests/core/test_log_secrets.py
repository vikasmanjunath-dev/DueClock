"""Secrets in logs (T-095): run the main flows with every logger at DEBUG and check that no API key, session cookie, buyer link token, mobile number, email or password appears in any record."""
import logging
import re

from tests.core.test_authorization_sweep import _signed_in
from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM, GOOD

MOBILE, EMAIL = "+91 98450 12345", "secret.buyer@example.com"


class Grab(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines, self.names = [], []

    def emit(self, record):
        if record.name.startswith(("httpx", "httpcore")):                                          # the test client's own request log, not the server's
            return
        try:
            self.names.append(record.name)
            self.lines.append(self.format(record) + " " + " ".join(str(a) for a in (record.args if isinstance(record.args, tuple) else (record.args,))))
        except Exception:                                                                         # noqa: BLE001
            self.lines.append(str(record.msg))


def test_no_secret_reaches_any_log_record(tmp_path):
    h, root = Grab(), logging.getLogger()
    old = root.level
    root.addHandler(h)
    root.setLevel(logging.DEBUG)
    try:
        e = Env(tmp_path, records=[rec(1, buyer="Zenith Pvt Ltd", mobile=MOBILE, date_="2026-11-01")])
        e.c.post("/v1/buyers/contacts/import", json={"text": f"Zenith Pvt Ltd,{MOBILE},{EMAIL}", "apply": True}, headers=e.h)
        iid = e.invoices()["INV/1"]["id"]
        url = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"]
        tok = url.split("/p/")[1]
        e.c.get(f"/p/{tok}")
        e.c.post(f"/p/{tok}/promise", content="date=2026-12-30", headers=FORM)
        e.c.get("/v1/invoices", headers={"X-API-Key": "dc_wrong_key_value_123456789"})
        e.c.get("/v1/invoices", headers=e.h)
        e.c.get("/p/not-a-real-token-value")
        e.c.post("/v1/connector/sync", content=b"\x00not json", headers={**e.h, "Content-Type": "application/json"})                # a 4xx path
        e.c.cookies.clear()
        _signed_in(e, "owner")
        e.c.post("/app/login", content=f"email=owner@acme.example&password=wrong-{GOOD}", headers=FORM)
        e.app.state.engine.run(e.store)
        session = " ".join(c.value for c in e.c.cookies.jar)
    finally:
        root.removeHandler(h)
        root.setLevel(old)
    blob = "\n".join(h.lines)
    assert not any("unhandled error" in ln for ln in h.lines), [ln[:200] for ln in h.lines if "unhandled error" in ln]
    assert len(h.lines) >= 3, "the capture saw almost nothing, so this proves little"
    secrets = {"api key": e.h["X-API-Key"], "wrong key": "dc_wrong_key_value_123456789", "link token": tok, "mobile": MOBILE.replace(" ", ""), "mobile spaced": MOBILE, "email": EMAIL,
               "password": GOOD, "session cookie": session.strip().split(" ")[0] if session.strip() else "~~none~~"}
    leaked = {k: v for k, v in secrets.items() if v and v in blob}
    assert leaked == {}, (list(leaked), [(n, ln[:80]) for n, ln in zip(h.names, h.lines) if tok in ln][:3])
    assert not re.search(r"dc_[A-Za-z0-9_-]{30,}", blob)                                      # nothing shaped like an API key either
