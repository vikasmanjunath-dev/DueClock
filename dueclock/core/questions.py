"""Plain-language questions about receivables (F-037). No model and no generated SQL: the question is matched to one of a fixed set of read-only,
parameterised intents, computed over the owner's own invoices, and every answer lists the invoices it rests on. A question it does not recognise is
refused with examples, never guessed. Only the signed-in business's data is ever in reach."""
from __future__ import annotations
from .money import counted, rupees_sign

import re
from typing import Any, Dict, List, Optional

EXAMPLES = ["Who owes me over 45 days?", "How much is overdue?", "How much does Zenith owe?", "Top 5 buyers by outstanding", "What is due in the next 7 days?",
            "Which invoices are disputed?", "How much interest has accrued?", "Largest overdue invoice", "Who promised to pay?", "How many invoices are overdue?"]
_NUM = re.compile(r"(\d+)")


def _inr(x: float) -> str:
    return rupees_sign(x)


def _cite(it: Dict[str, Any]) -> Dict[str, Any]:
    return {"invoice_id": it["id"], "invoice": it["number"], "buyer": it["buyer"], "outstanding": round(it["outstanding"], 2), "overdue_days": it["overdue_days"], "status": it["status"]}


def _num(text: str, default: int) -> int:
    m = _NUM.search(text)
    return int(m.group(1)) if m else default


def _buyer(text: str, items: List[Dict[str, Any]]) -> Optional[str]:
    names = {}
    for it in items:
        names[it["buyer"]] = re.sub(r"[^a-z0-9 ]+", " ", it["buyer"].lower()).split()
    t = " " + " ".join(re.sub(r"[^a-z0-9 ]+", " ", text.lower()).split()) + " "
    hits = [n for n, toks in names.items() if (" " + " ".join(toks) + " ") in t or any(len(w) >= 4 and f" {w} " in t for w in toks[:1])]
    return max(hits, key=len) if len(hits) >= 1 and len({h.lower() for h in hits}) == 1 else (None if not hits else "?")


_MARK = re.compile(r"^(and|what about|how about|same for|same but|only|just|make it|now|also|then|for|what if)\b")


def _full(q: str, prev_intent: str, prev_q: str, items: List[Dict[str, Any]]) -> Optional[str]:
    """A short follow-up ('what about Orbit', 'and 30 days', 'top 10') rewritten into a complete question using the previous one, or None."""
    n = _NUM.search(q)
    if n and prev_intent == "overdue_over":
        return f"Who owes me over {int(n.group(1))} days?"
    if n and prev_intent == "due_soon":
        return f"What is due in the next {int(n.group(1))} days?"
    if n and prev_intent == "top_buyers":
        return f"Top {int(n.group(1))} buyers by outstanding"
    b = _buyer(q, items)
    if b and b != "?":
        return f"How much does {b} owe?"
    return None


def answer(question: str, items: List[Dict[str, Any]], previous: Optional[str] = None) -> Dict[str, Any]:
    """With ``previous`` (the question asked just before), a short follow-up is rewritten into a full question first; the rewrite is shown as ``interpreted_as``."""
    first = _answer(question, items)
    q = " ".join((question or "").lower().split())[:300]
    if previous and q and (first["intent"] in ("unknown", "none") or (_MARK.match(q) and len(q.split()) <= 6 and first["intent"] in ("buyer_outstanding", "who_owes"))):
        rewritten = _full(q, _answer(previous, items)["intent"], previous, items)
        if rewritten:
            res = _answer(rewritten, items)
            if res["intent"] not in ("unknown", "none"):
                return {**res, "interpreted_as": rewritten}
    return first


_HINGLISH = (
    (r"(\d+)\s*(din|दिन)\s*(se|से)\s*(zyada|jyada|ज्यादा|अधिक)\s*(late|overdue|देर|लेट)?", r"who owes me over \1 days"),
    (r"kitna\s+(baaki|bakaya|bakaaya|pending)|(baaki|bakaya|bakaaya)\s+kitna|कुल बकाया|कितना बकाया|बकाया कितना|कितना बाकी|बाकी कितना", "how much is outstanding"),
    (r"(late|overdue|der)\s+kitna|kitna\s+(late|overdue)|कितना\s*(देर|लेट|ओवरडू)", "how much is overdue"),
    (r"sabse\s+(zyada|jyada|bada)|सबसे\s*(ज्यादा|ज़्यादा|बड़ा)", "top 5 buyers by outstanding"),
    (r"\bbyaj\b|ब्याज|ब्याज कितना", "how much interest has accrued"),
    (r"vivad|विवाद|dispute\s*wale", "which invoices are disputed"),
    (r"\bwada\b|\bvaada\b|वादा|promise\s+kiya", "who promised to pay"),
    (r"kaun\s+kaun|kis\s+kis\s+ne|कौन\s+कौन|किस\s+किस\s+ने", "who owes me"),
)


def _hinglish(q: str) -> str:
    """Common Hindi, Hinglish and Devanagari phrasings rewritten to the English phrase the intents already understand. Unreviewed draft wording; answers stay in English."""
    for rx, rep in _HINGLISH:
        if re.search(rx, q):
            return re.sub(rx, rep, q, count=1) if "\\1" in rep else rep
    return q


def _answer(question: str, items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """items: one dict per invoice with outstanding > 0 (id, number, buyer, outstanding, overdue_days, days_remaining, interest, covered, status, promised)."""
    q = _hinglish(" ".join((question or "").lower().split())[:300])
    open_ = [i for i in items if i["outstanding"] > 0]
    od = [i for i in open_ if i["overdue_days"] > 0]

    def out(intent: str, text: str, rows: List[Dict[str, Any]], **extra: Any) -> Dict[str, Any]:
        return {"intent": intent, "answer": text, "rows": rows[:50], "row_count": len(rows), **extra}

    if not q:
        return out("none", "Ask something like: " + "; ".join(EXAMPLES[:3]), [])
    if re.search(r"\b(top|biggest|largest|highest)\b.*\bbuyers?\b|\bbuyers?\b.*\b(top|biggest|largest|highest)\b|\bwho owes (me )?the most\b", q):
        n = _num(q, 5)
        agg: Dict[str, float] = {}
        for i in open_:
            agg[i["buyer"]] = agg.get(i["buyer"], 0.0) + i["outstanding"]
        top = sorted(agg.items(), key=lambda kv: (-kv[1], kv[0]))[:max(1, min(n, 50))]
        rows = [_cite(i) for i in open_ if i["buyer"] in {b for b, _ in top}]
        return out("top_buyers", "; ".join(f"{b} {_inr(v)}" for b, v in top) or "Nothing is outstanding.", rows, buyers=[{"buyer": b, "outstanding": round(v, 2)} for b, v in top])
    if re.search(r"\b(largest|biggest|highest)\b.*\binvoice\b", q):
        pool = od if "overdue" in q else open_
        if not pool:
            return out("largest_invoice", "No matching invoice.", [])
        m = max(pool, key=lambda i: (i["outstanding"], i["number"]))
        return out("largest_invoice", f"{m['buyer']} invoice {m['number']}: {_inr(m['outstanding'])}" + (f", {m['overdue_days']} days overdue." if m["overdue_days"] > 0 else "."), [_cite(m)])
    if re.search(r"\bdisput", q):
        rows = [i for i in open_ if i["status"] == "DISPUTED"]
        return out("disputed", f"{counted(len(rows), 'invoice is', 'invoices are')} disputed, {_inr(sum(i['outstanding'] for i in rows))}." if rows else "No open invoice is disputed.", [_cite(i) for i in rows])
    if re.search(r"\bpromis", q):
        rows = [i for i in open_ if i.get("promised")]
        return out("promised", f"{counted(len(rows), 'promise')} to pay on open invoices." if rows else "No buyer has an open promise to pay.", [{**_cite(i), "promised_date": i["promised"]} for i in rows])
    if re.search(r"\binterest\b", q):
        rows = [i for i in od if i["covered"] and i["interest"] > 0]
        return out("interest", f"Interest accrued on overdue invoices: {_inr(sum(i['interest'] for i in rows))} across {counted(len(rows), 'invoice')} (statutory rate, calculated by DueClock).", [_cite(i) for i in rows])
    if re.search(r"\b(due|falling due|coming due)\b.*\b(next|within|in)\b|\bdue (this|next) week\b|\bdue soon\b", q) and "overdue" not in q.replace("not overdue", ""):
        n = 7 if "week" in q or "soon" in q else _num(q, 7)
        rows = [i for i in open_ if i["overdue_days"] <= 0 and 0 <= i["days_remaining"] <= n]
        return out("due_soon", f"{counted(len(rows), 'invoice falls', 'invoices fall')} due in the next {n} days, {_inr(sum(i['outstanding'] for i in rows))}." if rows else f"Nothing falls due in the next {n} days.", [_cite(i) for i in rows], days=n)
    if re.search(r"\bhow many\b.*\boverdue\b|\bnumber of\b.*\boverdue\b", q):
        return out("count_overdue", f"{counted(len(od), 'invoice is', 'invoices are')} overdue." if od else "No invoice is overdue.", [_cite(i) for i in od])
    m = re.search(r"\b(over|more than|above|beyond|older than|longer than|past)\s+(\d+)\s*days?\b|\b(\d+)\s*\+?\s*days?\s+(overdue|late|old)\b|\boverdue\s+(by\s+)?(more than|over|above)?\s*(\d+)\s*days?\b", q)
    if m and re.search(r"\b(owe|owes|who|which|list|show|invoices?|buyers?)\b", q):
        n = int(next(g for g in m.groups() if g and g.isdigit()))
        rows = [i for i in od if i["overdue_days"] > n]
        who = sorted({i["buyer"] for i in rows})
        return out("overdue_over", (f"{counted(len(who), 'buyer owes', 'buyers owe')} {_inr(sum(i['outstanding'] for i in rows))} on {counted(len(rows), 'invoice')} overdue by more than {n} days: " + ", ".join(who) + ".") if rows else f"No invoice is overdue by more than {n} days.", [_cite(i) for i in sorted(rows, key=lambda i: -i["overdue_days"])], days=n)
    if re.search(r"\b(owe|owes|owed|outstanding from|receivable from)\b", q) and not re.search(r"\bwho\b", q):
        b = _buyer(q, items)
        if b == "?":
            return out("buyer_ambiguous", "More than one buyer matches; use the full name.", [])
        if b:
            rows = [i for i in open_ if i["buyer"] == b]
            return out("buyer_outstanding", f"{b} owes {_inr(sum(i['outstanding'] for i in rows))} on {counted(len(rows), 'invoice')}; {_inr(sum(i['outstanding'] for i in rows if i['overdue_days'] > 0))} is overdue.", [_cite(i) for i in rows], buyer=b)
    if re.search(r"\boverdue\b|\bpast due\b|\blate\b", q) and re.search(r"\bhow much\b|\btotal\b|\bsum\b", q):
        return out("total_overdue", f"{_inr(sum(i['outstanding'] for i in od))} is overdue on {counted(len(od), 'invoice')}.", [_cite(i) for i in od])
    if re.search(r"\boutstanding\b|\breceivables?\b|\bowed to me\b|\bhow much (do|does|is)\b", q) and re.search(r"\bhow much\b|\btotal\b", q):
        return out("total_outstanding", f"{_inr(sum(i['outstanding'] for i in open_))} is outstanding on {counted(len(open_), 'invoice')}.", [_cite(i) for i in open_])
    if re.search(r"\bwho\b.*\bowe", q):
        return out("who_owes", f"{counted(len({i['buyer'] for i in open_}), 'buyer owes', 'buyers owe')} {_inr(sum(i['outstanding'] for i in open_))}.", [_cite(i) for i in open_])
    if re.search(r"\bwho\b.*\b(late|overdue|not paid|unpaid)\b|\boverdue (buyers|invoices)\b", q):
        who = sorted({i["buyer"] for i in od})
        return out("who_overdue", (f"{counted(len(who), 'buyer is', 'buyers are')} late: " + ", ".join(who) + ".") if od else "No invoice is overdue.", [_cite(i) for i in sorted(od, key=lambda i: -i["overdue_days"])])
    return out("unknown", "I could not match that to a question I can answer reliably. Try: " + "; ".join(EXAMPLES[:5]), [])
