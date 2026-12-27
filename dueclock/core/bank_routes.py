"""Bank credits and matching: statement import (CSV, rows, PDF), credit list, suggested matches and the confirm, reject, undo and manual-assign actions (/v1).

Moved out of api.py unchanged (2026-11-30, T-012): ``mount_bank_routes`` is called from ``create_core_app`` at the place the routes used to be registered, so route order,
behaviour and generated docs are the same. Names it needs from the app are passed in; helpers defined in api.py are imported when it is called.
"""
from __future__ import annotations

from typing import Any, Dict, Optional
from fastapi import Depends, FastAPI, HTTPException, Query
from . import paging as _paging
from . import reconcile
from .bank_import import parse_csv, parse_rows
from .ingest import MAX_RECORDS
from .store import TenantStore, to_paise, to_rupees
from .schemas import ConfirmIn, ImportIn, ManualIn


def mount_bank_routes(app: FastAPI, *, auto_confirm_at, now_fn, tenant) -> None:

    # ---------------- bank credits and matching
    def _match_view(store: TenantStore, c: Dict[str, Any], m: Dict[str, Any]) -> Dict[str, Any]:
        q = reconcile.tally_question(store, c, m) if m["status"] == "suggested" else None
        return {"also_in_tally_on": reconcile.tally_elsewhere(store, c, m) if m["status"] == "suggested" else [],
                "tally_question": {"unclaimed": to_rupees(q["unclaimed_paise"]), "default_in_tally": q["default"]} if q else None,
                "id": m["id"], "status": m["status"], "score": m["score"], "method": m["method"], "reasons": m["reasons"],
                "confirmed_by": m["confirmed_by"], "allocations": [{"invoice_id": a["invoice_id"], "invoice_number": a.get("invoice_number"), "amount": to_rupees(a["paise"]),
                                 "already_in_tally": to_rupees(a.get("in_tally_paise", 0))} for a in m["allocations"]]}

    def _credit_view(store: TenantStore, c: Dict[str, Any]) -> Dict[str, Any]:
        return {"id": c["id"], "date": c["txn_date"], "amount": to_rupees(c["amount_paise"]), "matched": to_rupees(c["matched_paise"]), "status": c["status"],
                "utr": c["utr"], "narration": c["narration"], "payer_name": c["payer_name"], "matches": [_match_view(store, c, m) for m in store.matches_for_credit(c["id"]) if m["status"] != "rejected"]}

    def _recon(fn, *a, **k):
        try:
            return fn(*a, **k)
        except reconcile.ReconError as e:
            raise HTTPException(status_code=e.status, detail=str(e))

    @app.post("/v1/credits/import")
    def import_credits(body: ImportIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if body.format == "csv":
            if not body.text:
                raise HTTPException(status_code=422, detail="text required for csv")
            parsed = parse_csv(body.text)
        elif body.format == "rows":
            parsed = parse_rows(body.rows or [], "rows")
        elif body.format == "pdf":
            import base64 as _b64
            from .bank_import import parse_pdf
            try:
                raw = _b64.b64decode(body.content_base64 or "", validate=True)
            except Exception:                                                  # noqa: BLE001
                raise HTTPException(status_code=422, detail="content_base64 must be valid base64")
            if not raw.startswith(b"%PDF") or len(raw) > 5 * 1024 * 1024:
                raise HTTPException(status_code=422, detail="a PDF of at most 5 MB is required")
            parsed = parse_pdf(raw)
        else:
            raise HTTPException(status_code=422, detail="format must be csv, rows or pdf")
        if len(parsed.credits) > MAX_RECORDS:
            raise HTTPException(status_code=413, detail=f"max {MAX_RECORDS} credits per import")
        return reconcile.import_credits(store, parsed, auto_confirm_at=auto_confirm_at)

    @app.get("/v1/credits")
    def list_credits(status: Optional[str] = None, limit: int = Query(default=200, ge=1, le=1000), cursor: Optional[str] = Query(default=None, max_length=200), store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        """Newest first. Up to ``limit`` rows (default 200; it used to stop silently at 200); follow ``next_cursor`` for the rest."""
        rows, nxt = _paging.page(store.list_credits(status, limit=1_000_000), lambda r: (str(r["txn_date"]), str(r.get("imported_at") or "")), limit, cursor, reverse=True)
        return {"credits": [_credit_view(store, c) for c in rows], "next_cursor": nxt}

    @app.get("/v1/credits/{credit_id}")
    def get_credit(credit_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        c = store.get_credit(credit_id)
        if c is None:
            raise HTTPException(status_code=404, detail="credit not found")
        return _credit_view(store, c)

    @app.post("/v1/credits/{credit_id}/suggest")
    def resuggest(credit_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        if store.get_credit(credit_id) is None:
            raise HTTPException(status_code=404, detail="credit not found")
        reconcile.suggest_for_credit(store, credit_id)
        return _credit_view(store, store.get_credit(credit_id))

    @app.post("/v1/credits/{credit_id}/manual")
    def manual_match(credit_id: str, body: ManualIn, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        allocs = [{"invoice_id": a.invoice_id, "paise": to_paise(a.amount)} for a in body.allocations]
        for a in allocs:
            inv = store.get_invoice(a["invoice_id"])
            a["invoice_number"] = inv["invoice_number"] if inv else None
        _recon(reconcile.assign_manually, store, credit_id, allocs, "seller", now_fn().isoformat(timespec="seconds"), body.in_tally)
        return _credit_view(store, store.get_credit(credit_id))

    @app.post("/v1/credits/{credit_id}/ignore")
    def ignore(credit_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        _recon(reconcile.ignore_credit, store, credit_id, "seller")
        return {"status": "ignored"}

    @app.post("/v1/matches/{match_id}/confirm")
    def confirm_match(match_id: str, body: Optional[ConfirmIn] = None, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        m = _recon(reconcile.confirm, store, match_id, "seller", now_fn().isoformat(timespec="seconds"), body.in_tally if body else None)
        return _credit_view(store, store.get_credit(m["credit_id"]))

    @app.post("/v1/matches/{match_id}/reject")
    def reject_match(match_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        m = _recon(reconcile.reject, store, match_id, "seller")
        return _credit_view(store, store.get_credit(m["credit_id"]))

    @app.post("/v1/matches/{match_id}/unconfirm")
    def unconfirm_match(match_id: str, store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        m = _recon(reconcile.unconfirm, store, match_id, "seller")
        return _credit_view(store, store.get_credit(m["credit_id"]))

    @app.get("/v1/reconciliation/summary")
    def recon_summary(store: TenantStore = Depends(tenant)) -> Dict[str, Any]:
        return store.reconciliation_summary()
