"""Hostile and cut-off inputs, round trips, and docs that cannot silently fall behind the code (T-101, T-102, T-106, T-112, T-118)."""
import re
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from dueclock.core.export_all import rupees
from dueclock.core.store import to_paise, to_rupees
from dueclock.core.tally_parse import parse_tally_response
from dueclock.core.tokens import SessionSigner
from tests.core.test_owner_ui import Env

ROOT = Path(__file__).resolve().parents[2]


@settings(max_examples=2000, deadline=None)
@given(paise=st.integers(0, 10**13))                                                       # up to the 1e11 rupee limit
def test_paise_survive_the_trip_through_rupees(paise):
    assert to_paise(to_rupees(paise)) == paise == to_paise(float(rupees(paise)))


@pytest.mark.parametrize("name", ["real_prime-7.2.xml", "real_prime-7.2-credit.xml"])
def test_a_tally_reply_cut_off_anywhere_never_crashes(name):
    text = (ROOT / "tests/fixtures/tally" / name).read_text(encoding="utf-8", errors="replace")
    whole = len(parse_tally_response(text).records)
    for end in range(0, len(text), max(1, len(text) // 400)):
        try:
            got = parse_tally_response(text[:end])
        except ValueError:                                                                  # includes the parser's own typed error
            continue
        except SyntaxError:                                                                 # ElementTree.ParseError
            continue
        assert len(got.records) <= whole


def test_an_altered_or_cut_session_cookie_is_refused():
    s = SessionSigner(b"s" * 32)
    value = s.issue("tenant", 2_000_000_000)
    assert s.verify(value, 1_000)
    for bad in [None, "", value[:-4], value[4:], value + "x", value[:10] + ("A" if value[10] != "A" else "B") + value[11:], "a.b.c", "|" * 5000]:
        assert s.verify(bad, 1_000) is None, bad
    assert s.verify(value, 2_000_000_001) is None


def test_syncing_the_same_bills_twice_changes_nothing(tmp_path_factory):
    e = Env(tmp_path_factory.mktemp("idem"))
    from tests.core.test_reminders import rec

    @settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(n=st.integers(100, 10**6), amount=st.integers(1, 10**9), day=st.integers(1, 28))
    def run(n, amount, day):
        record = {**rec(n, date_=f"2026-11-{day:02d}"), "amount": amount / 100, "pending_amount": amount / 100}
        body = {"connector_version": "0.1", "tally_version": "TallyPrime", "records": [record]}
        e.c.post("/v1/connector/sync", json=body, headers=e.h)
        again = e.c.post("/v1/connector/sync", json=body, headers=e.h).json()
        assert (again["inserted"], again["updated"], again["errors"]) == (0, 0, [])
    run()


def test_every_setting_the_code_reads_is_documented():
    doc = (ROOT / "docs/CLI_and_Config.md").read_text(encoding="utf-8")
    used = set()
    for path in (ROOT / "dueclock").rglob("*.py"):
        used |= set(re.findall(r"[\"'](DUECLOCK_[A-Z0-9_]+[A-Z0-9])[\"']", path.read_text(encoding="utf-8")))
    assert sorted(n for n in used if n not in doc) == []
