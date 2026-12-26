"""Tally voucher files for the accountant to import by hand (F-042).

DueClock never connects to Tally to write: the connector stays read-only by construction (it refuses any request that could change data) and this module
imports nothing from it and makes no network call. It only produces a file. The accountant reads the dry-run list, imports the file on a TEST COMPANY first,
and imports it into the live books only if they agree; the reversal file deletes exactly the vouchers of one batch. The mode is off unless
DUECLOCK_TALLY_EXPORT=1. Which ledgers to use, and whether to book statutory interest at all (accrual, on receipt, or not at all), is an accounting decision for the
business's accountant: DueClock proposes the amounts it computed and names no treatment. The voucher XML follows Tally's published import format but has NOT been
imported into a real TallyPrime yet: that acceptance test is open.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Sequence
from xml.sax.saxutils import escape

MIN_PAISE = 100                                           # never propose a voucher under one rupee
_NAME = re.compile(r"^[\w .,&()/'-]{1,100}$")


def enabled(env: Any) -> bool:
    return str(env.get("DUECLOCK_TALLY_EXPORT", "")).lower() in ("1", "true", "yes")


def check_names(company: str, dr: str, cr: str) -> None:
    for label, v in (("company", company), ("debit ledger", dr), ("credit ledger", cr)):
        if not v or not _NAME.match(v):
            raise ValueError(f"{label}: use 1 to 100 letters, digits, spaces and . , & ( ) / ' -")
    if dr.strip().lower() == cr.strip().lower():
        raise ValueError("the debit and credit ledgers must be different")


def propose(views: Sequence[Dict[str, Any]], already_paise: Dict[str, int], as_of: str) -> List[Dict[str, Any]]:
    """One row per invoice that has computed interest not yet handed over: the new amount only (computed total minus what earlier, un-reversed batches carried)."""
    out = []
    for v in sorted(views, key=lambda x: (x["buyer_name"], x["invoice_number"])):
        total = int(round(float(v["clock"]["interest"]) * 100))
        delta = total - int(already_paise.get(v["id"], 0))
        if v["outstanding"] > 0 and delta >= MIN_PAISE:
            out.append({"invoice_id": v["id"], "invoice_number": v["invoice_number"], "buyer": v["buyer_name"], "amount_paise": delta, "computed_total_paise": total,
                        "already_paise": int(already_paise.get(v["id"], 0)), "date": as_of, "rule": v["clock"].get("coverage", "")})
    return out


def remote_id(batch_id: str, invoice_id: str) -> str:
    return "dueclock-" + hashlib.sha256(f"{batch_id}:{invoice_id}".encode()).hexdigest()[:24]


def _head(company: str) -> str:
    return ("<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Import</TALLYREQUEST><TYPE>Data</TYPE><ID>Vouchers</ID></HEADER><BODY><IMPORTDATA><REQUESTDESC>"
            f"<REPORTNAME>Vouchers</REPORTNAME><STATICVARIABLES><SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY></STATICVARIABLES></REQUESTDESC><REQUESTDATA>")


_TAIL = "</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>"


def _d(iso: str) -> str:
    return iso.replace("-", "")


def create_xml(batch: Dict[str, Any]) -> str:
    """Journal vouchers: debit one ledger, credit another, one voucher per invoice, each with a stable remote id so the reversal can find it."""
    parts = [_head(batch["company"])]
    for r in batch["rows"]:
        amt = f"{r['amount_paise'] / 100:.2f}"
        narr = escape(f"Interest on delayed payment, invoice {r['invoice_number']} ({r['buyer']}), computed by DueClock as of {batch['as_of']} for review. Batch {batch['id'][:8]}.")
        parts.append(
            f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><VOUCHER REMOTEID="{r["remote_id"]}" VCHTYPE="Journal" ACTION="Create"><DATE>{_d(r["voucher_date"])}</DATE>'
            f'<VOUCHERTYPENAME>Journal</VOUCHERTYPENAME><REFERENCE>{escape(r["invoice_number"])}</REFERENCE><NARRATION>{narr}</NARRATION>'
            f'<ALLLEDGERENTRIES.LIST><LEDGERNAME>{escape(batch["dr_ledger"])}</LEDGERNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE><AMOUNT>-{amt}</AMOUNT></ALLLEDGERENTRIES.LIST>'
            f'<ALLLEDGERENTRIES.LIST><LEDGERNAME>{escape(batch["cr_ledger"])}</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>{amt}</AMOUNT></ALLLEDGERENTRIES.LIST>'
            "</VOUCHER></TALLYMESSAGE>")
    parts.append(_TAIL)
    return "".join(parts)


def reverse_xml(batch: Dict[str, Any]) -> str:
    """Deletes exactly the vouchers this batch created, by remote id; touches nothing else."""
    parts = [_head(batch["company"])]
    for r in batch["rows"]:
        parts.append(f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><VOUCHER REMOTEID="{r["remote_id"]}" VCHTYPE="Journal" ACTION="Delete"><DATE>{_d(r["voucher_date"])}</DATE>'
                     '<VOUCHERTYPENAME>Journal</VOUCHERTYPENAME></VOUCHER></TALLYMESSAGE>')
    parts.append(_TAIL)
    return "".join(parts)
