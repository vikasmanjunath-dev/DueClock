"""Money audit: the float interest arithmetic agrees with exact decimal arithmetic to the paisa, is monotonic, and never drifts when many invoices are added up."""
from decimal import ROUND_HALF_UP, Decimal, getcontext

from hypothesis import given, settings, strategies as st

from dueclock.core.clock import compound_interest

getcontext().prec = 60


def exact(principal_paise: int, days: int, rate_pct: Decimal, rest: int = 30) -> Decimal:
    p = Decimal(principal_paise) / 100
    mr = rate_pct / 100 / 12
    full, rem = divmod(days, rest)
    amt = p * (1 + mr) ** full
    if rem:
        amt *= 1 + mr * rem / rest
    return (amt - p).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@settings(max_examples=600, deadline=None)
@given(paise=st.integers(1, 10**11), days=st.integers(1, 2500), rate=st.integers(0, 3600).map(lambda x: Decimal(x) / 100))
def test_float_interest_matches_exact_decimal_within_a_paisa(paise, days, rate):
    got, want = Decimal(str(compound_interest(paise / 100, days, float(rate)))), exact(paise, days, rate)
    assert abs(got - want) <= Decimal("0.01"), (paise, days, rate, got, want)


@settings(max_examples=300, deadline=None)
@given(paise=st.integers(100, 10**10), days=st.integers(1, 1500), more=st.integers(1, 400), rate=st.sampled_from([6.5, 9.0, 18.0, 27.0]))
def test_interest_never_falls_as_days_or_principal_grow(paise, days, more, rate):
    p = paise / 100
    assert compound_interest(p, days + more, rate) >= compound_interest(p, days, rate) >= 0
    assert compound_interest(p * 2, days, rate) >= compound_interest(p, days, rate)


def test_summing_ten_thousand_invoices_in_paise_matches_exact_decimal_total():
    import random
    r = random.Random(7)
    rows = [(r.randint(1_000, 5_000_000_00), r.randint(1, 900)) for _ in range(10_000)]
    per_invoice = [round(compound_interest(p / 100, d, 18.0) * 100) for p, d in rows]                 # each invoice rounded to paise, then summed as integers
    total_exact = sum(exact(p, d, Decimal("18.0")) * 100 for p, d in rows)
    assert abs(Decimal(sum(per_invoice)) - total_exact) <= 10_000 * Decimal("1.0"), (sum(per_invoice), total_exact)       # at most one paisa off per invoice, and in practice far less
    off = sum(1 for (p, d), got in zip(rows, per_invoice) if abs(Decimal(got) - exact(p, d, Decimal("18.0")) * 100) > 0)
    assert off <= 20, off                                                                               # only boundary cases (exact value at .005) may round differently
