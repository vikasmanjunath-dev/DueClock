"""Roles for the owner screen (F-046). One function decides whether a role may make a request; the owner UI calls it for every /app request.

- owner:      everything, including people and settings.
- manager:    everything except people, the business profile and the approval switch; can approve held firm reminders.
- accountant: read everything; record payments, bank matches, adjustments and evidence only.
- viewer:     read only.
A tenant key (no user) signs in as owner, as before.
"""
from __future__ import annotations

import re

ROLES = ("owner", "manager", "accountant", "viewer")
CONSOLE_ROLE = "adviser"                     # an adviser signed in but not yet inside a client: only the client list
_OWNER_ONLY = re.compile(r"^/app/(users|advisers|privacy|export\.zip|settings/business|settings/approvals|settings/grievance|settings/bot)(/|$)")
_ACCOUNTANT_WRITE = re.compile(r"^/app/(payments(/|$)|invoices/[^/]+/(adjustments|evidence)(/|$)|evidence/[^/]+/delete$)")
_OWNER_READ = re.compile(r"^/app/(users|advisers|export\.zip|privacy/[^/]+/(export|register))(/|$)")      # pages that list people and access grants: owner-only even to read
_APPROVE = re.compile(r"^/app/approvals(/|$)")


def allowed(role: str, method: str, path: str) -> bool:
    method = method.upper()
    if path == "/app/logout":
        return True
    if role == CONSOLE_ROLE:
        return path in ("/app/clients", "/app/clients.csv", "/app/prefs") or path.startswith("/app/clients/")
    if role not in ROLES:
        return False
    if path == "/app/clients/leave":                 # an adviser inside a client returns to the list
        return method == "POST"
    if path in ("/app/clients", "/app/clients.csv") or path.startswith("/app/clients/"):
        return False
    if method in ("GET", "HEAD"):
        return role == "owner" or not _OWNER_READ.match(path)
    if role == "owner":
        return True
    if _OWNER_ONLY.match(path):
        return False
    if role == "manager":
        return True
    if role == "accountant":
        return bool(_ACCOUNTANT_WRITE.match(path)) and not _APPROVE.match(path)
    return False
