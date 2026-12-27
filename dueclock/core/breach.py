"""Breach response aid (F-048): what a tenant holds, what happened recently, and the containment steps in order.

It reads the system's own records; it does not know what an attacker did. Use it to scope an incident quickly and to keep a written record.
Whether and when to notify a regulator or affected people is a legal decision (take advice); the checklist only reminds you the clock may be running.
"""
from __future__ import annotations

from typing import Any, Dict, List

CHECKLIST = [
    "Contain: run `contain-tenant <tenant id>` (rotates the company key, revokes extra API keys, disables every user, removes webhook endpoints). Copy the new key out of band.",
    "Stop the bleeding at the host: rotate the database password, then DUECLOCK_TOKEN_SECRET (this ends every owner session, buyer link and calculation-certificate signature; buyers get new links on the next reminder).",
    "Rotate the master encryption key: `vault-keygen`, put it FIRST in DUECLOCK_MASTER_KEYS, run `rekey` for every tenant, then remove the old key.",
    "Rotate provider credentials that may have been exposed: WhatsApp token and app secret, SMS gateway key, SMTP password; re-create webhook endpoints (new secrets).",
    "Preserve evidence: snapshot the database and keep server and host access logs before changing anything else; run `audit-verify` and save the anchor.",
    "Scope: use this report's counts (buyers with contact details, evidence files) and the audit window below to list what could have been seen; check for gaps in the audit chain.",
    "Decide on notification with legal advice (regulator and the people affected, within the time the law sets), and write down who decided what and when.",
    "Afterwards: review how access was gained, fix it, and add a test or a control so it cannot recur.",
]


def tenant_section(cp, tenant_id: str, since_iso: str) -> Dict[str, Any]:
    ctx = cp.context_by_id(tenant_id)
    if ctx is None:
        raise LookupError("unknown tenant")
    st = cp.store_for(ctx)
    n = lambda sql, *p: int(st.db.one(sql, (st.tid,) + p)["n"])
    recent: Dict[str, int] = {}
    for a in st.audit_entries():
        if a["at"] >= since_iso:
            recent[a["action"].split(".")[0]] = recent.get(a["action"].split(".")[0], 0) + 1
    chain = st.audit_verify()
    return {"tenant_id": tenant_id, "name": ctx.name,
            "holds": {"buyers_with_contact_details": n("SELECT COUNT(*) AS n FROM buyers WHERE tenant_id = ? AND (mobile IS NOT NULL OR email IS NOT NULL)"),
                      "evidence_files": n("SELECT COUNT(*) AS n FROM evidence WHERE tenant_id = ?"), "invoices": n("SELECT COUNT(*) AS n FROM invoices WHERE tenant_id = ?"),
                      "webhook_endpoints": n("SELECT COUNT(*) AS n FROM webhook_endpoints WHERE tenant_id = ?"), "open_privacy_requests": n("SELECT COUNT(*) AS n FROM privacy_requests WHERE tenant_id = ? AND status = 'open'")},
            "access": {"users": len(cp.list_users(tenant_id)), "active_extra_keys": sum(1 for k in cp.list_keys(tenant_id) if not k["revoked_at"])},
            "encryption": st.vault_status(), "audit_window": {"since": since_iso, "entries_by_area": recent}, "audit_chain": {"ok": chain["ok"], "entries": chain["entries"], "problem": chain["problem"]}}


def render(sections: List[Dict[str, Any]], since_iso: str) -> str:
    out = [f"# Incident scoping report (events since {since_iso})", "", "Generated from the system's own records. It cannot show what an attacker did, only what is held and what was recorded.", ""]
    for s in sections:
        h, a, enc = s["holds"], s["access"], s["encryption"]
        plain = sum(v.get("plaintext", 0) for v in enc["fields"].values())
        out += [f"## {s['name']} ({s['tenant_id']})", f"- Holds: {h['buyers_with_contact_details']} buyers with contact details, {h['evidence_files']} evidence files, {h['invoices']} invoices, {h['webhook_endpoints']} webhook endpoints.",
                f"- Access: {a['users']} users, {a['active_extra_keys']} active extra API keys.",
                f"- Encryption: {'on (key ' + str(enc['current_key']) + ')' if enc['enabled'] else 'OFF: personal data is stored unencrypted'}; {plain} value(s) still plaintext.",
                f"- Audit chain: {'intact' if s['audit_chain']['ok'] else 'BROKEN: ' + s['audit_chain']['problem']} ({s['audit_chain']['entries']} entries).",
                f"- Activity in the window by area: {s['audit_window']['entries_by_area'] or 'none recorded'}.", ""]
    out += ["## Containment checklist", ""] + [f"{i}. {c}" for i, c in enumerate(CHECKLIST, 1)]
    return "\n".join(out) + "\n"
