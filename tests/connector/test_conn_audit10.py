"""Faults reproduced by the tenth audit: a switched company, renames, empty reports, lost uploads, odd encodings and Windows details."""
import json
import os
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from dueclock.connector.config import ConnectorConfig
from dueclock.connector.local_store import LocalStore
from dueclock.connector.service import ConnectorService
from dueclock.connector.tally_client import TallyClient, assert_read_only, decode_response
from dueclock.connector.task_scheduler import task_xml
from dueclock.connector.uploader import Uploader
from dueclock.core.tally_parse import parse_tally_response

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
KEY = "dc_" + "a" * 30
T0 = datetime(2026, 11, 20, 2, 0, tzinfo=timezone.utc)


def flat(bills):
    return "<ENVELOPE>" + "".join(f"<BILLFIXED><BILLDATE>1-Apr-26</BILLDATE><BILLREF>{r}</BILLREF><BILLPARTY>{p}</BILLPARTY></BILLFIXED><BILLCL>-{a}</BILLCL>" for r, p, a in bills) + "</ENVELOPE>"


class World:
    def __init__(self, company=None, **cfg):
        self.xml, self.company, self.sent, self.code, self.body, self.requests = flat([]), company, [], 200, {"errors": []}, []
        self.cfg = ConnectorConfig("https://x.example", KEY, state_path=":memory:", **cfg)
        self.store = LocalStore(":memory:")
        tally = TallyClient(http=httpx.Client(transport=httpx.MockTransport(self._tally)))
        self.svc = ConnectorService(self.cfg, self.store, tally, Uploader(self.cfg, self.store, httpx.Client(transport=httpx.MockTransport(self._cloud))))
        self.n = 0

    def _tally(self, req):
        if req.method == "GET":
            return httpx.Response(200, text="TallyPrime Server is Running")
        xml = req.content.decode()
        assert_read_only(xml)
        if "<TYPE>Company</TYPE>" in xml:
            names = f"<COMPANY><NAME>{self.company}</NAME></COMPANY>" if self.company else ""
            return httpx.Response(200, text=f"<ENVELOPE><BODY>{names}</BODY></ENVELOPE>")
        return httpx.Response(200, text=self.xml)

    def _cloud(self, req):
        if self.code == "portal":
            return httpx.Response(200, text="<html>Sign in to WiFi</html>")
        if self.code == 200:
            self.sent += json.loads(req.content)["records"]
        return httpx.Response(self.code, json=self.body)

    def run(self, **kw):
        self.n += 1
        return self.svc.run_once(now=T0 + timedelta(days=self.n), **kw)

    def paid(self):
        return [r["invoice_number"] for r in self.sent if r["pending_amount"] == 0]


ACME = [(f"A{i}", "Acme", 100) for i in range(8)]


def test_switching_the_open_company_never_pays_the_other_companys_bills():
    w = World("Acme Co")
    w.xml = flat(ACME); w.run()
    w.company, w.xml = "Beta Co", flat([(f"B{i}", "Beta", 100) for i in range(20)])
    assert [w.run().status, w.run().status] == ["ok", "ok"] and w.paid() == []
    w.company, w.xml = "Acme Co", flat(ACME[1:]); w.run()
    assert w.paid() == ["A0"]


def test_a_hold_stays_until_confirmed_however_many_new_bills_arrive():
    w = World()
    w.xml = flat([(f"A{i}", "Acme", 100) for i in range(10)]); w.run()
    w.xml = flat([(f"A{i}", "Acme", 100) for i in range(4)]); assert w.run().held_vanished == 6
    w.xml = flat([(f"A{i}", "Acme", 100) for i in range(4)] + [(f"N{i}", "New", 5) for i in range(5)])
    w.run()
    r = w.run()
    assert (r.status, r.held_vanished, w.paid()) == ("held", 6, [])
    assert w.run(confirm_vanished=True).settled_reported == 6 and len(w.paid()) == 6


def test_bills_kept_under_the_old_name_move_to_the_real_company_name():
    w = World()
    w.xml = flat(ACME); w.run()
    w.company, w.xml = "Acme Co", flat(ACME[1:])
    assert w.run().settled_reported == 1 and w.paid() == ["A0"] and not w.store.snapshot("(open company)")


def test_a_renamed_ledger_is_held_not_paid_and_not_duplicated():
    w = World()
    rest = [("Z1", "Other", 1), ("Z2", "Other", 1)]
    w.xml = flat([("A1", "Sharma Traders", 5000)] + rest); w.run()
    w.xml = flat([("A1", "Sharma Traders Pvt Ltd", 5000)] + rest)
    for _ in range(2):
        r = w.run()
        assert (r.status, r.queued, w.paid()) == ("held", 0, []) and "renamed" in r.notes[0]


@pytest.mark.parametrize("companies", [[], ["Acme Co"]])
def test_an_empty_report_settles_when_the_company_is_known(companies):
    w = World("Acme Co", companies=companies)
    w.xml = flat([("A1", "Acme", 100)]); w.run()
    w.xml = "<ENVELOPE>\r\n</ENVELOPE>"
    assert w.run().status == "ok" and w.paid() == ["A1"]


def test_an_empty_report_is_held_when_unsure_or_large():
    w = World()
    w.xml = flat([("A1", "Acme", 100)]); w.run()
    w.xml = "<ENVELOPE></ENVELOPE>"
    assert w.run().status == "held" and w.paid() == []
    w.xml = "<ENVELOPE><BODY>no such report</BODY></ENVELOPE>"
    assert w.run().status == "parse_failed"
    big = World("Acme Co")
    big.xml = flat(ACME); big.run()
    big.xml = "<ENVELOPE/>"
    assert big.run().status == "held" and big.paid() == []


def test_a_sign_in_page_does_not_mark_a_batch_sent():
    w = World()
    w.code, w.xml = "portal", flat([("A1", "Acme", 100)])
    r = w.run()
    assert (r.sent_records, r.retried, r.queue_pending) == (0, 1, 1)
    w.code = 200
    assert w.run().sent_records == 1


def test_refused_and_unsendable_records_are_said_out_loud():
    w = World()
    w.xml = flat([("A1", "Acme", 100), ("A2", "Acme", 100)])
    w.body = {"errors": [{"index": 0, "invoice_number": "A1", "error": "bad"}]}
    r = w.run()
    assert (r.status, r.sent_records, r.rejected) == ("partial", 1, 1) and "A1" in r.notes[0]
    w.body, w.xml = {"errors": []}, flat([("X" * 101, "Acme", 100)])
    r = w.run()
    assert r.rejected == 1 and any("cannot be sent" in n for n in r.notes)


@pytest.mark.parametrize("code", [503, "portal"])
def test_a_long_outage_never_dead_letters(code):
    w = World()
    w.code, w.xml = code, flat([("A1", "Acme", 100)])
    for _ in range(20):
        r = w.run()
        assert r.dead == 0
    assert any("stays queued" in n for n in r.notes)
    w.code = 200
    assert w.run().sent_records == 1 and w.store.queue_stats()["dead"] == 0


def test_a_config_saved_with_a_byte_order_mark_loads(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"cloud_url": "https://x.example", "api_key": KEY}), encoding="utf-8-sig")
    assert ConnectorConfig.load(str(p)).api_key == KEY


def test_one_windows_1252_byte_does_not_lose_the_reply():
    raw = flat([("A1", "Caf\u00e9", 1)]).encode("cp1252") + "<!-- \u0928 -->".encode("utf-8")
    text = decode_response(raw)
    assert "Caf\u00e9" in text and "\u0928" in text and len(parse_tally_response(text).records) == 1


def test_the_logon_trigger_names_the_user(monkeypatch):
    monkeypatch.setenv("USERDOMAIN", "PC"); monkeypatch.setenv("USERNAME", "asha")
    root = ET.fromstring(task_xml("x.exe", "run-once").split("?>", 1)[1])
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    assert root.find(".//t:LogonTrigger/t:UserId", ns).text == "PC\\asha"


def test_the_windowed_build_does_not_hold_the_rotating_log_open(tmp_path, monkeypatch):
    sys.path.insert(0, os.path.join(ROOT, "packaging", "windows"))
    try:
        import entry
    finally:
        sys.path.pop(0)
    from dueclock.connector import paths
    log = str(tmp_path / "connector.log")
    monkeypatch.setattr(paths, "default_paths", lambda: {"dir": str(tmp_path), "log": log})
    with monkeypatch.context() as m:
        m.setattr(sys, "stdout", None); m.setattr(sys, "stderr", None)
        entry._ensure_streams()
        stream = sys.stdout
    stream.close()
    assert stream.name != log and not os.path.exists(log) and stream.dueclock_console_file
