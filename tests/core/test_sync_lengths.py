"""Field lengths (T-081): invoice numbers, names and contact fields of any length are either stored or reported as row errors, on SQLite and PostgreSQL alike, and they never stop the rest of the batch."""
import pytest

from tests.core.test_reminders import Env, rec


@pytest.mark.parametrize("n", [255, 1_000, 10_000, 200_000])
def test_very_long_text_fields_never_crash_and_never_block_the_other_rows(tmp_path, n):
    e = Env(tmp_path, records=[rec(0, date_="2026-11-01")])
    long = "ब" * n
    batch = [rec(1, date_="2026-11-01"), {**rec(2, date_="2026-11-01"), "invoice_number": "N" * n}, {**rec(3, date_="2026-11-01"), "buyer_name": long},
             {**rec(4, date_="2026-11-01"), "buyer_mobile": "9" * n}, {**rec(5, date_="2026-11-01"), "buyer_email": "a" * n + "@example.com"}, {**rec(6, date_="2026-11-01"), "buyer_gstin": "2" * n},
             {**rec(7, date_="2026-11-01"), "guid": "g" * n}, rec(8, date_="2026-11-01")]
    r = e.sync(batch)
    assert r.status_code == 200, r.text[:200]
    body = r.json()
    stored = e.invoices()
    assert "INV/1" in stored and "INV/8" in stored                                           # the good rows around the bad ones are in
    assert body["inserted"] + len(body["errors"]) == 8, body
    for inv in stored.values():                                                              # whatever was stored can be read back and shown
        assert isinstance(inv["invoice_number"], str)
    assert e.c.get("/v1/invoices?include_paid=true", headers=e.h).status_code == 200
    assert e.c.get("/v1/report", headers=e.h).status_code == 200
