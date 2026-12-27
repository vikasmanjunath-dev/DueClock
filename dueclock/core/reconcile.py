"""Reconciliation service: import credits, suggest matches, confirm / reject / undo / assign by hand.

A confirmed allocation adds to the invoice's ``unposted_paise``: money we know arrived that Tally does not show yet.
Effective outstanding = Tally outstanding - unposted, so reminders, the buyer page and the clock stop immediately.
When Tally later records the payment, the next sync reduces ``unposted`` by the same amount (see TenantStore.upsert_invoice).
When Tally recorded it first, the confirmation recognises the receipt and deducts nothing (see TenantStore.book_match).
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .bank_import import ImportResult
from .matching import DEFAULT_TOLERANCE_PCT, alias_key, suggest
from .store import TenantStore, now_iso, who


IN_TALLY = "ALREADY_IN_TALLY"          # this suggestion is for money Tally already shows on that bill


class ReconError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def _refresh_credit(store: TenantStore, credit_id: str) -> None:
    credit = store.get_credit(credit_id)
    if credit is None or credit["status"] == "ignored":
        return
    matched = sum(a["paise"] for m in store.matches_for_credit(credit_id) if m["status"] == "confirmed" for a in m["allocations"])
    has_suggestion = any(m["status"] == "suggested" for m in store.matches_for_credit(credit_id))
    status = "matched" if matched >= credit["amount_paise"] else ("partial" if matched > 0 else ("suggested" if has_suggestion else "unmatched"))
    store.update_credit(credit_id, matched_paise=matched, status=status)


def suggest_for_credit(store: TenantStore, credit_id: str, *, auto_confirm_at: Optional[float] = None, tolerance_pct: float = DEFAULT_TOLERANCE_PCT) -> List[Dict[str, Any]]:
    credit = store.get_credit(credit_id)
    if credit is None or credit["status"] in ("matched", "ignored"):
        return []
    store.delete_suggested_matches(credit_id)
    sugg = suggest(credit, store.matching_invoices(), store.aliases(), tolerance_pct=tolerance_pct)
    # Tally may already show this money on a bill, possibly one it now has as fully paid. Offer that too, or the credit lands on another bill
    named = {tuple(sorted(a["invoice_id"] for a in s.allocations)) for s in sugg}
    in_books = [s for s in suggest(credit, store.receipts_this_credit_could_be(credit), store.aliases(), tolerance_pct=tolerance_pct)
                if tuple(sorted(a["invoice_id"] for a in s.allocations)) not in named]
    for s in in_books:
        s.reasons.append(IN_TALLY)
    sugg = sorted(in_books + sugg, key=lambda s: -s.score)                    # stable: on equal scores the Tally receipt comes first
    ids = []
    for s in sugg:
        ids.append(store.add_match(credit_id, "suggested", s.score, "rules", s.reasons, s.allocations))
    _refresh_credit(store, credit_id)
    # Where Tally shows a receipt this credit might be, only a person can say: never confirm it by itself
    if auto_confirm_at is not None and sugg and sugg[0].score >= auto_confirm_at and len(sugg) == 1 and not tally_question(store, credit, store.get_match(ids[0])) \
            and not tally_elsewhere(store, credit, store.get_match(ids[0])):
        confirm(store, ids[0], actor="auto")
    return [store.get_match(i) for i in ids]


def import_credits(store: TenantStore, parsed: ImportResult, *, auto_confirm_at: Optional[float] = None) -> Dict[str, Any]:
    new_ids, dup = [], 0
    with store.db.transaction():
        for c in parsed.credits:
            cid = store.insert_credit(c)
            if cid is None:
                dup += 1
            else:
                new_ids.append(cid)
    suggested = 0
    for cid in new_ids:
        if suggest_for_credit(store, cid, auto_confirm_at=auto_confirm_at):
            suggested += 1
    store.audit("seller", "credits.import", f"{len(new_ids)} new, {dup} duplicates")
    return {"imported": len(new_ids), "duplicates": dup, "ignored_debits": parsed.ignored_debits, "errors": parsed.errors,
            "with_suggestions": suggested, "credit_ids": new_ids}


def _check_allocations(store: TenantStore, credit: Dict[str, Any], allocations: List[Dict[str, Any]], already: int, in_tally: Optional[bool]) -> None:
    total = sum(a["paise"] for a in allocations)
    if total <= 0 or any(a["paise"] <= 0 for a in allocations):
        raise ReconError("allocations must be positive", 422)
    if len({a["invoice_id"] for a in allocations}) != len(allocations):
        raise ReconError("list each invoice once", 422)
    if already + total > credit["amount_paise"]:
        raise ReconError("allocations exceed the credit amount")
    claimed = 0
    for a in allocations:
        inv = store.get_invoice(a["invoice_id"])
        if inv is None:
            raise ReconError("invoice not found", 404)
        in_books = store.already_in_tally(a["invoice_id"], credit, a["paise"], in_tally)
        claimed += in_books
        new_money = a["paise"] - in_books
        if new_money > inv["outstanding_paise"] - int(inv.get("unposted_paise") or 0):
            raise ReconError(f"allocation exceeds what is outstanding on {inv['invoice_number']}")
    if in_tally and not claimed:
        raise ReconError("Tally shows no receipt on this bill that is free to be this money")


def _book(store: TenantStore, match_id: str, credit: Dict[str, Any], allocations: List[Dict[str, Any]], in_tally: Optional[bool]) -> None:
    """A confirmed bank credit comes off the balance (unless Tally already shows it) and is a dated payment on each invoice it pays: the interest calculation follows it."""
    done = []
    for a in allocations:
        in_books = store.book_match(a["invoice_id"], match_id, credit, a["paise"], in_tally)
        done.append(dict(a, in_tally_paise=in_books) if in_books else a)
        store.add_adjustment(a["invoice_id"], "payment", credit["txn_date"], a["paise"], "bank", f"match:{match_id}:{a['invoice_id']}", False,
                             f"bank credit {credit['txn_date']}")
    store.update_match(match_id, allocations=json.dumps(done))             # so it is on view that this money was not taken off again


def tally_question(store: TenantStore, credit: Dict[str, Any], match: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """What to ask before confirming: None when Tally shows nothing this money could be. ``default`` is what confirming without an answer does."""
    unclaimed, default = 0, False
    for a in match["allocations"]:
        free = store.unclaimed_receipts(a["invoice_id"])
        if not free:
            continue
        unclaimed += free
        inv = store.get_invoice(a["invoice_id"])
        room = inv["outstanding_paise"] - int(inv.get("unposted_paise") or 0)
        # a payment larger than what is left cannot be new money
        default = default or IN_TALLY in match["reasons"] or store.already_in_tally(a["invoice_id"], credit, a["paise"]) > 0 or a["paise"] > room
    return {"unclaimed_paise": unclaimed, "default": default} if unclaimed else None


def confirm(store: TenantStore, match_id: str, actor: str, at: Optional[str] = None, in_tally: Optional[bool] = None) -> Dict[str, Any]:
    m = store.get_match(match_id)
    if m is None:
        raise ReconError("match not found", 404)
    if m["status"] != "suggested":
        raise ReconError(f"match is already {m['status']}")
    if in_tally is None and IN_TALLY in m["reasons"]:
        in_tally = True                                   # confirming that suggestion says the money is the receipt Tally shows
    with store.db.transaction():
        # claim the match first, in one conditional update: of two simultaneous confirmations (two people, two servers) only one goes on to record the payment
        if not store.claim_match(match_id, "suggested", status="confirmed", confirmed_by=who(actor), confirmed_at=at or now_iso()):
            raise ReconError(f"match is already {(store.get_match(match_id) or m)['status']}")
        store.lock_for_allocation(m["credit_id"], [a["invoice_id"] for a in m["allocations"]])
        credit = store.get_credit(m["credit_id"])                      # read after the claim, under the lock
        _check_allocations(store, credit, m["allocations"], credit["matched_paise"], in_tally)        # a ReconError here rolls the claim back with the transaction
        _book(store, match_id, credit, m["allocations"], in_tally)
        store.emit("payment.matched", {"credit_id": credit["id"], "date": credit["txn_date"], "allocations": [{"invoice_id": a["invoice_id"], "rupees": a["paise"] / 100} for a in m["allocations"]]})
        for other in store.matches_for_credit(credit["id"]):
            if other["id"] != match_id and other["status"] == "suggested":
                store.update_match(other["id"], status="rejected")
        _refresh_credit(store, credit["id"])
        _learn_alias(store, credit, m["allocations"])
        store.audit(actor, "match.confirm", match_id)
    return store.get_match(match_id)


def _learn_alias(store: TenantStore, credit: Dict[str, Any], allocations: List[Dict[str, Any]]) -> None:
    key = alias_key(credit.get("payer_name"))
    buyers = {store.get_invoice(a["invoice_id"])["buyer_id"] for a in allocations}
    if key and len(buyers) == 1:
        buyer_id = next(iter(buyers))
        if not store.get_buyer(buyer_id)["name_key"].startswith("erased:"):      # the payer's name was removed on request: do not learn it again
            store.put_alias(key, buyer_id)


def tally_elsewhere(store: TenantStore, credit: Dict[str, Any], match: Dict[str, Any]) -> List[str]:
    """Other bills on which Tally shows exactly this amount and no credit is tied to it, perhaps synced after the suggestion was made."""
    mine = {a["invoice_id"] for a in match["allocations"]}
    return [r["invoice_number"] for r in store.receipts_this_credit_could_be(credit)
            if r["id"] not in mine and r["effective_paise"] == credit["amount_paise"]]


def reject(store: TenantStore, match_id: str, actor: str) -> Dict[str, Any]:
    m = store.get_match(match_id)
    if m is None:
        raise ReconError("match not found", 404)
    if m["status"] != "suggested":
        raise ReconError(f"match is already {m['status']}")
    if not store.claim_match(match_id, "suggested", status="rejected"):
        raise ReconError(f"match is already {(store.get_match(match_id) or m)['status']}")
    _refresh_credit(store, m["credit_id"])
    store.audit(actor, "match.reject", match_id)
    return store.get_match(match_id)


def unconfirm(store: TenantStore, match_id: str, actor: str) -> Dict[str, Any]:
    m = store.get_match(match_id)
    if m is None:
        raise ReconError("match not found", 404)
    if m["status"] != "confirmed":
        raise ReconError("only a confirmed match can be undone")
    with store.db.transaction():
        if not store.claim_match(match_id, "confirmed", status="reversed"):
            raise ReconError("only a confirmed match can be undone")     # undone a moment ago by someone else
        store.delete_adjustments_by_ref(f"match:{match_id}:")
        for a in m["allocations"]:
            for n, (day, paise) in enumerate(store.unbook_match(a["invoice_id"], match_id, a["paise"])):       # Tally still shows it paid: keep a dated record
                store.add_adjustment(a["invoice_id"], "payment", day, paise, "tally", f"undo:{match_id}:{n}", True, "balance dropped in Tally; payment date not available")
        _refresh_credit(store, m["credit_id"])
        store.audit(actor, "match.unconfirm", match_id)
    return store.get_match(match_id)


def assign_manually(store: TenantStore, credit_id: str, allocations: List[Dict[str, Any]], actor: str, at: Optional[str] = None,
                    in_tally: Optional[bool] = None) -> Dict[str, Any]:
    if store.get_credit(credit_id) is None:
        raise ReconError("credit not found", 404)
    with store.db.transaction():
        store.lock_for_allocation(credit_id, [a["invoice_id"] for a in allocations])
        credit = store.get_credit(credit_id)                            # read under the lock: another assignment may just have used it
        if credit["status"] == "ignored":
            raise ReconError("credit is ignored")
        held = {x["invoice_id"] for m in store.matches_for_credit(credit_id) if m["status"] == "confirmed" for x in m["allocations"]}
        if held & {x["invoice_id"] for x in allocations}:                       # a resent form would otherwise count the same money against the bill again
            raise ReconError("this credit is already assigned to that invoice; undo it first to change the amount")
        _check_allocations(store, credit, allocations, credit["matched_paise"], in_tally)
        mid = store.add_match(credit_id, "confirmed", 1.0, "manual", ["MANUAL"], allocations, confirmed_by=who(actor), at=at)
        _book(store, mid, credit, allocations, in_tally)
        _refresh_credit(store, credit_id)
        _learn_alias(store, credit, allocations)
        store.audit(actor, "match.manual", mid)
    return store.get_match(mid)


def ignore_credit(store: TenantStore, credit_id: str, actor: str) -> None:
    if store.get_credit(credit_id) is None:
        raise ReconError("credit not found", 404)
    with store.db.transaction():
        store.lock_for_allocation(credit_id, [])
        if store.get_credit(credit_id)["matched_paise"] > 0:
            raise ReconError("undo the confirmed matches first")
        store.delete_suggested_matches(credit_id)
        store.update_credit(credit_id, status="ignored")
        store.audit(actor, "credit.ignore", credit_id)
