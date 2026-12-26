"""T-120: optional JSON log lines carry the request id and route template, never the path, and are redacted."""
import io
import json
import logging

import pytest

from dueclock.core import jsonlog, redact
from tests.core.test_reminders import Env


@pytest.fixture()
def stream():
    buf = io.StringIO()
    before = list(jsonlog.REQUEST.handlers), jsonlog.REQUEST.propagate, logging.getLogger("uvicorn.access").disabled
    jsonlog.REQUEST.handlers = []
    assert jsonlog.install({"DUECLOCK_LOG_JSON": "1"}, stream=buf)
    redact.install(("dueclock.request",))
    yield buf
    jsonlog.REQUEST.handlers, jsonlog.REQUEST.propagate = before[0], before[1]
    logging.getLogger("uvicorn.access").disabled = before[2]


def test_every_request_gets_one_json_line(tmp_path, stream):
    e = Env(tmp_path)
    tok = e.c.post(f"/v1/invoices/{e.invoices()['INV/1']['id']}/link", headers=e.h).json()["url"].split("/p/")[1]
    stream.seek(0), stream.truncate()
    for _ in range(5):
        e.c.get("/v1/health")
        e.c.get(f"/p/{tok}", headers={"X-Request-ID": "trace-me-123"})
    lines = [json.loads(x) for x in stream.getvalue().splitlines()]
    assert len(lines) == 10 and tok not in stream.getvalue()
    page = lines[1]
    assert (page["route"], page["status"], page["method"], page["request_id"], page["message"]) == ("/p/{token}", 200, "GET", "trace-me-123", "request")
    assert page["ms"] >= 0 and page["level"] == "INFO" and page["time"].endswith("+00:00")


def test_messages_are_redacted_and_exceptions_kept_on_one_line(stream):
    try:
        raise ValueError("call 98450 12345")
    except ValueError:
        jsonlog.REQUEST.exception("failed for a@b.example")
    out = stream.getvalue()
    assert out.count("\n") == 1 and "98450" not in out and "a@b.example" not in out and "ValueError" in json.loads(out)["exception"]


def test_off_by_default():
    assert not jsonlog.enabled({}) and not jsonlog.install({"DUECLOCK_LOG_JSON": "0"})
