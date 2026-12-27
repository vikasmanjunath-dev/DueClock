# Connector SDK

Write a connector for any accounting system in one file: `sdk/python/dueclock_connector.py` (no dependency on DueClock, copy it anywhere).

## The contract
One record per receivable invoice. Required: `invoice_number`, `invoice_date` (YYYY-MM-DD), `buyer_name`, `amount` (more than 0), `pending_amount` (0 or more). Optional: `guid` (stable id in the source system), `delivery_date`, `buyer_gstin`, `buyer_mobile`, `buyer_email`, `agreed_credit_days` (0 to 3650), `amount_known`. At most 5,000 records per upload; `sync()` splits larger sets.

DueClock identifies a record by `guid` when given, else by invoice number, buyer and date. **Give every record a stable `guid`**: if the key changes between runs, a corrected invoice appears as a new invoice.

## Write one
```python
from dueclock_connector import Connector, conformance, sync
class MyErp(Connector):
    name = "my-erp"
    def fetch(self):                      # read-only: never write to the source system
        for row in query():
            yield {"guid": row.id, "invoice_number": row.no, "invoice_date": row.date.isoformat(),
                   "buyer_name": row.party, "amount": row.total, "pending_amount": row.due}
report = conformance(MyErp()); print(report.text()); assert report.ok
sync(httpx.Client(), "https://your-host", "dc_connector_key", MyErp())
```
Use a key with scope `connector` (it can only upload).

## Conformance checks
Fails: not declared read-only; fetch raises; no records; more than 5,000; any record breaks the contract; pending above the amount; duplicate keys; keys differ on a second fetch. Warns only: future-dated invoices, more than 2 decimals, control characters, GSTIN checksum, no `guid`.

## A spreadsheet or CSV export, no code
`CsvMapper(text, mapping)` maps column headers to the contract (Indian dates day-first, `Rs`, `₹` and lakh commas, `(1,500)` negatives, pending from a "received" column). Rejected rows are kept with the reason:
```
python sdk/python/dueclock_connector.py check export.csv mapping.json
```
`mapping.json`: `{"invoice_number": "Bill No", "invoice_date": "Bill Date", "buyer_name": "Party", "amount": "Total"}`.

## Limits
A contract test keeps the SDK's rules identical to the server's (`tests/core/test_connector_sdk.py`). Only Tally has a production connector; no other system's connector has been written or tried.

## Reading without re-downloading
The Python and JavaScript API clients remember the `ETag` of the last 100 reads and send it back as `If-None-Match`. An unchanged answer is a `304` with no body, and the client returns the copy it kept, so callers need no code for it. Other clients can do the same on `GET /v1/invoices` and `GET /v1/invoices/{id}`.
