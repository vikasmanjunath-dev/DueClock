"""Bank statement import: CSV text or JSON rows -> credit records ready for matching. Debits are ignored; duplicates are skipped."""
from __future__ import annotations

import csv
import hashlib
import io
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from .limits import MAX_RUPEES
from .metrics import REGISTRY
from .matching import parse_narration
from .store import to_paise
from .tally_parse import parse_amount, parse_tally_date

# Column names as ``_head`` writes them: letters only, currency words and bracketed units dropped. "Deposit Amt.", "Deposit Amount (INR )" and "deposit amount" are one column.
DATE_COLS = ("date", "txndate", "transactiondate", "valuedate", "trandate", "postingdate", "valuedt", "txndt")
NARR_COLS = ("narration", "description", "particulars", "remarks", "transactionremarks", "details")
CREDIT_COLS = ("credit", "creditamount", "creditamt", "deposit", "deposits", "depositamt", "depositamount", "cr", "cramount", "amountcredited")
DEBIT_COLS = ("debit", "debitamount", "debitamt", "withdrawal", "withdrawals", "withdrawalamt", "withdrawalamount", "dr", "dramount", "amountdebited")
REF_COLS = ("utr", "reference", "refno", "ref", "chqrefno", "chequerefno", "referenceno", "chqrefnumber")
AMOUNT_COLS = ("amount", "transactionamount", "txnamount")
DIRECTION_COLS = ("drcr", "crdr", "debitcredit", "creditdebit", "dc", "cd")          # these say which way the money went
TYPE_COLS = ("type", "txntype", "transactiontype")                                    # these may say so, or may say "NEFT"
_HEADER_DATE_HINTS, _HEADER_NARR_HINTS = ("date", "txn dt", "value dt"), ("narration", "description", "particulars", "remarks", "details")
EXTRA_DATE_FORMATS = ("%d/%m/%y", "%d-%m-%y", "%d %b %Y", "%d %b %y", "%d.%m.%Y", "%d.%m.%y", "%Y/%m/%d", "%d/%b/%Y", "%d/%b/%y", "%d %B %Y")
_TIME_OF_DAY = re.compile(r"[ T]\d{1,2}:\d{2}(:\d{2})?(\s*[APap][Mm])?$")          # some banks stamp each line with a time


@dataclass
class ImportResult:
    credits: List[Dict[str, Any]] = field(default_factory=list)
    ignored_debits: int = 0
    errors: List[str] = field(default_factory=list)


def _date(text: Optional[str]) -> Optional[date]:
    text = _TIME_OF_DAY.sub("", (text or "").strip())
    d = parse_tally_date(text)
    if d:
        return d
    for fmt in EXTRA_DATE_FORMATS:
        try:
            return datetime.strptime((text or "").strip(), fmt).date()
        except ValueError:
            continue
    return None


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def dedupe_key(d: date, amount_paise: int, narration: str, utr: Optional[str], nth: int) -> str:
    base = f"{d.isoformat()}|{amount_paise}|{_norm(narration)}|{utr or ''}"
    return hashlib.sha1(base.encode()).hexdigest()[:32] + f"#{nth}"


def _head(name: str) -> str:
    plain = re.sub(r"\(.*?\)", " ", _norm(name))
    return re.sub(r"[^a-z]", "", re.sub(r"\b(inr|rs|in rupees)\b", " ", plain))


def _way(text: Optional[str]) -> Optional[str]:
    """"D" or "C" from a Dr/Cr cell, or from how an amount is written: a minus sign, brackets, or a Dr/Cr suffix. None when nothing says."""
    t = _norm(text or "").strip(". ")
    if not t:
        return None
    if t in ("d", "dr", "debit", "withdrawal") or t.startswith(("-", "(")) or t.endswith("-") or re.search(r"\d\s*dr$", t):
        return "D"
    if t in ("c", "cr", "credit", "deposit") or t.startswith("+") or re.search(r"\d\s*cr$", t):
        return "C"
    return None


def _pick(row: Dict[str, str], names) -> Optional[str]:
    for n in names:
        if n in row and str(row[n]).strip() != "":
            return str(row[n]).strip()
    return None


def parse_rows(rows: List[Dict[str, Any]], source: str = "import") -> ImportResult:
    out = ImportResult()
    seen: Dict[str, int] = {}
    for i, raw in enumerate(rows, start=1):
        row = {_head(str(k)): v for k, v in raw.items() if k is not None}
        d = _date(_pick(row, DATE_COLS))
        narration = _pick(row, NARR_COLS) or ""
        credit_cell, debit_cell, amount_cell = _pick(row, CREDIT_COLS), _pick(row, DEBIT_COLS), _pick(row, AMOUNT_COLS)
        credit = parse_amount(credit_cell) if credit_cell else None
        debit = parse_amount(debit_cell) if debit_cell else None
        if credit and _way(credit_cell) == "D":                                     # a reversal in the deposits column takes money out
            credit, debit = None, debit or credit
        if not credit and not debit and amount_cell:
            said, typed = _pick(row, DIRECTION_COLS), _way(_pick(row, TYPE_COLS))
            way = _way(said) if said else (typed or _way(amount_cell))
            if said and way is None:
                out.errors.append(f"row {i}: could not tell money in from money out ({said[:10]}): not imported")
                continue
            if way == "D":
                debit = parse_amount(amount_cell)
            else:
                credit = parse_amount(amount_cell)
        if d is None:
            if any(str(v).strip() for v in row.values()):
                out.errors.append(f"row {i}: date not understood")
            continue
        if not credit:
            if debit:
                out.ignored_debits += 1
            else:
                out.errors.append(f"row {i}: no credit amount")
            continue
        if not math.isfinite(credit) or credit > MAX_RUPEES:
            REGISTRY.inc("dueclock_refused_amounts_total", {"source": "bank"})
            out.errors.append(f"row {i}: amount too large to be a payment")                  # a typo or an attack: never reaches the database
            continue
        parsed = parse_narration(narration)
        utr = (_pick(row, REF_COLS) or parsed.utr or "").strip() or None
        paise = to_paise(credit)
        base = dedupe_key(d, paise, narration, utr, 0)[:-2]
        seen[base] = seen.get(base, 0) + 1
        out.credits.append({"txn_date": d.isoformat(), "amount_paise": paise, "utr": utr, "narration": narration[:300], "payer_name": parsed.name,
                            "payer_vpa": parsed.vpa, "source": source, "dedupe_key": f"{base}#{seen[base]}"})
    return out


def _is_header(line: str) -> bool:
    """A header has the date and the narration in two different columns; a preamble such as "Account Details as on date ..." has not."""
    try:
        cells = next(csv.reader([line], delimiter=max(",;\t|", key=line.count)), [])
    except csv.Error:
        return False
    names = [_norm(c) for c in cells]
    dates = {i for i, c in enumerate(names) if any(h in c for h in _HEADER_DATE_HINTS) and not re.search(r"\d", c)}
    narrs = {i for i, c in enumerate(names) if any(h in c for h in _HEADER_NARR_HINTS) and not re.search(r"\d", c)}
    return any(i != j for i in dates for j in narrs)


def parse_csv(text: str, source: str = "csv") -> ImportResult:
    """Finds the header row (banks add preamble lines) and reads the rows below it."""
    lines = [ln for ln in text.lstrip("\ufeff").splitlines()]          # Excel saves UTF-8 CSV with a byte-order mark
    start = next((i for i, ln in enumerate(lines) if _is_header(ln)), None)
    if start is None:
        r = ImportResult()
        r.errors.append("no header row with a date and a narration column was found")
        return r
    try:
        rows = [dict(r) for r in csv.DictReader(io.StringIO("\n".join(lines[start:])), delimiter=max(",;\t|", key=lines[start].count))]       # the header row tells the separator
    except csv.Error as e:
        r = ImportResult()
        r.errors.append(f"the file could not be read as CSV ({e}); check for an unclosed quote")
        return r
    return parse_rows(rows, source)


# ---- PDF statements (text layer only; no OCR). Layout differs per bank, so the reader leans on the one thing every statement has: a running balance.
_PDF_DATE = re.compile(r"^\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{1,2}[ \-][A-Za-z]{3}[ \-]\d{2,4})\b")
_PDF_AMT = re.compile(r"(?<![\w/.])(\d{1,3}(?:,\d{2,3})*\.\d{2}|\d+\.\d{2})(?:\s*(Cr|Dr|CR|DR))?(?![\w/])")
_PDF_SKIP = re.compile(r"\b(page \d|statement of account|account (no|number)|customer id|opening balance|closing balance|total|brought forward|carried forward|ifsc|branch)\b", re.I)


def _pdf_money(tok: str) -> float:
    return float(tok.replace(",", ""))


def _pdf_values(line: str, matches) -> List[float]:
    """Each amount with its sign: a minus or a "Dr" makes it negative, which is how an overdrawn balance is written."""
    out = []
    for x in matches:
        minus = line[:x.start()].endswith("-") or line[x.end():x.end() + 1] == "-" or (x.group(2) or "").upper() == "DR"
        out.append(-_pdf_money(x.group(1)) if minus else _pdf_money(x.group(1)))
    return out


def _directions(txns: List[Dict[str, Any]], opening: Optional[float], newest_first: bool) -> List[Optional[str]]:
    """"credit", "debit" or None for each row, from the change in the running balance since the transaction before it in time."""
    out: List[Optional[str]] = [None] * len(txns)
    prev = opening
    for i in (reversed(range(len(txns))) if newest_first else range(len(txns))):
        amts = txns[i]["amts"]
        if len(amts) < 2:
            continue
        balance, rest = amts[-1], [abs(a) for a in amts[:-1] if a]
        amount = rest[-1] if rest else 0.0
        if prev is not None and amount:
            if abs(balance - prev - amount) < 0.011:
                out[i] = "credit"
            elif abs(prev - balance - amount) < 0.011:
                out[i] = "debit"
        prev = balance
    return out


def parse_pdf_text(text: str, source: str = "pdf") -> ImportResult:
    """Reads statement text (one transaction per dated line, balance last). A line is a credit when the balance rose by its amount, a debit when it fell; with no usable
    balance the row is reported and skipped, never guessed. Continuation lines are joined to the narration. Layouts are unverified against real bank PDFs."""
    out = ImportResult()
    opening = None
    m = re.search(r"opening balance([^0-9\-\n]{0,30})(-?)\s*(\d[\d,]*\.\d{2})(-|\s*\(?dr\b)?", text, re.I)
    if m:
        overdrawn = m.group(2) or m.group(4) or re.search(r"\bdr\b", m.group(1), re.I)
        opening = -_pdf_money(m.group(3)) if overdrawn else _pdf_money(m.group(3))
    txns: List[Dict[str, Any]] = []
    for ln in text.splitlines():
        dm = _PDF_DATE.match(ln)
        if dm:
            rest = ln[dm.end():]
            amts = list(_PDF_AMT.finditer(rest))
            if not amts:
                txns.append({"date": dm.group(1), "narr": rest.strip(), "amts": [], "tags": [], "line": ln})
                continue
            narr = rest[:amts[0].start()].strip()
            txns.append({"date": dm.group(1), "narr": re.sub(r"^\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}\s+", "", narr), "amts": _pdf_values(rest, amts), "tags": [(a.group(2) or "").upper() for a in amts], "line": ln})
        elif txns and ln.strip() and not _PDF_SKIP.search(ln) and len(ln) < 160:
            amts = list(_PDF_AMT.finditer(ln))
            if amts and not txns[-1]["amts"]:                      # the amounts sit on the wrapped second line of a transaction
                txns[-1]["narr"] = (txns[-1]["narr"] + " " + ln[:amts[0].start()].strip())[:300].strip()
                txns[-1]["amts"], txns[-1]["tags"] = _pdf_values(ln, amts), [(x.group(2) or "").upper() for x in amts]
            elif amts and not re.search(r"[A-Za-z]", ln) and len(txns[-1]["amts"]) < 3:      # a wrapped line holding only the next amount(s), e.g. the balance
                txns[-1]["amts"] += _pdf_values(ln, amts)
                txns[-1]["tags"] += [(x.group(2) or "").upper() for x in amts]
            elif not amts:
                txns[-1]["narr"] = (txns[-1]["narr"] + " " + ln.strip())[:300]
    # Some banks list the newest line first: the dates say which way to read. When they cannot, the reading that explains more rows wins, and on a tie only rows both agree on are taken.
    forward, backward = _directions(txns, opening, False), _directions(txns, opening, True)
    first, last = (_date(txns[0]["date"]), _date(txns[-1]["date"])) if txns else (None, None)
    if first and last and first != last:
        found = backward if first > last else forward
    else:
        score = sum(d is not None for d in forward) - sum(d is not None for d in backward)
        found = forward if score > 0 else backward if score < 0 else [f if f == b else None for f, b in zip(forward, backward)]
    for i, t in enumerate(txns, start=1):
        if not t["amts"]:
            out.errors.append(f"row {i}: no amount found")
            continue
        if len(t["amts"]) == 1:
            amount = abs(t["amts"][0])
        else:
            rest = [abs(a) for a in t["amts"][:-1] if a]
            amount = rest[-1] if rest else 0.0
        direction = found[i - 1]
        if direction is None and len(t["amts"]) == 1 and t["tags"][0] in ("CR", "DR"):
            direction = "credit" if t["tags"][0] == "CR" else "debit"
        if direction is None:
            out.errors.append(f"row {i}: could not tell credit from debit (no usable balance): not imported")
            continue
        if direction == "debit":
            out.ignored_debits += 1
            continue
        sub = parse_rows([{"date": t["date"], "narration": t["narr"], "credit": f"{amount:.2f}"}], source)
        for c in sub.credits:
            out.credits.append(c)
        out.errors.extend(f"row {i}: {e}" for e in sub.errors)
    # the same dedupe numbering as parse_rows, across the whole statement
    seen: Dict[str, int] = {}
    for c in out.credits:
        base = c["dedupe_key"].rsplit("#", 1)[0]
        seen[base] = seen.get(base, 0) + 1
        c["dedupe_key"] = f"{base}#{seen[base]}"
    return out


def parse_pdf(data: bytes, source: str = "pdf") -> ImportResult:
    """A bank statement PDF with a text layer. Scans (no text) are refused with a plain reason: there is no OCR."""
    from .extract import to_text
    try:
        return parse_pdf_text(to_text(data, "statement.pdf"), source)
    except ValueError as e:
        r = ImportResult()
        r.errors.append(str(e))
        return r
