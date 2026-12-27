"""Inbound WhatsApp assistant for buyers (F-024). A buyer replies to a reminder; the reply is matched to one of a few intents and handled with the same
rules as the buyer page: invoice status, promise a date, raise a dispute, get the pay link, ask for a human, or stop messages. No model: keyword and date
rules in English and common Hinglish, so every outcome can be explained. Anything it is unsure of goes to a human, never a guess.

Who may use it: only the number the reminder was sent to, replying to that reminder (WhatsApp's reply context identifies the invoice). The one exception is a bare STOP, which works without quoting anything. Replies go out in the buyer's own language (English, Hindi, Kannada)
when that language is offered (in production only after native-speaker review, see language_review); Hindi and Kannada wording here is an unreviewed draft. Voice notes and images are not handled.
"""
from __future__ import annotations
from .money import rs

import re
import unicodedata
from datetime import date, timedelta
from typing import Any, Dict, Optional, Tuple

from .messaging import normalize_mobile

PROMISE_MAX_DAYS = 60
INTENTS = ("stop", "human", "paid_claim", "dispute", "promise", "pay", "status", "unknown")

_RX = {
    "stop": r"\b(stop|unsubscribe|opt ?out|do not (message|contact)|don'?t (message|contact|text)|no more (messages|reminders)|band kar|mat bhejo|message mat|remove my number)\b",
    "human": r"\b(talk to|speak (to|with)|call me|call back|callback|human|real person|someone|executive|your owner|manager|accountant|baat kar|phone kar|call kar|mujhe call)\b",
    "paid_claim": r"\b(already paid|paid already|have paid|i paid|we paid|i have paid|payment (is )?(done|made|sent|completed)|(sent|made|done) the payment|transferred|neft done|rtgs done|upi done|pay kar diya|payment kar diya|paisa bhej|bhej diya|ho gaya payment|kar di payment|paid on)\b",
    "dispute": r"\b(wrong amount|incorrect|not received|did ?n'?t receive|never received|not delivered|never delivered|damaged|defective|quality|rejected|short supply|wrong goods|wrong items?|dispute|galat|nahi mila|nahin mila|maal nahi|kharab|returned|not our invoice|not ours|overcharged)\b",
    "pay": r"\b(pay ?link|payment link|how (do i|to|can i) pay|upi|qr|scan|send (me )?(the )?link|link bhejo|link do|kaise pay|where (do i|to) pay)\b",
    "status": r"\b(status|how much|amount|due|balance|outstanding|kitna|kitne|details|detail|what is this|which invoice|what invoice|bill|invoice|kya hai)\b",
}
_PAY_WORDS = r"\b(pay|payment|will pay|i'?ll pay|pay by|pay on|dunga|denge|karenge|kar denge|kar dunga|bhej dunga|bhej denge|settle|clear)\b"
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_DAYS = {d: i for i, d in enumerate(["mon", "tue", "wed", "thu", "fri", "sat", "sun"])}
_REASONS = (("Goods not received", r"not received|did ?n'?t receive|never received|not delivered|never delivered|nahi mila|nahin mila|maal nahi"),
            ("Quality issue", r"damaged|defective|quality|rejected|kharab|returned"),
            ("Wrong amount", r"wrong amount|incorrect|galat|overcharged|short supply"))


# Words in Hindi and Kannada script (no \\b: combining vowel signs are not word characters). Unreviewed draft.
_NATIVE = (("stop", ("बंद करो", "मत भेजो", "संदेश बंद", "ನಿಲ್ಲಿಸಿ", "ಸಂದೇಶ ಬೇಡ")),
           ("human", ("कॉल करें", "फोन करें", "बात करनी", "मुझे कॉल", "ಕರೆ ಮಾಡಿ", "ಮಾತನಾಡಬೇಕು")),
           ("paid_claim", ("भुगतान हो गया", "भुगतान कर दिया", "पैसे भेज दिए", "ಪಾವತಿ ಮಾಡಿದ್ದೇನೆ", "ಪಾವತಿಸಿದ್ದೇನೆ", "ಹಣ ಕಳುಹಿಸಿದ್ದೇನೆ")),
           ("dispute:Goods not received", ("सामान नहीं मिला", "माल नहीं मिला", "ಸಾಮಗ್ರಿ ಬಂದಿಲ್ಲ", "ಮಾಲು ಬಂದಿಲ್ಲ")),
           ("dispute:Wrong amount", ("गलत राशि", "राशि गलत", "ತಪ್ಪು ಮೊತ್ತ")),
           ("pay", ("पेमेंट लिंक", "लिंक भेजें", "ಪಾವತಿ ಲಿಂಕ್")),
           ("status", ("कितना", "बकाया", "ಎಷ್ಟು", "ಬಾಕಿ")))


def _native(t: str) -> Optional[Tuple[str, Dict[str, Any]]]:
    for key, words in _NATIVE:
        if any(w in t for w in words):
            intent, _, reason = key.partition(":")
            return intent, ({"reason": reason} if reason else {})
    return None


# Reply wording: (English, Hindi, Kannada). Hindi and Kannada are unreviewed drafts.
REPLY = {
    "stop": ("Understood. {seller} will not send you payment reminders on WhatsApp any more.", "समझ गए। {seller} अब आपको WhatsApp पर भुगतान अनुस्मारक नहीं भेजेगा।", "ಅರ್ಥವಾಯಿತು. {seller} ಇನ್ನು ಮುಂದೆ WhatsApp ನಲ್ಲಿ ಪಾವತಿ ಜ್ಞಾಪನೆ ಕಳುಹಿಸುವುದಿಲ್ಲ."),
    "settled": ("Invoice {inv} from {seller} is settled. Thank you.", "{seller} का इनवॉइस {inv} चुकता हो चुका है। धन्यवाद।", "{seller} ಅವರ ಇನ್‌ವಾಯ್ಸ್ {inv} ಪಾವತಿಯಾಗಿದೆ. ಧನ್ಯವಾದಗಳು."),
    "human": ("Noted. {seller} has been told you would like to talk to someone and will get in touch.", "नोट कर लिया। {seller} को बता दिया गया है कि आप बात करना चाहते हैं; वे संपर्क करेंगे।", "ಗಮನಿಸಿದ್ದೇವೆ. ನೀವು ಮಾತನಾಡಲು ಬಯಸುತ್ತೀರಿ ಎಂದು {seller} ಅವರಿಗೆ ತಿಳಿಸಲಾಗಿದೆ; ಅವರು ಸಂಪರ್ಕಿಸುತ್ತಾರೆ."),
    "paid_claim": ("Thank you. We have noted that invoice {inv} is already paid. {seller} will check the payment and confirm; reminders for it are paused meanwhile.", "धन्यवाद। हमने नोट किया कि इनवॉइस {inv} का भुगतान हो चुका है। {seller} जाँचकर पुष्टि करेगा; तब तक अनुस्मारक रुके हैं।", "ಧನ್ಯವಾದಗಳು. ಇನ್‌ವಾಯ್ಸ್ {inv} ಈಗಾಗಲೇ ಪಾವತಿಯಾಗಿದೆ ಎಂದು ಗಮನಿಸಿದ್ದೇವೆ. {seller} ಪರಿಶೀಲಿಸಿ ಖಚಿತಪಡಿಸುತ್ತಾರೆ; ಅಲ್ಲಿಯವರೆಗೆ ಜ್ಞಾಪನೆಗಳನ್ನು ನಿಲ್ಲಿಸಲಾಗಿದೆ."),
    "dispute": ("We have recorded your concern ({reason}) about invoice {inv}. {seller} will look into it; reminders for it are paused meanwhile.", "इनवॉइस {inv} के बारे में आपकी शिकायत ({reason}) दर्ज कर ली गई है। {seller} इसे देखेगा; तब तक अनुस्मारक रुके हैं।", "ಇನ್‌ವಾಯ್ಸ್ {inv} ಬಗ್ಗೆ ನಿಮ್ಮ ಆಕ್ಷೇಪಣೆ ({reason}) ದಾಖಲಾಗಿದೆ. {seller} ಪರಿಶೀಲಿಸುತ್ತಾರೆ; ಅಲ್ಲಿಯವರೆಗೆ ಜ್ಞಾಪನೆಗಳನ್ನು ನಿಲ್ಲಿಸಲಾಗಿದೆ."),
    "ask_date": ("Which date will you pay invoice {inv}? Reply with a date within the next {days} days, for example 15 Jan.", "आप इनवॉइस {inv} का भुगतान किस तारीख को करेंगे? अगले {days} दिनों के भीतर की तारीख लिखें, जैसे 15/01।", "ನೀವು ಇನ್‌ವಾಯ್ಸ್ {inv} ಅನ್ನು ಯಾವ ದಿನಾಂಕದಂದು ಪಾವತಿಸುತ್ತೀರಿ? ಮುಂದಿನ {days} ದಿನಗಳೊಳಗಿನ ದಿನಾಂಕ ಬರೆಯಿರಿ, ಉದಾ. 15/01."),
    "disputed_first": ("Invoice {inv} is marked as disputed, so {seller} will contact you first.", "इनवॉइस {inv} पर विवाद दर्ज है, इसलिए {seller} पहले आपसे संपर्क करेगा।", "ಇನ್‌ವಾಯ್ಸ್ {inv} ವಿವಾದದಲ್ಲಿದೆ, ಆದ್ದರಿಂದ {seller} ಮೊದಲು ನಿಮ್ಮನ್ನು ಸಂಪರ್ಕಿಸುತ್ತಾರೆ."),
    "promise": ("Thank you. We have noted that you will pay invoice {inv} ({amt}) by {date}.", "धन्यवाद। हमने नोट किया कि आप इनवॉइस {inv} ({amt}) का भुगतान {date} तक करेंगे।", "ಧನ್ಯವಾದಗಳು. ನೀವು ಇನ್‌ವಾಯ್ಸ್ {inv} ({amt}) ಅನ್ನು {date} ರೊಳಗೆ ಪಾವತಿಸುತ್ತೀರಿ ಎಂದು ಗಮನಿಸಿದ್ದೇವೆ."),
    "pay": ("You can pay invoice {inv} ({amt}) by UPI from this page: {url}", "आप इनवॉइस {inv} ({amt}) का UPI भुगतान इस पेज से कर सकते हैं: {url}", "ನೀವು ಇನ್‌ವಾಯ್ಸ್ {inv} ({amt}) ಅನ್ನು ಈ ಪುಟದಿಂದ UPI ಮೂಲಕ ಪಾವತಿಸಬಹುದು: {url}"),
    "status": ("Invoice {inv} from {seller}: {amt} outstanding, {when}. Details and payment: {url}", "{seller} का इनवॉइस {inv}: {amt} बकाया, {when}। विवरण और भुगतान: {url}", "{seller} ಅವರ ಇನ್‌ವಾಯ್ಸ್ {inv}: {amt} ಬಾಕಿ, {when}. ವಿವರ ಮತ್ತು ಪಾವತಿ: {url}"),
    "overdue": ("{n} day(s) overdue", "{n} दिन की देरी", "{n} ದಿನ ತಡ"), "due_on": ("due on {date}", "देय तिथि {date}", "ಕೊನೆಯ ದಿನಾಂಕ {date}"),
    "unknown": ("Sorry, I did not understand. You can reply: STATUS, PAY, a date such as 15 Jan to promise payment, DISPUTE with the reason, CALL ME for a person, or STOP.",
                "क्षमा करें, समझ नहीं आया। आप लिख सकते हैं: STATUS, PAY, भुगतान की तारीख जैसे 15/01, DISPUTE और कारण, किसी से बात के लिए CALL ME, या STOP।",
                "ಕ್ಷಮಿಸಿ, ಅರ್ಥವಾಗಲಿಲ್ಲ. ನೀವು ಬರೆಯಬಹುದು: STATUS, PAY, ಪಾವತಿ ದಿನಾಂಕ (ಉದಾ. 15/01), DISPUTE ಮತ್ತು ಕಾರಣ, ಮಾತನಾಡಲು CALL ME, ಅಥವಾ STOP."),
}


def say(lang: str, key: str, **kw: Any) -> str:
    from .i18n import norm_lang
    i = {"en": 0, "hi": 1, "kn": 2}.get(norm_lang(lang), 0)
    return REPLY[key][i].format(**kw)


def parse_date(text: str, today: date) -> Optional[date]:
    """A date in plain words: 15th, 15 jan, 15/01, tomorrow, kal, in 3 days, next week, friday. None when there is none. Past dates roll to the next occurrence."""
    t = text.lower()
    if re.search(r"\b(tomorrow|kal)\b", t):
        return today + timedelta(days=1)
    if re.search(r"\b(parso|day after tomorrow)\b", t):
        return today + timedelta(days=2)
    m = re.search(r"\bin (\d{1,2}) days?\b|\b(\d{1,2}) din (mein|me|baad)\b", t)
    if m:
        return today + timedelta(days=int(m.group(1) or m.group(2)))
    if re.search(r"\b(next week|agle hafte|agla hafta)\b", t):
        return today + timedelta(days=7)
    if re.search(r"\b(end of (the )?month|month end|mahine ke end)\b", t):
        return (today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s\-]*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b", t)
    if m:
        day, mon = (int(m.group(1)), _MONTHS[m.group(2)]) if m.group(1) else (int(m.group(4)), _MONTHS[m.group(3)])
        return _roll(today, mon, day)
    m = re.search(r"\b(\d{1,2})[/\-.](\d{1,2})(?:[/\-.]\d{2,4})?\b", t)
    if m and 1 <= int(m.group(2)) <= 12:
        return _roll(today, int(m.group(2)), int(m.group(1)))
    m = re.search(r"\b(?:by |on |before )?(\d{1,2})(?:st|nd|rd|th)\b", t)
    if m:
        d = int(m.group(1))
        for add in (0, 1):
            mon = (today.month - 1 + add) % 12 + 1
            r = _roll(today, mon, d)
            if r and r > today and r.day == d:
                return r
    m = re.search(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\b", t)
    if m:
        ahead = (_DAYS[m.group(1)] - today.weekday()) % 7 or 7
        return today + timedelta(days=ahead)
    return None


def _roll(today: date, month: int, day: int, same_year: bool = False) -> Optional[date]:
    for yr in (today.year, today.year + 1):
        try:
            d = date(yr, month, day)
        except ValueError:
            continue
        if d > today:
            return d
    return None


def classify(text: str, today: date) -> Tuple[str, Dict[str, Any]]:
    t = " ".join((text or "").lower().replace("’", "'").split())[:400]
    if not t:
        return "unknown", {}
    nat = _native(t)
    if nat is not None:
        return nat
    if re.search(_RX["stop"], t):
        return "stop", {}
    if re.search(_RX["human"], t):
        return "human", {}
    if re.search(_RX["paid_claim"], t):
        return "paid_claim", {}
    if re.search(_RX["dispute"], t):
        reason = next((r for r, rx in _REASONS if re.search(rx, t)), "Other")
        return "dispute", {"reason": reason}
    d = parse_date(t, today)
    if d is not None and re.search(_PAY_WORDS, t):
        return "promise", {"date": d}
    if re.search(_PAY_WORDS, t) and not re.search(_RX["pay"], t) and not re.search(_RX["status"], t):
        return "promise", {"date": None}                                   # wants to pay but gave no usable date: ask for one
    if re.search(_RX["pay"], t):
        return "pay", {}
    if re.search(_RX["status"], t):
        return "status", {}
    if d is not None:
        return "promise", {"date": d}                                      # a bare date as the reply to a reminder reads as the promised date
    return "unknown", {}


_BARE_STOP = {"stop", "stop all", "unsubscribe", "opt out", "optout", "band karo", "mat bhejo"}


_STOP_SENDING = re.compile(r"(stop|dont|do not) (send|sending|message|messaging|texting|msg|messaging) ?(me)? ?(these |any more |more )?(reminders?|messages?|msgs?)?")


def is_bare_stop(text: str) -> bool:
    """A message that is nothing but a request to stop. Used when it quotes no reminder, so passing remarks never opt anyone out."""
    kept = "".join(c for c in (text or "").casefold() if unicodedata.category(c)[0] in "LMNZ")          # emoji and punctuation aside
    t = " ".join(kept.split())
    t = re.sub(r"^(please|pls|plz|kindly) | (please|pls|plz)$", "", t)
    if _STOP_SENDING.fullmatch(t):
        return True
    return t in _BARE_STOP or any(t == p for intent, phrases in _NATIVE if intent == "stop" for p in phrases)


def opt_out_number(store: Any, phone: Optional[str], now_iso: str, *, also: Optional[str] = None, only_messaged: bool = False, actor: str = "buyer") -> int:
    """Stop reminders to every buyer record with this number. ``only_messaged``: act only if this business has tried to reach the number."""
    found = store.buyers_with_mobile(phone) if phone else []
    if only_messaged and not any(b["messaged"] for b in found):
        return 0
    ids = {b["id"] for b in found} | ({also} if also else set())
    return sum(bool(store.opt_out(i, now_iso, actor=actor)) for i in sorted(ids))


def _fd(d: date, lang: str) -> str:
    from .buyer_page import fmt_date
    return fmt_date(d, lang)


def _rs(x: float) -> str:
    return rs(x)


def handle(store: Any, row: Dict[str, Any], text: str, *, today: date, now_iso: str, link_url: str, seller: str, outstanding: float, due_date: date, overdue_days: int, lang: str = "en") -> str:
    """Act on a buyer's reply to a reminder about ``row`` and return the answer to send. ``link_url`` is the buyer's page for this invoice."""
    intent, p = classify(text, today)
    inv = row["invoice_number"]
    link_id = (store.list_links(row["id"]) or [{"id": ""}])[-1]["id"]
    if intent == "stop":
        opt_out_number(store, normalize_mobile(row.get("buyer_mobile")), now_iso, also=row["buyer_id"])
        return say(lang, "stop", seller=seller)
    if row["status"] == "PAID" or outstanding <= 0:
        return say(lang, "settled", inv=inv, seller=seller)
    if intent == "human":
        store.add_event(row["id"], link_id, "recon", {"note": "buyer asked for a person to contact them (WhatsApp)"}, at=now_iso)
        return say(lang, "human", seller=seller)
    if intent == "paid_claim":
        if row["status"] != "DISPUTED":
            store.set_disputed(row["id"])
            store.add_event(row["id"], link_id, "dispute", {"reason": "Already paid", "note": text[:300]}, at=now_iso)
        return say(lang, "paid_claim", inv=inv, seller=seller)
    if intent == "dispute":
        if row["status"] != "DISPUTED":
            store.set_disputed(row["id"])
            store.add_event(row["id"], link_id, "dispute", {"reason": p["reason"], "note": text[:300]}, at=now_iso)
        return say(lang, "dispute", inv=inv, seller=seller, reason=p["reason"].lower())
    if intent == "promise":
        d = p["date"]
        if d is None or not (today < d <= today + timedelta(days=PROMISE_MAX_DAYS)):
            return say(lang, "ask_date", inv=inv, days=PROMISE_MAX_DAYS)
        if row["status"] == "DISPUTED":
            return say(lang, "disputed_first", inv=inv, seller=seller)
        store.set_promise(row["id"], d.isoformat())
        store.add_event(row["id"], link_id, "promise", {"date": d.isoformat()}, at=now_iso)
        return say(lang, "promise", inv=inv, amt=_rs(outstanding), date=_fd(d, lang))
    if intent == "pay":
        return say(lang, "pay", inv=inv, amt=_rs(outstanding), url=link_url)
    if intent == "status":
        when = say(lang, "overdue", n=overdue_days) if overdue_days > 0 else say(lang, "due_on", date=_fd(due_date, lang))
        return say(lang, "status", inv=inv, seller=seller, amt=_rs(outstanding), when=when, url=link_url)
    return say(lang, "unknown")
