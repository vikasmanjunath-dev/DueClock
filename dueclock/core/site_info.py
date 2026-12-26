"""Who runs this installation, shown on public pages. The words of the terms and the privacy notice are the operator's to write."""
from __future__ import annotations

import os
from html import escape


def terms_url() -> str:
    return os.environ.get("DUECLOCK_TERMS_URL") or "/terms"


def privacy_url() -> str:
    return os.environ.get("DUECLOCK_PRIVACY_URL") or "/privacy"


def contact_line() -> str:
    name = os.environ.get("DUECLOCK_OPERATOR_NAME", "")
    address = os.environ.get("DUECLOCK_OPERATOR_ADDRESS", "")
    email = os.environ.get("DUECLOCK_SUPPORT_EMAIL", "")
    mail = f'<a href="mailto:{escape(email, quote=True)}">{escape(email)}</a>' if email else ""
    return ", ".join(x for x in (escape(name), escape(address), mail) if x)


def operator_footer() -> str:
    line = contact_line()
    links = f'<a href="{escape(terms_url(), quote=True)}">Terms</a> · <a href="{escape(privacy_url(), quote=True)}">Privacy</a>'
    return f"<footer>{line}<br>{links}</footer>" if line else f"<footer>{links}</footer>"
