import json
from datetime import datetime, timedelta, timezone

from dueclock.core import worker as W
from tests.core.test_reminders import Env, rec


def test_heartbeat_check_states(tmp_path):
    d = str(tmp_path)
    now = datetime(2027, 1, 11, 10, tzinfo=timezone.utc)
    assert W.check(d, now)["ok"] is False and W.check(d, now)["age_s"] is None
    W.write_heartbeat(d, 3600, {"tenants": 2, "sent": 1, "failed": 0, "errors": 0, "customer": "secret"}, now)
    assert json.load(open(tmp_path / W.HEARTBEAT)) == {"at": "2027-01-11T10:00:00+00:00", "interval_s": 3600, "tenants": 2, "sent": 1, "failed": 0, "errors": 0}
    assert W.check(d, now + timedelta(seconds=7000))["ok"] is True                               # under two intervals plus grace
    r = W.check(d, now + timedelta(seconds=7400))
    assert r["ok"] is False and "7400 s ago" in r["reason"]
    (tmp_path / W.HEARTBEAT).write_text("not json")
    assert W.check(d, now)["ok"] is False


def test_worker_pass_runs_reminders_writes_heartbeat_and_cli_check(tmp_path, capsys):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    s, data_dir = W.build({"DUECLOCK_DATA_DIR": str(tmp_path), "DUECLOCK_SCHEDULER_MINUTES": "30"}, app=e.app)
    assert s.interval_s == 1800 and s.first_delay_s == 0
    out = s.run_once()
    assert out["tenants"] >= 1 and "skipped" not in out
    assert W.check(data_dir)["ok"] is True
    assert W.main(["--check"], {"DUECLOCK_DATA_DIR": str(tmp_path)}) == 0 and "OK" in capsys.readouterr().out
    assert W.main(["--check"], {"DUECLOCK_DATA_DIR": str(tmp_path / "nowhere")}) == 1 and "FAIL" in capsys.readouterr().out


def test_tone_checks_flag_shaming_guilt_shouting_exclamations_and_vague_threats():
    from dueclock.core import policy
    base = "From Acme Ltd. Invoice INV/1 for Rs 100.00 was due on 2027-01-01. If you have already paid, let us know. "
    run = lambda extra, kind="reminder": {v["code"] for v in policy.check(base + extra, kind=kind, seller="Acme Ltd", amounts=[100.0], dates=["2027-01-01"])}
    assert run("Please pay at your convenience.") == set()
    assert "DEMEANING" in run("It is a shame that you are so irresponsible.")
    assert "GUILT_PRESSURE" in run("Our workers will go unpaid and we may have to shut down the factory.")
    assert "SHOUTING" in run("PAY THIS NOW please.") and "SHOUTING" not in run("Under MSMED and GST rules, pay by UPI.")
    assert "EXCLAMATIONS" in run("Please pay!!") and "EXCLAMATIONS" not in run("Thank you!")
    assert "VAGUE_THREAT" in run("Otherwise we will take appropriate action.") and "VAGUE_THREAT" not in run("We may take legal action.", kind="demand")


def test_worker_once_prints_a_summary_and_exits_nonzero_only_on_errors(tmp_path, monkeypatch, capsys):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    real_build = W.build
    monkeypatch.setattr(W, "build", lambda env=None, app=None: real_build(env, app=e.app))
    env = {"DUECLOCK_DATA_DIR": str(tmp_path), "DUECLOCK_SCHEDULER_MINUTES": "30"}
    assert W.main(["--once"], env) == 0
    printed = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert printed["tenants"] >= 1 and set(printed) <= {"tenants", "sent", "failed", "errors", "skipped"}
    monkeypatch.setattr(W, "build", lambda env=None, app=None: (type("S", (), {"run_once": staticmethod(lambda: {"errors": 1, "tenants": 1})})(), str(tmp_path)))
    assert W.main(["--once"], env) == 1                                                    # a failed pass is visible to cron


def test_log_redaction_install_adds_the_filter_once_per_handler():
    import logging
    from dueclock.core import redact
    lg = logging.getLogger("dueclock.test_install")
    h = logging.StreamHandler()
    lg.addHandler(h)
    try:
        redact.install(("dueclock.test_install",))
        redact.install(("dueclock.test_install",))
        assert sum(isinstance(f, redact.RedactFilter) for f in h.filters) == 1
    finally:
        lg.removeHandler(h)
