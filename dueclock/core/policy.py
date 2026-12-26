"""Guard-rails for anything DueClock drafts or a person edits before it goes to a buyer (F-035). Pure checks over the text; a draft with any violation is
not exported. They block what is never acceptable in a collections message (threats, defamation, pressure, false legal claims, contacting third parties),
and anything the data does not support: an amount, a date or a section of law that was not given to the draft. A person can still write badly in ways
these rules do not see: they reduce risk, they do not replace reading the message."""
from __future__ import annotations

import re
from typing import Dict, Iterable, List

ALLOWED_SECTIONS = {"15", "16", "18", "43B(h)"}
_THREAT = re.compile(r"\b(fraud\w*|cheat\w*|crimin\w*|police|jail|arrest\w*|prosecut\w*|blacklist\w*|defam\w*|expos(e|ing)\b|ruin\w*|destroy\w*|harass\w*|goons?|dire consequences|or else|make you pay|stupid|idiot\w*|liar\w*|thief|thieves|shame)\b", re.I)
_THIRD = re.compile(r"\b(inform|tell|notify|contact|write to|warn|report to|approach)\b[^.\n]{0,50}\b(your (customers?|clients?|bank|employer|family|relatives|neighbou?rs|suppliers?)|credit bureau|cibil|social media|newspapers?|the public|everyone)\b", re.I)
_PUBLISH = re.compile(r"\b(post|publish|share|upload|announce)\b[^.\n]{0,40}\b(social media|facebook|instagram|twitter|linkedin|whatsapp (group|status)|online|newspapers?|the public|everyone)\b", re.I)
_FALSE_LEGAL = re.compile(r"\b(court (has )?(ordered|passed|decreed|directed)|decree[d]?|summons|warrant|we have (already )?(filed|initiated|started|lodged)\b[^.\n]{0,40}(suit|case|proceedings|complaint|petition)|legal action (has been|is being) taken)\b", re.I)
_PRESSURE = re.compile(r"\b(within (the next )?(\d+|one|two|three) hours?|final warning|last chance|today itself|immediately or|right now or)\b", re.I)
_DEMEAN = re.compile(r"\b(shame\w*|disgrace\w*|dishonest\w*|irresponsible|unethical|liars?|pathetic|ashamed|cheeky|negligent|deadbeats?|defaulters?)\b", re.I)
_GUILT = re.compile(r"\b(our (family|families|workers|employees|staff)\b[^.\n]{0,40}\b(starv\w*|suffer\w*|unpaid|depend\w*)|we (will|may|might) (have to )?(shut|close) (down|the (factory|business|unit))|on the verge of (closing|collapse|bankruptcy)|you are (hurting|killing|destroying) (us|our))\b", re.I)
_VAGUE = re.compile(r"\b((appropriate|necessary|strict|stringent|serious|severe|drastic|firm|further) (legal )?(action|steps|measures)|take (this|the matter) (further|seriously)|at your (own )?(risk|cost))\b", re.I)
_CAPS_OK = {"MSME", "MSMED", "GST", "GSTIN", "UPI", "INR", "UDYAM", "TDS", "PAN", "ITC", "NEFT", "RTGS", "IMPS", "DRAFT", "TREDS", "INV", "UTR", "IFSC"}
_DISPUTE_PATH = re.compile(r"\b(if you (believe|think|disagree|dispute|have (already )?paid|feel)|let us know|tell us|write to us|reply to this)\b", re.I)
_AMOUNT = re.compile(r"(?:\bRs\.?|₹|\bINR)\s?(\d[\d,]*(?:\.\d+)?)")
_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{4})\b")
_SECTION = re.compile(r"\bsection[s]? ([0-9]+[A-Za-z]*(?:\([a-z0-9]+\))?)", re.I)
MAX_LEN = {"reminder": 1200, "demand": 6000, "legal_draft": 8000}


def _norm_amount(s: str) -> str:
    return f"{float(s.replace(',', '')):.2f}"


def check(text: str, *, kind: str, seller: str, amounts: Iterable[float], dates: Iterable[str], needs_dispute_path: bool = True) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    add = lambda code, why, ex="": out.append({"code": code, "text": why, "excerpt": ex[:80]})
    for rx, code, why in ((_THREAT, "THREAT_OR_ABUSE", "Contains a threat, accusation or abusive word."), (_THIRD, "THIRD_PARTY", "Threatens to involve the buyer's customers, bank or the public."), (_PUBLISH, "THIRD_PARTY", "Threatens to publish the matter."),
                          (_FALSE_LEGAL, "FALSE_LEGAL_CLAIM", "Claims a court order or filed case; only say what has actually happened."), (_PRESSURE, "PRESSURE", "Uses an artificial deadline or final-warning pressure.")):
        m = rx.search(text)
        if m:
            add(code, why, m.group(0))
    for rx, code, why in ((_DEMEAN, "DEMEANING", "Judges or shames the buyer; stick to the invoice, the dates and the amounts."), (_GUILT, "GUILT_PRESSURE", "Uses guilt or the supplier's hardship as pressure; say what is owed and when, nothing more.")):
        m = rx.search(text)
        if m:
            add(code, why, m.group(0))
    if kind == "reminder":
        m = _VAGUE.search(text)
        if m:
            add("VAGUE_THREAT", "Hints at unspecified consequences. A reminder should say what is owed and how to pay or dispute, not what may follow.", m.group(0))
    words = re.findall(r"[A-Za-z][A-Za-z.]*", text)
    run = 0
    for w in words:
        if len(w) >= 3 and w.isupper() and w.strip(".") not in _CAPS_OK:
            run += 1
            if run == 3:
                add("SHOUTING", "Three or more words in capitals in a row read as shouting.", w)
                break
        else:
            run = 0
    if "!" in text and text.count("!") >= 2:
        add("EXCLAMATIONS", "Repeated exclamation marks read as pressure; use plain sentences.", "!!")
    ok_amounts = {f"{a:.2f}" for a in amounts}
    for m in _AMOUNT.finditer(text):
        if _norm_amount(m.group(1)) not in ok_amounts:
            add("UNSUPPORTED_AMOUNT", "An amount that does not come from the invoice calculation.", m.group(0))
    ok_dates = set(dates)
    for m in _DATE.finditer(text):
        if m.group(1) not in ok_dates:
            add("UNSUPPORTED_DATE", "A date that does not come from the invoice data.", m.group(0))
    for m in _SECTION.finditer(text):
        if m.group(1) not in ALLOWED_SECTIONS:
            add("UNSUPPORTED_SECTION", "Cites a section of law this tool does not support.", m.group(0))
    if seller and seller.lower() not in text.lower():
        add("NO_SENDER", "The message does not say who it is from.")
    if needs_dispute_path and not _DISPUTE_PATH.search(text):
        add("NO_DISPUTE_PATH", "The buyer is not told how to dispute or say they have paid.")
    if len(text) > MAX_LEN.get(kind, 6000):
        add("TOO_LONG", f"Longer than {MAX_LEN.get(kind, 6000)} characters.")
    return out
