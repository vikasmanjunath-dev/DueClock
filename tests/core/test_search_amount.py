"""E16: the collections search finds a buyer, an invoice number or an amount, and stays inside the chosen filter."""
import pytest

from dueclock.core.owner_ui import _matches

ROW = {"buyer": "Zenith Tooling", "number": "DMW/104", "outstanding": 920000.50}


@pytest.mark.parametrize("q", ["", "zenith", "dmw/104", "920000", "9,20,000", "₹9,20,000.50", "Rs 920000", "920000.50"])
def test_found(q):
    assert _matches(ROW, q)


@pytest.mark.parametrize("q", ["apex", "92000", "920000.51", "9,20,002", "₹", "12abc", "1e5"])
def test_not_found(q):
    assert not _matches(ROW, q)
