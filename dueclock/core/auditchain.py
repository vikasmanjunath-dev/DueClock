"""Tamper-evident audit log (F-013): every entry commits to the one before it.

entry_hash = sha256(prev_hash | seq | id | actor | action | detail | at). Editing a past row, deleting one from the middle, or reordering
rows breaks the chain at that point. Deleting the newest rows cannot be seen from the database alone, so the head (seq + hash) can be saved
elsewhere as an *anchor* and checked later (``audit-verify --anchor SEQ:HASH``). Rows written before the chain existed have no hash and are
reported as ``legacy``; the chain starts at the first hashed row.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, Iterable, List, Optional, Tuple

GENESIS = "GENESIS"


def entry_hash(prev_hash: str, seq: int, row_id: str, actor: str, action: str, detail: str, at: str) -> str:
    blob = "\x1f".join([prev_hash, str(seq), row_id, actor or "", action or "", detail or "", at or ""])
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def verify(rows: Iterable[Dict[str, Any]], anchor: Optional[Tuple[int, str]] = None) -> Dict[str, Any]:
    """rows: audit rows (any order). Returns {ok, entries, legacy, head: {seq, hash}, problem}."""
    rows = list(rows)
    chained = sorted((r for r in rows if r.get("seq") is not None), key=lambda r: r["seq"])
    out: Dict[str, Any] = {"ok": True, "entries": len(chained), "legacy": len(rows) - len(chained), "head": None, "problem": ""}
    prev, expect = GENESIS, None
    for r in chained:
        if expect is not None and r["seq"] != expect:
            return {**out, "ok": False, "problem": f"entry {expect} is missing (found {r['seq']} next)"}
        if r.get("prev_hash") != prev:
            return {**out, "ok": False, "problem": f"entry {r['seq']} does not follow the entry before it"}
        if entry_hash(prev, r["seq"], r["id"], r["actor"], r["action"], r["detail"], r["at"]) != r.get("entry_hash"):
            return {**out, "ok": False, "problem": f"entry {r['seq']} was changed after it was written"}
        prev, expect = r["entry_hash"], r["seq"] + 1
    if chained:
        out["head"] = {"seq": chained[-1]["seq"], "hash": chained[-1]["entry_hash"]}
    if anchor:
        aseq, ahash = anchor
        match = next((r for r in chained if r["seq"] == aseq), None)
        if match is None:
            return {**out, "ok": False, "problem": f"entries up to {aseq} (the saved anchor) are gone: the log was cut back"}
        if match["entry_hash"] != ahash:
            return {**out, "ok": False, "problem": f"entry {aseq} no longer matches the saved anchor: history was rewritten"}
    return out


def parse_anchor(text: str) -> Tuple[int, str]:
    seq, _, h = text.partition(":")
    if not seq.isdigit() or not h:
        raise ValueError("anchor must look like SEQ:HASH")
    return int(seq), h
