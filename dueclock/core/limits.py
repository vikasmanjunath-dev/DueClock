"""Sane bounds for money typed or synced into the product. A paise count must fit a database integer (PostgreSQL BIGINT, SQLite INTEGER: 9.2e18), and no invoice of a small
manufacturer is anywhere near 10,000 crore rupees; a larger number is a typo or an attack and is refused with a clear message instead of crashing a request."""
MAX_RUPEES = 1e11

from datetime import date
from typing import Annotated, Optional

from pydantic import Field

MIN_DATE, MAX_DATE = date(2000, 1, 1), date(2100, 12, 31)           # the MSMED Act is from 2006; due-date arithmetic must stay inside the calendar (year 9999 + 45 days raised OverflowError, B-043)
BoundedDate = Annotated[date, Field(ge=MIN_DATE, le=MAX_DATE)]
