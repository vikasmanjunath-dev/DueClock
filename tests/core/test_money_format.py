"""E02: rupees are written one way, with Indian digit grouping."""
import pathlib
import re

import pytest

from dueclock.core.money import grouped, rs, rupees_sign


@pytest.mark.parametrize("x,decimals,text", [(0, 2, "0.00"), (999, 2, "999.00"), (1000, 0, "1,000"), (100000, 0, "1,00,000"), (1234567.5, 2, "12,34,567.50"),
                                            (123456789, 0, "12,34,56,789"), (-1500, 2, "-1,500.00"), (-0.001, 2, "0.00"), (99999.999, 2, "1,00,000.00")])
def test_indian_grouping(x, decimals, text):
    assert grouped(x, decimals) == text


def test_the_two_styles():
    assert (rupees_sign(920000, 0), rupees_sign(-5), rs(920000, 0), rs(1234567.5)) == ("₹9,20,000", "-₹5.00", "Rs 9,20,000", "Rs 12,34,567.50")


def test_no_module_groups_digits_the_western_way():
    core = pathlib.Path(__file__).resolve().parents[2] / "dueclock" / "core"
    amount = re.compile(r"Rs \{[^}]*:,|\{:,\.[02]f\}|:,\.[02]f\}")
    found = [f"{p.name}: {line.strip()[:80]}" for p in sorted(core.glob("*.py")) if p.name != "money.py" for line in p.read_text(encoding="utf-8").splitlines() if amount.search(line)]
    assert found == []
