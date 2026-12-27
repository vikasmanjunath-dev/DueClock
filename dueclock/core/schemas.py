"""Request bodies of the /v1 API (pydantic models), shared by api.py and the route modules split out of it."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from .limits import MAX_RUPEES, BoundedDate


class SupplierIn(BaseModel):
    business_name: str
    gstin: Optional[str] = None
    udyam_number: Optional[str] = None
    category: str = "UNKNOWN"
    activity: str = "UNKNOWN"
    udyam_registration_date: Optional[BoundedDate] = None
    upi_vpa: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None


class TallyBatchIn(BaseModel):
    company: str
    debit_ledger: str
    credit_ledger: str
    as_of: Optional[BoundedDate] = None
    confirm: bool = False


class ContactIn(BaseModel):
    email: Optional[str] = None
    preferred_channel: Optional[str] = None
    consent_channels: List[str] = []


class SettlementIn(BaseModel):
    as_of: Optional[BoundedDate] = None
    pay_on: Optional[BoundedDate] = None
    pay_amount: Optional[float] = Field(default=None, le=MAX_RUPEES, allow_inf_nan=False)
    waive_interest_pct: float = 0.0
    early_discount_pct: float = 0.0


class WebhookIn(BaseModel):
    url: str
    events: List[str] = []


class AdjustmentIn(BaseModel):
    kind: str
    date: BoundedDate
    amount: float = Field(le=MAX_RUPEES, ge=-MAX_RUPEES, allow_inf_nan=False)
    note: str = ""


class EvidenceIn(BaseModel):
    kind: str
    filename: str
    content_base64: str
    note: str = ""


class ImpactIn(BaseModel):
    rates: Optional[List[Dict[str, Any]]] = None          # proposed rate rows: effective_from, bank_rate_pct
    rulings: Optional[Dict[str, str]] = None              # proposed rulings, e.g. {"rate_policy": "through_period"}
    as_of: Optional[BoundedDate] = None


class AgreementIn(BaseModel):
    has_written_agreement: bool
    agreed_days: Optional[int] = None


class ContactsImportIn(BaseModel):
    text: str = Field(max_length=500_000)                         # CSV: buyer name, mobile, email
    apply: bool = False                                            # false = preview only
    overwrite: bool = False                                        # replace numbers and emails already on file


class DisputeResolveIn(BaseModel):
    resolved: bool = True
    outcome: Optional[str] = None            # one of disputes.OUTCOMES; optional so older callers keep working
    note: str = ""
    reply: str = ""                          # shown to the buyer on their page


class ImportIn(BaseModel):
    format: str = "csv"                      # csv | rows | pdf
    text: Optional[str] = None
    content_base64: Optional[str] = Field(default=None, max_length=8_000_000)      # pdf: a bank statement with a text layer (no OCR)
    rows: Optional[List[Dict[str, Any]]] = None


class AllocationIn(BaseModel):
    invoice_id: str
    amount: float = Field(le=MAX_RUPEES, ge=-MAX_RUPEES, allow_inf_nan=False)


class ManualIn(BaseModel):
    allocations: List[AllocationIn]
    in_tally: Optional[bool] = None          # is this money already in Tally? Left out: only an exact receipt amount counts


class ConfirmIn(BaseModel):
    in_tally: Optional[bool] = None


class OptInIn(BaseModel):
    source: str


class LanguageIn(BaseModel):
    language: str


class SyncIn(BaseModel):
    connector_version: str
    tally_version: Optional[str] = None
    os: Optional[str] = None
    records: List[Dict[str, Any]]
