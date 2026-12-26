"""T-198: the rate tool answers bad input and a dead network with a message and exit code 1, and never damages the rates file."""
import httpx
import pytest

from dueclock.core import rate_feed

GOOD = ["--date", "2026-01-01", "--rate", "5.5", "--source", "circular", "--by", "A"]


@pytest.fixture()
def rates(tmp_path):
    p = str(tmp_path / "rates.json")
    assert rate_feed.main(["export", p]) == 0
    return p


def refused(argv, capsys):
    assert rate_feed.main(argv) == 1
    assert capsys.readouterr().err.startswith("error: ")


@pytest.mark.parametrize("change", [("--date", "01/02/2026"), ("--date", "2999-01-01"), ("--rate", "99"), ("--rate", "nan"), ("--by", " ")])
def test_bad_confirmation_leaves_the_file_as_it_was(rates, capsys, change):
    before = open(rates, "rb").read()
    args = list(GOOD)
    args[args.index(change[0]) + 1] = change[1]
    refused(["confirm", rates, *args], capsys)
    assert open(rates, "rb").read() == before


@pytest.mark.parametrize("content", [b"", b"not json", b"[]", b"{}", b"\xff\xfe"])
def test_damaged_rates_file(tmp_path, capsys, content):
    p = tmp_path / "bad.json"
    p.write_bytes(content)
    refused(["confirm", str(p), *GOOD], capsys)
    assert p.read_bytes() == content


def test_missing_files_and_a_dead_network(tmp_path, capsys, monkeypatch):
    refused(["verify", str(tmp_path / "none.json"), "--through", "2026-01-01", "--by", "A"], capsys)
    refused(["check", "--html", str(tmp_path / "none.html")], capsys)

    def down(*a, **k):
        raise httpx.ConnectError("no route")
    monkeypatch.setattr(httpx, "get", down)
    refused(["check"], capsys)


def test_a_failed_write_keeps_the_old_file(rates, capsys, monkeypatch):
    before = open(rates, "rb").read()

    def full(*a):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(rate_feed.os, "replace", full)
    refused(["confirm", rates, *GOOD], capsys)
    assert open(rates, "rb").read() == before


@pytest.mark.parametrize("change", [("--by", " "), ("--through", "2999-01-01")])
def test_bad_verification_is_refused(rates, capsys, change):
    args = ["--through", "2026-01-01", "--by", "A"]
    args[args.index(change[0]) + 1] = change[1]
    refused(["verify", rates, *args], capsys)


def test_check_reads_the_fetched_page(capsys, monkeypatch):
    page = httpx.Response(200, text="<b>Bank Rate</b> : 99.00%", request=httpx.Request("GET", rate_feed.RBI_HOME))
    monkeypatch.setattr(httpx, "get", lambda *a, **k: page)
    assert rate_feed.main(["check"]) == 2
