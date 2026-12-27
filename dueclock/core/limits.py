"""Bounds for money and dates that come from outside. A paise count must fit a database integer, and due-date arithmetic must stay inside the calendar."""
from datetime import date
from typing import Annotated

from pydantic import Field

MAX_RUPEES = 1e11
MIN_DATE, MAX_DATE = date(2000, 1, 1), date(2100, 12, 31)
BoundedDate = Annotated[date, Field(ge=MIN_DATE, le=MAX_DATE)]
