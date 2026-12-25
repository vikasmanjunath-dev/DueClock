"""RBI Bank Rate checker and confirmation workflow (F-002).

Nothing here changes the rates the engine uses by itself:
- ``check`` reads the Bank Rate shown on RBI's home page and compares it with the newest row of the table. It only reports.
- ``confirm`` is the human step: a named person supplies the effective date, the rate and the RBI source (URL or circular); the row is
  written as confirmed into a rates file that the engine uses when DUECLOCK_RATES_FILE points at it.

    python -m dueclock.core.rate_feed check   [--url URL | --html FILE]
    python -m dueclock.core.rate_feed export  rates.json
    python -m dueclock.core.rate_feed confirm rates.json --date 2026-10-07 --rate 5.75 --source "RBI press release ..." --url https://... --by "Name"
    python -m dueclock.core.rate_feed verify  rates.json --through 2026-11-19 --by "Name"     # nothing changed since the last row
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import date
from typing import Dict, Optional

from .rates import RateEntry, RateTable

RBI_HOME = "https://www.rbi.org.in/home.aspx"
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_BANK = re.compile(r"(?<![A-Za-z])Bank\s*Rate\s*:?\s*(\d{1,2}(?:\.\d{1,2})?)\s*%", re.I)
_REPO = re.compile(r"Policy\s*Repo\s*Rate\s*:?\s*(\d{1,2}(?:\.\d{1,2})?)\s*%", re.I)


@dataclass
class Observation:
    bank_rate: Optional[float]
    repo_rate: Optional[float]
    sane: bool          # Bank Rate = repo + 0.25 since 2016; a mismatch means the page text was misread
    note: str = ""


def _ist_today() -> date:
    """The Indian calendar date (the server's own date is UTC on most hosts, a day behind in India for 5.5 hours each evening)."""
    from datetime import datetime, timedelta, timezone
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


def parse_rbi_home(html: str) -> Observation:
    text = _WS.sub(" ", _TAG.sub(" ", html))
    b, r = _BANK.search(text), _REPO.search(text)
    bank, repo = (float(b.group(1)) if b else None), (float(r.group(1)) if r else None)
    if bank is None:
        return Observation(None, repo, False, "Bank Rate not found on the page: RBI changed its layout or the page did not load")
    sane = repo is None or abs(bank - (repo + 0.25)) < 1e-9
    return Observation(bank, repo, sane, "" if sane else f"Bank Rate {bank} is not repo {repo} + 0.25; treat the reading as unreliable")


@dataclass
class Proposal:
    status: str         # MATCHES | DIFFERS | UNRELIABLE
    table_rate: float
    table_date: date
    observed: Optional[float]
    message: str

    def to_dict(self) -> Dict:
        return {"status": self.status, "table_rate": self.table_rate, "table_date": self.table_date.isoformat(), "observed": self.observed, "message": self.message}


def compare(table: RateTable, obs: Observation) -> Proposal:
    last = table.entries[-1]
    if obs.bank_rate is None or not obs.sane:
        return Proposal("UNRELIABLE", last.bank_rate_pct, last.effective_from, obs.bank_rate, obs.note)
    if abs(obs.bank_rate - last.bank_rate_pct) < 1e-9:
        return Proposal("MATCHES", last.bank_rate_pct, last.effective_from, obs.bank_rate,
                        f"RBI shows {obs.bank_rate}%, same as the newest row (from {last.effective_from}). The page has no effective date, so the row stays unconfirmed until a dated RBI source is entered.")
    return Proposal("DIFFERS", last.bank_rate_pct, last.effective_from, obs.bank_rate,
                    f"RBI shows {obs.bank_rate}% but the newest row is {last.bank_rate_pct}% (from {last.effective_from}). Find the RBI notice with the effective date, then run: confirm --date <effective date> --rate {obs.bank_rate}")


def fetch_rbi_home(url: str = RBI_HOME, timeout: float = 20.0) -> str:
    import httpx
    r = httpx.get(url, timeout=timeout, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (rate-check)"})
    r.raise_for_status()
    return r.text


def confirm(table: RateTable, effective: date, rate: float, source: str, source_url: str, by: str, today: Optional[date] = None) -> RateTable:
    """Add or confirm one dated row. Refuses empty provenance: a confirmed row must say who and from what."""
    if not (source.strip() or source_url.strip()) or not by.strip():
        raise ValueError("confirming a rate needs a source (document or URL) and the name of the person confirming")
    if not 0 < rate < 30:
        raise ValueError("bank rate must be between 0 and 30 percent")
    today = today or _ist_today()
    if effective > today:
        raise ValueError("effective date is in the future")
    label = f"{source.strip()} | confirmed by {by.strip()} on {today.isoformat()}".strip(" |")
    rows = [e for e in table.entries if e.effective_from != effective]
    rows.append(RateEntry(effective, rate, True, label, source_url.strip()))
    vt = max(filter(None, [table.verified_through, today]))
    return RateTable(rows, vt)


def mark_verified(table: RateTable, through: date, by: str) -> RateTable:
    """Record that a person checked RBI up to ``through`` and found no newer change (clears the stale warning)."""
    if not by.strip():
        raise ValueError("name of the person verifying is required")
    if through > _ist_today():
        raise ValueError("verified-through date is in the future")
    return RateTable(table.entries, through)


def _load(path: str) -> RateTable:
    with open(path, encoding="utf-8") as f:
        return RateTable.from_json(f.read())


def _save(path: str, table: RateTable) -> None:
    """Whole file or nothing: a full disk or a crash must not leave the rates file the engine reads half written."""
    text = table.to_json()
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(path + ".tmp", path)


def main(argv=None) -> int:
    """Exit codes: 0 done or rates match, 1 could not run (bad input, unreadable file, network), 2 rates differ, 3 page unreadable."""
    import httpx
    try:
        return _main(argv)
    except (ValueError, KeyError, TypeError, OSError, httpx.HTTPError) as e:
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return 1


def _main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="rate_feed")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("--url", default=RBI_HOME); c.add_argument("--html"); c.add_argument("--rates-file")
    e = sub.add_parser("export"); e.add_argument("path")
    f = sub.add_parser("confirm"); f.add_argument("path"); f.add_argument("--date", required=True); f.add_argument("--rate", type=float, required=True)
    f.add_argument("--source", default=""); f.add_argument("--url", default=""); f.add_argument("--by", required=True)
    v = sub.add_parser("verify"); v.add_argument("path"); v.add_argument("--through", required=True); v.add_argument("--by", required=True)
    a = p.parse_args(argv)
    if a.cmd == "export":
        _save(a.path, RateTable.default())
        print("wrote", a.path, "(edit via the confirm command, then set DUECLOCK_RATES_FILE to this path)")
        return 0
    if a.cmd == "confirm":
        t = confirm(_load(a.path), date.fromisoformat(a.date), a.rate, a.source, a.url, a.by)
    elif a.cmd == "verify":
        t = mark_verified(_load(a.path), date.fromisoformat(a.through), a.by)
    else:
        table = _load(a.rates_file) if a.rates_file else RateTable.default()
        html = open(a.html, encoding="utf-8").read() if a.html else fetch_rbi_home(a.url)
        prop = compare(table, parse_rbi_home(html))
        print(json.dumps(prop.to_dict(), indent=2))
        return {"MATCHES": 0, "DIFFERS": 2, "UNRELIABLE": 3}[prop.status]
    _save(a.path, t)
    print("updated", a.path, "| rows:", len(t.entries), "| confirmed:", sum(e.confirmed for e in t.entries), "| verified through:", t.verified_through)
    return 0


if __name__ == "__main__":
    sys.exit(main())
