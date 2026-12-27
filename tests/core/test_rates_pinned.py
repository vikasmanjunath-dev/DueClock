"""The built-in RBI Bank Rate history is checked data, not logic: any edit to a date or a rate must be deliberate, so every row is pinned here (T-140), together with the boundaries of the
staleness and coverage rules. Update this list in the same commit as the rate table and say where the new row was confirmed."""
from datetime import date, timedelta

from dueclock.core.rates import BANK_RATE_HISTORY, HISTORY_VERIFIED_THROUGH, STALE_AFTER_DAYS, RateEntry, RateTable

PINNED = [
    (date(2017, 8, 2), 6.25, False), (date(2018, 6, 6), 6.50, False), (date(2018, 8, 1), 6.75, False), (date(2019, 2, 7), 6.50, False), (date(2019, 4, 4), 6.25, False),
    (date(2019, 6, 6), 6.00, False), (date(2019, 8, 7), 5.65, False), (date(2019, 10, 4), 5.40, False), (date(2020, 3, 27), 4.65, True), (date(2020, 5, 22), 4.25, True),
    (date(2022, 5, 4), 4.65, False), (date(2022, 6, 8), 5.15, False), (date(2022, 8, 5), 5.65, False), (date(2022, 9, 30), 6.15, False), (date(2022, 12, 7), 6.50, False),
    (date(2023, 2, 8), 6.75, False), (date(2025, 2, 7), 6.50, False), (date(2025, 4, 9), 6.25, False), (date(2025, 6, 6), 5.75, False), (date(2025, 12, 5), 5.50, False),
    (date(2026, 10, 7), 5.75, False), (date(2026, 12, 4), 6.25, False),
]


def test_every_row_of_the_history_is_pinned():
    assert [(d, r, c) for d, r, c, _ in BANK_RATE_HISTORY] == PINNED
    assert HISTORY_VERIFIED_THROUGH == date(2026, 12, 27) and STALE_AFTER_DAYS == 60


def test_rate_on_each_side_of_every_change():
    t = RateTable.default()
    prev = None
    for d, r, _ in PINNED:
        assert t.rate_on(d) == r and (prev is None or t.rate_on(d - timedelta(days=1)) == prev)
        prev = r
    assert t.rate_on(date(2016, 1, 1)) == 6.25                                              # before the first row the first applies (and covers() says it is a guess)


def test_staleness_and_coverage_boundaries():
    t = RateTable([RateEntry(date(2020, 1, 1), 5.0, True, "x")], verified_through=date(2026, 1, 1))
    last_ok = date(2026, 1, 1) + timedelta(days=STALE_AFTER_DAYS)
    assert not t.is_stale(last_ok) and t.is_stale(last_ok + timedelta(days=1))
    assert t.covers(date(2020, 1, 1)) and not t.covers(date(2019, 12, 31))
    assert not RateTable([RateEntry(date(2020, 1, 1), 5.0, True, "x")]).is_stale(date(2099, 1, 1))     # no verification date: never claims staleness


def test_json_round_trip_keeps_every_field():
    t = RateTable.default()
    again = RateTable.from_json(t.to_json())
    assert [(e.effective_from, e.bank_rate_pct, e.confirmed, e.source) for e in again.entries] == [(e.effective_from, e.bank_rate_pct, e.confirmed, e.source) for e in t.entries]
    assert again.verified_through == t.verified_through
