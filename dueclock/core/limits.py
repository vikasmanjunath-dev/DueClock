"""Sane bounds for money typed or synced into the product. A paise count must fit a database integer (PostgreSQL BIGINT, SQLite INTEGER: 9.2e18), and no invoice of a small
manufacturer is anywhere near 10,000 crore rupees; a larger number is a typo or an attack and is refused with a clear message instead of crashing a request."""
from datetime import date
from typing import Annotated

from pydantic import AfterValidator

MAX_RUPEES = 1e11

# Interest compounds monthly, so a date centuries away overflows a float and every page that shows the invoice fails (B-038).
MIN_DATE, MAX_DATE = date(1990, 1, 1), date(2100, 12, 31)


def sane_date(d: date) -> date:
    if not MIN_DATE <= d <= MAX_DATE:
        raise ValueError(f"date must be between {MIN_DATE} and {MAX_DATE}")
    return d


SaneDate = Annotated[date, AfterValidator(sane_date)]
