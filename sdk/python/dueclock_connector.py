"""DueClock connector SDK (F-040): the record contract, a CSV mapper, a conformance suite and the upload call, in one file with no dependency on DueClock itself.

A connector is anything that can produce receivable records from an accounting system. Write ``fetch()`` (read-only!), run ``conformance()`` until every
check passes, then ``sync()``. DueClock never writes back to your accounting system, and a connector must not either.

    class MyErp(Connector):
        name = "my-erp"
        def fetch(self):
            for row in my_erp_query("SELECT ..."):
                yield {"invoice_number": row.no, "invoice_date": row.date.isoformat(), "buyer_name": row.party, "amount": row.total, "pending_amount": row.due}

    report = conformance(MyErp())
    assert report.ok, report.text()

Command line, for a CSV or spreadsheet export:  python dueclock_connector.py check export.csv mapping.json
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

MAX_RECORDS = 5000
REQUIRED = ("invoice_number", "invoice_date", "buyer_name", "amount", "pending_amount")
OPTIONAL = ("guid", "delivery_date", "buyer_gstin", "buyer_mobile", "buyer_email", "agreed_credit_days", "amount_known")
FIELDS = REQUIRED + OPTIONAL
_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GSTIN = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _iso(v: Any) -> Optional[date]:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


def gstin_ok(g: str) -> bool:
    g = g.strip().upper()
    if not _GSTIN.match(g):
        return False
    t = 0
    for i, ch in enumerate(g[:14]):
        p = _ALPHABET.index(ch) * (1 if i % 2 == 0 else 2)
        t += p // 36 + p % 36
    return _ALPHABET[(36 - t % 36) % 36] == g[14]


def validate_record(r: Dict[str, Any]) -> List[str]:
    """Problems with one record against the contract (empty list: valid). Mirrors what the server accepts, so a clean result here means the sync takes it."""
    errs: List[str] = []
    for f in REQUIRED:
        if r.get(f) in (None, ""):
            errs.append(f"{f} is required")
    if errs:
        return errs
    if not str(r["invoice_number"]).strip() or not str(r["buyer_name"]).strip():
        errs.append("invoice_number and buyer_name must not be blank")
    if _iso(r["invoice_date"]) is None:
        errs.append("invoice_date must be a date as YYYY-MM-DD")
    if r.get("delivery_date") not in (None, "") and _iso(r["delivery_date"]) is None:
        errs.append("delivery_date must be a date as YYYY-MM-DD")
    try:
        amount, pending = float(r["amount"]), float(r["pending_amount"])
        if not amount > 0:
            errs.append("amount must be greater than 0")
        if pending < 0:
            errs.append("pending_amount must not be negative")
    except (TypeError, ValueError):
        errs.append("amount and pending_amount must be numbers")
    days = r.get("agreed_credit_days", 0)
    try:
        if not 0 <= int(days or 0) <= 3650:
            errs.append("agreed_credit_days must be between 0 and 3650")
    except (TypeError, ValueError):
        errs.append("agreed_credit_days must be a whole number")
    unknown = set(r) - set(FIELDS)
    if unknown:
        errs.append("unknown field(s) ignored by the server: " + ", ".join(sorted(unknown)))
    return errs


def record_key(r: Dict[str, Any]) -> str:
    """The identity DueClock uses for a record: guid when given, else invoice number + buyer + date. A key that changes between runs duplicates the invoice."""
    if r.get("guid"):
        return str(r["guid"]).strip()
    return f"{str(r.get('invoice_number', '')).strip().lower()}|{' '.join(str(r.get('buyer_name', '')).lower().split())}|{r.get('invoice_date')}"


class Connector:
    """Subclass and implement ``fetch``. Keep it read-only: never write to the accounting system."""
    name = "connector"
    version = "0.1"
    read_only = True

    def fetch(self) -> Iterable[Dict[str, Any]]:
        raise NotImplementedError

    def records(self) -> List[Dict[str, Any]]:
        return [dict(r) for r in self.fetch()]


# ---- CSV / spreadsheet export mapper
def parse_amount(text: Any) -> Optional[float]:
    s = re.sub(r"(?i)rs\.?|inr|₹|,|\s", "", str(text if text is not None else ""))
    credit = s.lower().endswith("cr")
    if s.lower().endswith(("cr", "dr")):
        s = s[:-2]
    neg = credit or s.startswith("-") or s.endswith("-") or s.startswith("(") and s.endswith(")")
    s = s.strip("()-")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def parse_date(text: Any, formats: Iterable[str]) -> Optional[str]:
    s = str(text or "").strip()
    for f in formats:
        try:
            return datetime.strptime(s, f).date().isoformat()
        except ValueError:
            continue
    return None


class CsvMapper(Connector):
    """Maps the columns of any CSV export to the contract. ``mapping``: {"invoice_number": "Bill No", "invoice_date": "Bill Date", ...} (column headers);
    ``date_formats``: strptime formats tried in order (default day-first, then ISO). Rows that cannot be mapped are kept in ``self.rejected`` with the reason, never dropped silently."""
    name = "csv-mapper"

    def __init__(self, text: str, mapping: Dict[str, str], date_formats: Iterable[str] = ("%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%Y-%m-%d"), pending_from_paid: Optional[str] = None):
        self.text, self.mapping, self.formats, self.paid_col = text, dict(mapping), tuple(date_formats), pending_from_paid
        self.rejected: List[Dict[str, Any]] = []

    def fetch(self) -> Iterator[Dict[str, Any]]:
        self.rejected = []
        rows = csv.DictReader(io.StringIO(self.text))
        for n, row in enumerate(rows, start=2):
            g = lambda f: (row.get(self.mapping.get(f, ""), "") or "").strip()
            if not any(str(v or "").strip() for v in row.values()):
                continue
            rec: Dict[str, Any] = {"invoice_number": g("invoice_number"), "buyer_name": g("buyer_name"), "invoice_date": parse_date(g("invoice_date"), self.formats) or g("invoice_date")}
            amount = parse_amount(g("amount"))
            pending = parse_amount(g("pending_amount")) if self.mapping.get("pending_amount") and g("pending_amount") != "" else None
            if pending is None and self.paid_col and amount is not None:
                paid = abs(parse_amount(row.get(self.paid_col, "") or 0) or 0.0)          # a receipt is often written "500 Cr"
                pending = max(0.0, amount - paid)
            if pending is None:
                pending = amount
            rec["amount"], rec["pending_amount"] = amount, (min(pending, amount) if amount is not None and pending is not None else pending)
            if g("delivery_date"):
                rec["delivery_date"] = parse_date(g("delivery_date"), self.formats) or g("delivery_date")
            for f in ("guid", "buyer_gstin", "buyer_mobile", "buyer_email"):
                if g(f):
                    rec[f] = g(f)
            if g("agreed_credit_days"):
                m = re.search(r"\d+", g("agreed_credit_days"))
                rec["agreed_credit_days"] = int(m.group()) if m else 0
            problems = validate_record(rec)
            if problems:
                self.rejected.append({"row": n, "problems": problems})
                continue
            yield rec


# ---- column detection: a second way into the contract for exports from other accounting tools (header names below are typical, not verified against each tool)
SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "pending_amount": ("pending amount", "outstanding amount", "outstanding", "balance due", "bal due", "balance", "pending", "amount due", "due amount", "closing balance"),
    "delivery_date": ("delivery date", "dispatch date", "date of supply"),
    "invoice_number": ("invoice no", "invoice number", "invoice", "bill no", "bill number", "voucher no", "vch no", "vch no.", "doc no", "inv no", "ref no", "reference no"),
    "invoice_date": ("invoice date", "bill date", "voucher date", "vch date", "doc date", "inv date", "date"),
    "buyer_gstin": ("gstin", "gst no", "gstin uin", "customer gstin", "party gstin", "gst number", "gst identification number"),
    "buyer_mobile": ("mobile", "mobile no", "phone", "phone no", "contact no", "contact number"),
    "buyer_email": ("email", "e mail", "email id", "email address"),
    "agreed_credit_days": ("credit days", "credit period", "payment terms", "due days", "terms"),
    "buyer_name": ("party name", "customer name", "customer", "party", "buyer name", "buyer", "account name", "ledger name", "client", "name"),
    "amount": ("invoice amount", "bill amount", "invoice total", "grand total", "gross amount", "net amount", "amount", "total", "debit"),
}
PAID_SYNONYMS = ("amount received", "received", "paid amount", "paid", "settled", "receipt")
_GENERIC = {"date", "name", "total", "amount", "party", "balance", "pending", "terms", "invoice", "customer", "client", "buyer", "debit", "received", "paid", "receipt", "settled", "phone", "mobile", "email"}


def _norm_header(h: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (h or "").lower()).split())


def detect_columns(headers: Iterable[str]) -> Dict[str, Any]:
    """{'mapping': {field: header}, 'paid_column': header|None, 'unmatched': [headers], 'missing_required': [fields]}. Exact header wording wins, then a header that starts or ends with
    the wording; generic words (date, name, amount) must match exactly. Each header is used once. Nothing is guessed beyond these rules: what cannot be matched is listed."""
    heads = [h for h in headers if h and h.strip()]
    norm = {h: _norm_header(h) for h in heads}
    used: set = set()
    mapping: Dict[str, str] = {}

    def best(words: Tuple[str, ...]) -> Optional[str]:
        cands = []
        for h, n in norm.items():
            if h in used:
                continue
            for rank, w in enumerate(words):
                if n == w:
                    cands.append((0, rank, h))
                elif w not in _GENERIC and (n.startswith(w + " ") or n.endswith(" " + w)):
                    cands.append((1, rank, h))
        return min(cands)[2] if cands else None

    for name, words in SYNONYMS.items():
        h = best(words)
        if h:
            mapping[name] = h
            used.add(h)
    paid = best(PAID_SYNONYMS) if "pending_amount" not in mapping else None
    if paid:
        used.add(paid)
    return {"mapping": mapping, "paid_column": paid, "unmatched": [h for h in heads if h not in used],
            "missing_required": [f for f in REQUIRED if f not in mapping and not (f == "pending_amount" and paid)]}


def auto_mapper(text: str, date_formats: Iterable[str] = ("%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%Y-%m-%d")) -> "CsvMapper":
    """A CsvMapper with columns detected from the first row's headers. Raises ValueError naming the fields it could not find and the headers it saw."""
    first = next(csv.reader(io.StringIO(text)), [])
    d = detect_columns(first)
    if d["missing_required"]:
        raise ValueError(f"could not find column(s) for {', '.join(d['missing_required'])}; headers seen: {', '.join(h for h in first if h.strip())}")
    m = CsvMapper(text, d["mapping"], date_formats, pending_from_paid=d["paid_column"])
    m.detected = d
    return m


# ---- conformance
@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""
    warning: bool = False      # a warning does not fail the suite


@dataclass
class Report:
    checks: List[Check] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.ok or c.warning for c in self.checks)

    def text(self) -> str:
        return "\n".join(f"{'PASS' if c.ok else ('WARN' if c.warning else 'FAIL')}  {c.name}" + (f": {c.detail}" if c.detail else "") for c in self.checks)


def conformance(conn: Connector, today: Optional[date] = None) -> Report:
    """Run the checks a connector must pass before it touches a customer's data. Fetches twice to prove the keys are stable."""
    today = today or date.today()
    rep = Report()
    add = lambda name, ok, detail="", warning=False: rep.checks.append(Check(name, ok, detail, warning and not ok))
    add("declares itself read-only", getattr(conn, "read_only", False) is True, "set read_only = True and never write to the source system")
    try:
        first, second = conn.records(), conn.records()
    except Exception as e:                                                       # noqa: BLE001 - a crashing fetch is a failed check
        add("fetch runs without an error", False, f"{type(e).__name__}: {str(e)[:120]}")
        return rep
    add("fetch runs without an error", True)
    add("returns at least one record", bool(first), "a connector that returns nothing cannot be tested")
    add(f"at most {MAX_RECORDS} records per run", len(first) <= MAX_RECORDS, f"{len(first)} records; split into several syncs")
    bad = [(i, validate_record(r)) for i, r in enumerate(first) if validate_record(r)]
    add("every record follows the contract", not bad, "; ".join(f"record {i}: {', '.join(e)}" for i, e in bad[:3]) + (f" (+{len(bad) - 3} more)" if len(bad) > 3 else ""))
    ok_recs = [r for r in first if not validate_record(r)]
    over = [r for r in ok_recs if float(r["pending_amount"]) > float(r["amount"]) + 0.005]
    add("pending is never more than the invoice amount", not over, f"{len(over)} record(s); the server caps it, but it usually means the wrong column")
    keys = [record_key(r) for r in ok_recs]
    dup = {k for k in keys if keys.count(k) > 1}
    add("every record has its own key", not dup, f"duplicated: {', '.join(sorted(dup)[:3])}")
    add("keys are the same on a second fetch", {record_key(r) for r in second if not validate_record(r)} == set(keys), "a changing key creates duplicate invoices; give each record a stable guid")
    add("no invoice is dated in the future", not [r for r in ok_recs if _iso(r["invoice_date"]) > today + timedelta(days=1)], "", warning=True)
    add("amounts have at most 2 decimals", not [r for r in ok_recs if round(float(r["amount"]), 2) != float(r["amount"]) or round(float(r["pending_amount"]), 2) != float(r["pending_amount"])], "round to paise", warning=True)
    add("text has no control characters", not [r for r in ok_recs if any(isinstance(v, str) and _CONTROL.search(v) for v in r.values())], "", warning=True)
    gs = [r["buyer_gstin"] for r in ok_recs if r.get("buyer_gstin") and not gstin_ok(r["buyer_gstin"])]
    add("buyer GSTINs pass the checksum", not gs, f"{len(gs)} invalid, e.g. {gs[0] if gs else ''}", warning=True)
    add("a stable guid is given", all(r.get("guid") for r in ok_recs), "without one DueClock derives the key from number, buyer and date; a corrected invoice number then looks like a new invoice", warning=True)
    return rep


def sync(http: Any, base_url: str, api_key: str, conn: Connector) -> Dict[str, Any]:
    """Upload ``conn``'s records with a connector-scope key. ``http`` is an httpx.Client (or anything with .post). Raises on a non-200 answer."""
    recs = conn.records()
    totals: Dict[str, Any] = {"inserted": 0, "updated": 0, "unchanged": 0, "errors": []}
    for i in range(0, max(len(recs), 1), MAX_RECORDS):
        r = http.post(base_url.rstrip("/") + "/v1/connector/sync", json={"connector_version": f"{conn.name}/{conn.version}", "records": recs[i:i + MAX_RECORDS]}, headers={"X-API-Key": api_key})
        if r.status_code != 200:
            raise RuntimeError(f"sync failed: HTTP {r.status_code} {r.text[:200]}")
        body = r.json()
        for k in ("inserted", "updated", "unchanged"):
            totals[k] += int(body.get(k, 0))
        totals["errors"] += body.get("errors", [])
    return totals


def main(argv: List[str]) -> int:
    if argv[1:2] != ["check"] or len(argv) not in (3, 4):
        print("usage: python dueclock_connector.py check export.csv [mapping.json]   (without a mapping file the columns are detected from the headers)", file=sys.stderr)
        return 2
    text = open(argv[2], encoding="utf-8-sig").read()
    try:
        conn = CsvMapper(text, json.load(open(argv[3], encoding="utf-8"))) if len(argv) == 4 else auto_mapper(text)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    if len(argv) == 3:
        d = conn.detected
        print("detected:", ", ".join(f"{f} <- {h}" for f, h in d["mapping"].items()) + (f", pending = amount - {d['paid_column']}" if d["paid_column"] else ""), "| not used:", ", ".join(d["unmatched"]) or "none")
    rep = conformance(conn)
    print(rep.text())
    for rj in conn.rejected[:20]:
        print(f"row {rj['row']}: {', '.join(rj['problems'])}")
    return 0 if rep.ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
