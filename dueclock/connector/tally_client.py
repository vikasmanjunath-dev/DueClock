"""Read-only client for TallyPrime's local HTTP XML interface (default port 9000).

Safety: every request passes ``assert_read_only`` before it is sent. Only Export requests are allowed;
anything that could create, alter or delete data raises ``ReadOnlyViolation``. [Request shapes are
unverified on a real TallyPrime: confirm in the Tally spike (TEC-01).]
"""
from __future__ import annotations

import codecs
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import List, Optional
from xml.sax.saxutils import escape

import httpx

from dueclock.core.tally_parse import ParseResult, parse_tally_response

ALLOWED_REQUESTS = {"export", "export data", "export collection"}
FORBIDDEN_TAGS = {"IMPORTDATA", "REQUESTDATA", "TALLYMESSAGE"}


class ReadOnlyViolation(Exception):
    """A request that could change Tally data was refused."""


class TallyError(Exception):
    pass


def assert_read_only(xml: str) -> None:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ReadOnlyViolation(f"unparseable request refused: {e}")
    kind = (root.findtext(".//TALLYREQUEST") or "").strip().lower()
    if kind not in ALLOWED_REQUESTS:
        raise ReadOnlyViolation(f"request type '{kind or 'missing'}' is not an export")
    for el in root.iter():
        if el.tag.upper() in FORBIDDEN_TAGS:
            raise ReadOnlyViolation(f"forbidden element {el.tag}")
        if any(a.upper() == "ACTION" for a in el.attrib):
            raise ReadOnlyViolation("ACTION attribute (create/alter/delete) refused")


def _env(report_id: str, company: Optional[str], kind: str = "Data", explode: bool = True) -> str:
    comp = f"<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>" if company else ""
    ex = "<EXPLODEFLAG>Yes</EXPLODEFLAG>" if explode else ""
    return (
        f"<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>{kind}</TYPE>"
        f"<ID>{escape(report_id)}</ID></HEADER><BODY><DESC><STATICVARIABLES>"
        f"<SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>{comp}{ex}"
        "</STATICVARIABLES></DESC></BODY></ENVELOPE>"
    )


# Request shapes are written from Tally's documented envelope (Export / Data or Collection / <ID>), not yet confirmed on a real TallyPrime.
# `tally-check` tries each variant against the real Tally and records the one that works in the config (`tally_profile`).
BILLS_VARIANTS = ("data_explode", "data_plain")
COMPANY_VARIANTS = ("tdl", "data", "collection", "collection_company")


def bills_receivable_request(company: Optional[str] = None, variant: str = "data_explode") -> str:
    if variant not in BILLS_VARIANTS:
        raise ValueError(f"unknown bills request variant '{variant}'")
    return _env("Bills Receivable", company, "Data", explode=(variant == "data_explode"))


_COMPANIES_TDL = (
    "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>DueClockCompanies</ID></HEADER>"
    "<BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT></STATICVARIABLES>"
    '<TDL><TDLMESSAGE><COLLECTION NAME="DueClockCompanies" ISMODIFY="No"><TYPE>Company</TYPE><FETCH>NAME</FETCH></COLLECTION></TDLMESSAGE></TDL>'
    "</DESC></BODY></ENVELOPE>"
)


def companies_request(variant: str = "tdl") -> str:
    # Real TallyPrime 7.2: "List of Companies" is not a report, and a bare Collection export of "Company" returns only a schema (TXT-1 placeholders). A TDL collection is needed.
    if variant == "tdl":
        return _COMPANIES_TDL
    if variant == "data":
        return _env("List of Companies", None, "Data", explode=False)
    if variant == "collection":
        return _env("List of Companies", None, "Collection", explode=False)
    if variant == "collection_company":
        return _env("Company", None, "Collection", explode=False)
    raise ValueError(f"unknown company request variant '{variant}'")


# The company open in Tally right now, so that bills of two companies are never compared with each other. [Unverified on a real TallyPrime; if it gives no single name, the list of loaded companies is used.]
_CURRENT_COMPANY_TDL = _COMPANIES_TDL.replace("DueClockCompanies", "DueClockCurrentCompany").replace(
    "<FETCH>NAME</FETCH></COLLECTION>", '<FETCH>NAME</FETCH><FILTER>DueClockIsCurrent</FILTER></COLLECTION><SYSTEM TYPE="Formulae" NAME="DueClockIsCurrent">$Name = ##SVCurrentCompany</SYSTEM>')


def _names(xml: str) -> List[str]:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    for tag in ("COMPANYNAME", "NAME"):
        names = [e.text.strip() for e in root.iter(tag) if e.text and e.text.strip() and not _PLACEHOLDER.match(e.text.strip())]
        if names:
            return list(dict.fromkeys(names))
    return []


def is_empty_report(xml: str) -> bool:
    """Only a bare, well-formed <ENVELOPE></ENVELOPE> counts as "no bills". Anything else inside it (an error, an unknown shape) does not."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return False
    return root.tag == "ENVELOPE" and len(root) == 0 and not root.attrib and not (root.text or "").strip()


def custom_request(template: str, company: Optional[str]) -> str:
    """A request written on site when none of the built-in variants works. ``{company}`` is replaced by the escaped company name (or removed)."""
    return template.replace("{company}", escape(company) if company else "")


_PLACEHOLDER = re.compile(r"^(TXT|NUM|DT|AMT)-\d+$")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]|&#(?:[0-8]|1[1-2]|1[4-9]|2\d|3[01]);")


def _as_cp1252(e: UnicodeDecodeError):
    return e.object[e.start:e.end].decode("cp1252", errors="replace"), e.end


codecs.register_error("dueclock_cp1252", _as_cp1252)


def decode_response(raw: bytes) -> str:
    """Tally replies in UTF-8 or UTF-16 and can contain control characters that break XML parsers."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    elif b"\x00" in raw:                                   # UTF-16 without a byte-order mark
        text = raw.decode("utf-16", errors="replace")
    else:
        text = raw.decode("utf-8", errors="dueclock_cp1252")          # a stray Windows-1252 byte is one character, not a failed sync
    return _CTRL.sub("", text.lstrip("﻿"))


@dataclass
class ProbeResult:
    running: bool
    product: str = "unknown"          # TallyPrime | Tally.ERP 9 | unknown
    message: str = ""


class TallyClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 9000, timeout: float = 20.0, http: Optional[httpx.Client] = None,
                 profile: Optional[dict] = None, bills_template: Optional[str] = None):
        self.base_url = f"http://{host}:{port}"
        self.http = http or httpx.Client(timeout=timeout)
        self.profile = dict(profile or {})
        self.bills_template = bills_template

    def probe(self) -> ProbeResult:
        try:
            r = self.http.get(self.base_url)
        except httpx.HTTPError as e:
            return ProbeResult(False, "unknown", f"not reachable: {type(e).__name__}")
        text = decode_response(r.content).strip()
        low = text.lower()
        if "tallyprime" in low:
            product = "TallyPrime"
        elif "tally.erp" in low:
            product = "Tally.ERP 9"
        else:
            product = "unknown"
        return ProbeResult("running" in low or product != "unknown", product, text[:120])

    def post(self, xml: str) -> str:
        assert_read_only(xml)
        try:
            r = self.http.post(self.base_url, content=xml.encode("utf-8"), headers={"Content-Type": "text/xml; charset=utf-8"})
        except httpx.HTTPError as e:
            raise TallyError(f"Tally request failed: {type(e).__name__}") from e
        if r.status_code != 200:
            raise TallyError(f"Tally returned HTTP {r.status_code}")
        return decode_response(r.content)

    def list_companies(self) -> List[str]:
        return _names(self.post(companies_request(self.profile.get("companies", "tdl"))))

    def current_company(self) -> Optional[str]:
        """The name of the company open in Tally, or None when it cannot be told."""
        try:
            names = _names(self.post(_CURRENT_COMPANY_TDL))
            if len(names) != 1:
                names = self.list_companies()
        except TallyError:
            return None
        return names[0] if len(names) == 1 else None

    def fetch_bills(self, company: Optional[str] = None) -> ParseResult:
        if self.bills_template:
            xml = self.post(custom_request(self.bills_template, company))
        else:
            xml = self.post(bills_receivable_request(company, self.profile.get("bills", "data_explode")))
        if is_empty_report(xml):
            return ParseResult(empty_report=True)
        return parse_tally_response(xml)
