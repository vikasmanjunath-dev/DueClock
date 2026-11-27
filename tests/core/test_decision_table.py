"""Statutory rules as a plain table a reviewer can read and edit: tests/core/decision_table_due_days.csv.
Each row is a case; this test holds the engine to every row. Change a rule by changing the table (with the reviewer's initials in the commit)."""
import csv
import os
from datetime import date, timedelta

import pytest

from dueclock.core.clock import InvoiceFacts, SupplierFacts, evaluate
from dueclock.core.rates import RateEntry, RateTable
from dueclock.core.rulings import Rulings

PATH = os.path.join(os.path.dirname(__file__), "decision_table_due_days.csv")
ROWS = list(csv.DictReader(open(PATH, encoding="utf-8")))
T = RateTable([RateEntry(date(2020, 1, 1), 6.0, True)], date(2027, 3, 1))


def test_table_covers_every_category_and_activity_at_least_once():
    assert {r["category"] for r in ROWS} == {"MICRO", "SMALL", "MEDIUM", "LARGE", "UNKNOWN"} and {r["activity"] for r in ROWS} == {"MANUFACTURING", "SERVICES", "TRADING", "UNKNOWN"}


@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"{r['category']}-{r['activity']}-{r['written_agreement']}-{r['agreed_days']}")
def test_engine_follows_the_table(row):
    base = date(2027, 1, 1)
    r = evaluate(InvoiceFacts(base, 1000.0, base, None, row["written_agreement"] == "yes", int(row["agreed_days"])),
                 SupplierFacts(row["category"], row["activity"], date(2020, 1, 1)), base + timedelta(days=100), T, rulings=Rulings())
    assert r.coverage == row["coverage"] and r.effective_days == int(row["days_to_pay"]) and r.due_date == base + timedelta(days=int(row["days_to_pay"]))
