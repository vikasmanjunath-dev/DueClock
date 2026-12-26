"""Reminder channels beyond WhatsApp (F-021): email (SMTP) and SMS (a generic HTTP gateway), plus a mock for tests.

All three share one text source: the same reviewed message bodies as WhatsApp (i18n.WA_BODIES), with the buyer-page link appended.
Both senders return the engine's SendResult, so retry and fatal handling are the same as for WhatsApp.

Unverified against live providers [A]: the SMTP behaviour follows the standard library's documented exceptions; the SMS gateway payload
({"to","message","sender","template_id"}) is a generic shape, so a real provider (and its DLT template registration, which must match the
text exactly) needs a small adapter before the first live send.
"""
from __future__ import annotations

import json
import os
import re
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Any, Dict, List, Optional

import httpx

from .envcfg import number

from .i18n import WA_BODIES
from .messaging import SendResult, normalize_mobile

CHANNELS = ("whatsapp", "sms", "email")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}$")


def valid_email(addr: Optional[str]) -> bool:
    return bool(addr and _EMAIL.match(addr.strip()) and ".." not in addr)


def render_text(step_key: str, lang: str, body_vars: List[str], link: Optional[str]) -> str:
    """The WhatsApp body for this step with {{n}} filled in; the link replaces the 'use the button below' wording."""
    bodies = WA_BODIES.get(step_key) or {}
    text = bodies.get(lang) or bodies.get("en") or ""
    for n, v in enumerate(body_vars, 1):
        text = text.replace("{{" + str(n) + "}}", v)
    text = text.replace("the button below", "the link below")
    return f"{text}\n{link}".strip() if link else text.strip()


@dataclass
class MockChannel:
    """Records every send. ``script`` is a queue of SendResult or Exception returned/raised in order."""
    name: str = "sms"
    sent: List[Dict[str, Any]] = field(default_factory=list)
    script: List[Any] = field(default_factory=list)

    def send_text(self, *, to: str, text: str, subject: str = "", template_key: str = "") -> SendResult:
        self.sent.append({"to": to, "text": text, "subject": subject, "template_key": template_key})
        if self.script:
            item = self.script.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        return SendResult(True, provider_id=f"{self.name}-{len(self.sent)}")


class EmailSender:
    def __init__(self, host: str, port: int, user: str, password: str, from_addr: str, *, starttls: bool = True, timeout: float = 20.0):
        self.host, self.port, self.user, self.password, self.from_addr, self.starttls, self.timeout = host, port, user, password, from_addr, starttls, timeout

    def send_text(self, *, to: str, text: str, subject: str = "", template_key: str = "") -> SendResult:
        if not valid_email(to):
            return SendResult(False, error="invalid email address")
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.from_addr, to, subject or "Payment reminder"
        msg.set_content(text)
        try:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as s:
                if self.starttls:
                    s.starttls(context=ssl.create_default_context())
                if self.user:
                    s.login(self.user, self.password)
                s.send_message(msg)
            return SendResult(True, provider_id=msg.get("Message-ID") or f"smtp-{abs(hash(text)) % 10**8}")
        except smtplib.SMTPAuthenticationError:
            return SendResult(False, error="smtp auth failed", fatal=True)
        except smtplib.SMTPRecipientsRefused:
            return SendResult(False, error="recipient refused")
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError) as e:
            return SendResult(False, error=f"smtp unavailable: {type(e).__name__}", retryable=True)
        except smtplib.SMTPResponseException as e:                       # before OSError: every smtplib error is also an OSError
            return SendResult(False, error=f"smtp {e.smtp_code}", retryable=400 <= e.smtp_code < 500)
        except OSError as e:                                             # includes timeouts and refused connections
            return SendResult(False, error=f"smtp unavailable: {type(e).__name__}", retryable=True)


class SmsSender:
    def __init__(self, url: str, auth_header: str, sender_id: str, template_ids: Optional[Dict[str, str]] = None, *, client: Optional[httpx.Client] = None):
        self.url, self.auth_header, self.sender_id, self.template_ids = url, auth_header, sender_id, template_ids or {}
        self.client = client or httpx.Client(timeout=20.0)

    def send_text(self, *, to: str, text: str, subject: str = "", template_key: str = "") -> SendResult:
        mobile = normalize_mobile(to)
        if mobile is None:
            return SendResult(False, error="invalid mobile")
        tid = self.template_ids.get(template_key)
        if not tid:
            return SendResult(False, error=f"no DLT template registered for {template_key}")            # sending unregistered text is blocked in India
        try:
            r = self.client.post(self.url, json={"to": mobile, "message": text, "sender": self.sender_id, "template_id": tid}, headers={"Authorization": self.auth_header})
        except httpx.HTTPError as e:
            return SendResult(False, error=f"sms gateway unreachable: {type(e).__name__}", retryable=True)
        if r.status_code in (401, 403):
            return SendResult(False, error="sms gateway auth failed", fatal=True)
        if r.status_code == 429 or r.status_code >= 500:
            return SendResult(False, error=f"sms gateway {r.status_code}", retryable=True)
        if r.status_code >= 400:
            return SendResult(False, error=f"sms rejected {r.status_code}")
        try:
            pid = str(r.json().get("id") or r.json().get("message_id") or "")
        except ValueError:
            pid = ""
        return SendResult(True, provider_id=pid or f"sms-{abs(hash(text)) % 10**8}")


def channel_senders_from_env(env=None) -> Dict[str, Any]:
    env = os.environ if env is None else env
    out: Dict[str, Any] = {}
    if env.get("DUECLOCK_SMTP_HOST") and env.get("DUECLOCK_SMTP_FROM"):
        out["email"] = EmailSender(env["DUECLOCK_SMTP_HOST"], number("DUECLOCK_SMTP_PORT", env), env.get("DUECLOCK_SMTP_USER", ""), env.get("DUECLOCK_SMTP_PASSWORD", ""),
                                   env["DUECLOCK_SMTP_FROM"], starttls=env.get("DUECLOCK_SMTP_STARTTLS", "1") != "0")
    if env.get("DUECLOCK_SMS_URL") and env.get("DUECLOCK_SMS_AUTH") and env.get("DUECLOCK_SMS_SENDER"):
        out["sms"] = SmsSender(env["DUECLOCK_SMS_URL"], env["DUECLOCK_SMS_AUTH"], env["DUECLOCK_SMS_SENDER"], json.loads(env.get("DUECLOCK_SMS_TEMPLATE_IDS", "{}")))
    return out
