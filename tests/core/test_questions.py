import re
from datetime import date, timedelta

import pytest

from dueclock.core.money import rupees_sign

from dueclock.core import questions as Q
from tests.core.test_reminders import Env, rec

TODAY = date(2027, 1, 11)
SPEC = [("Zenith Tooling", "2026-11-01", 100000), ("Zenith Tooling", "2026-12-10", 50000), ("Orbit Parts", "2026-12-01", 75000), ("Crest Metals", "2027-01-02", 20000),
        ("Delta Works", "2027-01-08", 30000), ("Echo Tools", "2026-10-01", 200000), ("Fresh Foods", "2026-12-30", 10000), ("Paid Co", "2026-11-05", 5000)]


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path, records=[rec(n, buyer=b, date_=d, amount=a, pending=0 if b == "Paid Co" else None) for n, (b, d, a) in enumerate(SPEC, 1)])
    e.store.db.execute("UPDATE invoices SET status = 'DISPUTED' WHERE tenant_id = ? AND invoice_number = 'INV/6'", (e.store.tid,))
    e.store.db.execute("UPDATE invoices SET promised_date = '2027-01-20' WHERE tenant_id = ? AND invoice_number = 'INV/7'", (e.store.tid,))
    return e


def raw(e):
    """Independent of the engine and of questions.py: straight from the tables, due = invoice date + 15 days (every buyer here has no written agreement)."""
    rows = e.store.db.query("SELECT i.invoice_number n, b.name buyer, i.outstanding_paise p, i.invoice_date d, i.status s, i.promised_date pr FROM invoices i JOIN buyers b ON b.id = i.buyer_id WHERE i.tenant_id = ? AND i.outstanding_paise > 0", (e.store.tid,))
    out = []
    for r in rows:
        due = date.fromisoformat(r["d"]) + timedelta(days=15)
        out.append({"n": r["n"], "buyer": r["buyer"], "rs": r["p"] / 100, "over": (TODAY - due).days, "s": r["s"], "pr": r["pr"]})
    return out


def ask(e, q):
    return e.c.get("/v1/ask", params={"q": q}, headers=e.h).json()


def nums(res):
    return sorted(x["invoice"] for x in res["rows"])


def test_fifty_questions_match_an_independent_query_of_the_tables(env):
    R, n_checked = raw(env), 0
    def inv(pred):
        return sorted(r["n"] for r in R if pred(r))
    def tot(pred):
        return sum(r["rs"] for r in R if pred(r))
    for days in (0, 10, 15, 20, 25, 30, 45, 56, 60, 80, 90):
        for phrase in (f"Who owes me over {days} days?", f"which invoices are overdue more than {days} days"):
            a = ask(env, phrase)
            assert a["intent"] == "overdue_over" and nums(a) == inv(lambda r: r["over"] > days), phrase
            expected = rupees_sign(tot(lambda r: r["over"] > days)) if inv(lambda r: r["over"] > days) else "No invoice is overdue"
            assert expected in a["answer"], phrase
            n_checked += 1
    for buyer, first in (("Zenith Tooling", "Zenith"), ("Orbit Parts", "Orbit"), ("Crest Metals", "crest metals"), ("Echo Tools", "echo"), ("Fresh Foods", "Fresh Foods"), ("Delta Works", "Delta")):
        for phrase in (f"How much does {first} owe?", f"what does {first} owe me"):
            a = ask(env, phrase)
            assert a["intent"] == "buyer_outstanding" and a["buyer"] == buyer and nums(a) == inv(lambda r: r["buyer"] == buyer), phrase
            assert f"{rupees_sign(tot(lambda r: r['buyer'] == buyer))}" in a["answer"]
            n_checked += 1
    for days in (3, 7, 14, 30):
        a = ask(env, f"What is due in the next {days} days?")
        assert a["intent"] == "due_soon" and nums(a) == inv(lambda r: -days <= -r["over"] <= days and r["over"] <= 0), days
        n_checked += 1
    for k in (1, 2, 3, 5):
        a = ask(env, f"Top {k} buyers by outstanding")
        by = {}
        for r in R:
            by[r["buyer"]] = by.get(r["buyer"], 0) + r["rs"]
        want = [b for b, _ in sorted(by.items(), key=lambda kv: (-kv[1], kv[0]))[:k]]
        assert [b["buyer"] for b in a["buyers"]] == want, k
        n_checked += 1
    assert ask(env, "How much is outstanding?")["answer"].startswith(f"{rupees_sign(tot(lambda r: True))}")
    od = ask(env, "How much is overdue?")
    assert od["intent"] == "total_overdue" and nums(od) == inv(lambda r: r["over"] > 0) and f"{rupees_sign(tot(lambda r: r['over'] > 0))}" in od["answer"]
    assert nums(ask(env, "Which invoices are disputed?")) == inv(lambda r: r["s"] == "DISPUTED") == ["INV/6"]
    assert nums(ask(env, "Who promised to pay?")) == inv(lambda r: r["pr"]) == ["INV/7"] and ask(env, "Who promised to pay?")["rows"][0]["promised_date"] == "2027-01-20"
    c = ask(env, "How many invoices are overdue?")
    assert c["intent"] == "count_overdue" and f"{len(inv(lambda r: r['over'] > 0))} invoice" in c["answer"]
    big = ask(env, "Largest overdue invoice")
    assert nums(big) == ["INV/6"] and ask(env, "biggest invoice")["intent"] == "largest_invoice"
    n_checked += 9
    assert n_checked >= 50


def test_interest_answer_matches_the_engine_and_unknown_questions_are_refused(env):
    a = ask(env, "How much interest has accrued?")
    ids = {i["id"]: i for i in env.c.get("/v1/invoices", headers=env.h).json()["invoices"]}
    assert a["intent"] == "interest" and f"{rupees_sign(sum(v['clock']['interest'] for v in ids.values() if v['clock']['is_overdue']))}" in a["answer"]
    for q in ("delete all invoices", "'; DROP TABLE invoices; --", "what is the weather", "   "):
        r = ask(env, q) if q.strip() else env.c.get("/v1/ask", params={"q": q}, headers=env.h).json()
        assert r["intent"] in ("unknown", "none") and r["rows"] == [] and "Try" in r["answer"] or r["intent"] == "none"
    assert env.c.get("/v1/ask", params={"q": "x" * 301}, headers=env.h).status_code == 422 and env.c.get("/v1/ask", params={"q": "hi"}).status_code == 401
    assert Q.answer("who owes me over 5 days", [])["answer"] == "No invoice is overdue by more than 5 days."


def test_only_this_businesses_invoices_are_in_reach_and_owner_page_works(env):
    other, key = env.app.state.control.create_tenant("Other Co")
    env.c.put("/v1/supplier", json={"business_name": "Other", "category": "MICRO", "activity": "MANUFACTURING"}, headers={"X-API-Key": key})
    env.c.post("/v1/connector/sync", json={"connector_version": "t", "records": [rec(1, buyer="Secret Buyer", date_="2026-10-01", amount=999999)]}, headers={"X-API-Key": key})
    assert "Secret" not in str(ask(env, "Top 10 buyers by outstanding")) and "Secret" not in str(ask(env, "How much does Secret owe?"))
    env.c.post("/app/login", content="key=" + env.h["X-API-Key"], headers={"content-type": "application/x-www-form-urlencoded"})
    page = env.c.get("/app/ask", params={"q": "Who owes me over 45 days?"}).text
    assert "Echo Tools" in page and "/app/invoices/" in page and "Ask about your receivables" in page and "Secret" not in page
    assert "<script>alert" not in env.c.get("/app/ask", params={"q": "<script>alert(1)</script>"}).text and "&lt;script&gt;" in env.c.get("/app/ask", params={"q": "<script>"}).text


def ask2(e, q, prev):
    return e.c.get("/v1/ask", params={"q": q, "prev": prev}, headers=e.h).json()


def test_follow_up_questions_are_rewritten_into_full_questions_and_shown(env):
    r = ask2(env, "and 30 days?", "Who owes me over 45 days?")
    assert r["intent"] == "overdue_over" and r["interpreted_as"] == "Who owes me over 30 days?" and nums(r) == nums(ask(env, "Who owes me over 30 days?"))
    r = ask2(env, "what about Orbit", "Who owes me over 45 days?")
    assert r["intent"] == "buyer_outstanding" and r["interpreted_as"] == "How much does Orbit Parts owe?" and "Orbit Parts owes" in r["answer"]
    r = ask2(env, "top 2", "Top 5 buyers by outstanding")
    assert r["intent"] == "top_buyers" and len(r["buyers"]) == 2 and r["interpreted_as"] == "Top 2 buyers by outstanding"
    r = ask2(env, "and 14", "What is due in the next 7 days?")
    assert r["intent"] == "due_soon" and r["days"] == 14
    assert "interpreted_as" not in ask2(env, "How much is overdue?", "Who owes me over 45 days?")                  # a complete question is never rewritten
    assert "interpreted_as" not in ask2(env, "How much does Echo owe?", "Top 5 buyers by outstanding")
    assert ask2(env, "banana", "Top 5 buyers by outstanding")["intent"] == "unknown"                              # no guessing when the rewrite finds nothing
    assert ask2(env, "and 30 days", "banana")["intent"] == "unknown" and "interpreted_as" not in ask(env, "and 30 days")
    env.c.post("/app/login", content="key=" + env.h["X-API-Key"], headers={"content-type": "application/x-www-form-urlencoded"})
    page = env.c.get("/app/ask", params={"q": "what about Orbit", "prev": "Who owes me over 45 days?"}).text
    assert "Read as: How much does Orbit Parts owe?" in page and 'name="prev" value="How much does Orbit Parts owe?"' in page


def test_hindi_and_hinglish_phrasings_reach_the_same_intents(env):
    cases = {"kitna baaki hai": "total_outstanding", "बकाया कितना है": "total_outstanding", "overdue kitna hai": "total_overdue", "कितना लेट": "total_overdue",
             "sabse zyada kiska baaki hai": "top_buyers", "सबसे ज्यादा": "top_buyers", "byaj kitna laga": "interest", "ब्याज": "interest", "vivad wale bill": "disputed",
             "kis kis ne wada kiya": "promised", "kaun kaun dega": "who_owes", "45 din se zyada late": "overdue_over"}
    for text, intent in cases.items():
        assert ask(env, text)["intent"] == intent, (text, ask(env, text)["intent"])
    assert nums(ask(env, "45 din se zyada late")) == nums(ask(env, "Who owes me over 45 days?"))                   # same rows as the English question
    assert ask(env, "kuch bhi random")["intent"] == "unknown"                                                       # no guessing


@pytest.mark.parametrize("question", ["who is late", "Who has not paid?", "overdue buyers"])
def test_who_is_late_is_understood(question):
    items = [{"id": "1", "number": "A/1", "buyer": "Zed", "outstanding": 10.0, "overdue_days": 3, "days_remaining": -3, "interest": 0.0, "covered": True, "status": "OPEN", "promised": None}]
    r = Q.answer(question, items)
    assert r["intent"] == "who_overdue" and r["answer"] == "1 buyer is late: Zed."


@pytest.mark.parametrize("question,text", [("which invoices are disputed", "No open invoice is disputed."), ("who promised to pay", "No buyer has an open promise to pay."),
                                           ("how many invoices are overdue", "No invoice is overdue.")])
def test_nothing_to_report_is_said_plainly(question, text):
    assert Q.answer(question, [])["answer"] == text
