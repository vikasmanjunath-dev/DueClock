"""The small command-line tools and provider error paths that no other test runs: rate check, bundle and pack verifiers, mail and SMS failures, single sign-on refusals."""
import io
import json
import smtplib
import zipfile
from datetime import date, timedelta

import httpx
import pytest

from dueclock.core import channels, digest, evidence, filing_pack, oidc, rate_feed
from dueclock.core.rates import RateTable


def test_rate_tool_exports_confirms_and_marks_verified(tmp_path, capsys):
    path = str(tmp_path / "rates.json")
    assert rate_feed.main(["export", path]) == 0
    past = (date.today() - timedelta(days=30)).isoformat()
    assert rate_feed.main(["confirm", path, "--date", past, "--rate", "6.5", "--source", "RBI notice", "--by", "A. Reviewer"]) == 0
    assert rate_feed.main(["verify", path, "--through", past, "--by", "A. Reviewer"]) == 0
    assert "verified through: " + past in capsys.readouterr().out
    assert any(e.confirmed and e.effective_from.isoformat() == past for e in rate_feed._load(path).entries)


@pytest.mark.parametrize("call,message", [
    (lambda t, d: rate_feed.confirm(t, d, 45.0, "s", "", "me"), "between 0 and 30"),
    (lambda t, d: rate_feed.confirm(t, d, 6.0, "", "", "me"), "needs a source"),
    (lambda t, d: rate_feed.confirm(t, date.today() + timedelta(days=40), 6.0, "s", "", "me"), "in the future"),
    (lambda t, d: rate_feed.mark_verified(t, d, " "), "name of the person"),
    (lambda t, d: rate_feed.mark_verified(t, date.today() + timedelta(days=2), "me"), "in the future")])
def test_rate_tool_refuses_unsupported_entries(call, message):
    with pytest.raises(ValueError, match=message):
        call(RateTable.default(), date.today() - timedelta(days=10))


def test_rate_check_reads_the_fetched_page(monkeypatch, capsys):
    seen = {}

    def get(url, **kw):
        seen["url"] = url
        return httpx.Response(200, text="<html>nothing useful</html>", request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    assert rate_feed.main(["check"]) == 3 and seen["url"] == rate_feed.RBI_HOME          # an unreadable page is never treated as "unchanged"
    assert "UNRELIABLE" in capsys.readouterr().out


@pytest.mark.parametrize("mod", [evidence, filing_pack])
def test_verifiers_reject_a_file_that_is_not_theirs(mod, tmp_path, capsys):
    bad = tmp_path / "x.zip"
    bad.write_bytes(b"not a zip")
    assert mod.main(["verify", str(bad)]) == 1
    assert "not a valid" in json.loads(capsys.readouterr().out)["problems"][0]


def test_bundle_verifier_reports_missing_extra_and_changed_certificate(tmp_path):
    bundle = evidence.build_bundle("B / INV/1", [{"id": "1", "kind": "invoice", "filename": "a.pdf", "sha256": evidence.sha256(b"a"), "size": 1,
                                                   "uploaded_at": "2026-01-01", "uploaded_by": "t", "note": "", "data": b"a"}])
    source, out = zipfile.ZipFile(io.BytesIO(bundle)), io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n in source.namelist():
            if not n.startswith("files/"):
                z.writestr(n, source.read(n))
        z.writestr("files/99_planted.pdf", b"x")
    res = evidence.verify_bundle(out.getvalue())
    assert not res["ok"] and any("is missing" in p for p in res["problems"]) and any("not in the manifest" in p for p in res["problems"])


class _Smtp:
    """A mail server that accepts the connection and then answers the message with an error."""

    def __init__(self, error):
        self.error = error

    def __call__(self, *a, **k):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __getattr__(self, name):
        if name == "send_message":
            def refuse(*a, **k):
                raise self.error
            return refuse
        return lambda *a, **k: None


@pytest.mark.parametrize("code,retryable", [(451, True), (550, False)])
def test_mail_server_answers_decide_whether_to_retry(monkeypatch, code, retryable):
    monkeypatch.setattr(smtplib, "SMTP", _Smtp(smtplib.SMTPResponseException(code, b"no")))
    res = channels.EmailSender("smtp.invalid", 587, "u", "p", "me@x.test").send_text(to="a@b.test", text="hello", subject="s")
    assert not res.ok and res.retryable is retryable and res.error == f"smtp {code}", res


@pytest.mark.parametrize("error", [TimeoutError(), ConnectionRefusedError(), smtplib.SMTPServerDisconnected("gone"), smtplib.SMTPConnectError(421, b"busy")])
def test_unreachable_mail_server_is_retried(monkeypatch, error):
    monkeypatch.setattr(smtplib, "SMTP", _Smtp(error))
    res = channels.EmailSender("smtp.invalid", 587, "u", "p", "me@x.test").send_text(to="a@b.test", text="hello")
    assert not res.ok and res.retryable and res.error.startswith("smtp unavailable"), res


def test_sms_reply_without_json_still_counts_as_sent():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="OK")))
    res = channels.SmsSender("https://sms.invalid", "k", "DUECLK", {"t": "1107"}, client=client).send_text(to="919845012345", text="hello", template_key="t")
    assert res.ok and res.provider_id.startswith("sms-"), res


def test_digest_lists_what_is_waiting_and_survives_a_broken_setting():
    class Store:
        def get_setting(self, k):
            return "{not json"

    assert digest.people_ids(Store()) == set()
    text = digest.build("Acme", date(2026, 1, 5), {"items": []}, [], approvals=2, data_checks=1, privacy_due=1, dispute_ages=[9])["text"]
    for part in ("2 reminder(s) waiting for approval", "1 data check(s)", "1 dispute(s) open for a week", "privacy request"):
        assert part in text, part


@pytest.mark.parametrize("token", ["not-a-token", "a.b.c", "e30.e30"])
def test_sign_on_refuses_a_malformed_token(token):
    with pytest.raises(oidc.OidcError):
        oidc._verify_rs256(token, {"keys": []})


def test_sign_on_refuses_a_provider_that_claims_to_be_someone_else(monkeypatch):
    cfg = oidc.Config.__new__(oidc.Config)
    object.__setattr__(cfg, "issuer", "https://idp.example")
    monkeypatch.setattr(oidc, "_CACHE", {})
    monkeypatch.setattr(oidc, "_client", lambda: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"issuer": "https://evil.example"}))))
    with pytest.raises(oidc.OidcError, match="issuer does not match"):
        oidc.discover(cfg)
