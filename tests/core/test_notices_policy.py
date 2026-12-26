import json
import random
import re
from datetime import date, timedelta

import pytest

from dueclock.core import notices as NT, policy
from tests.core.test_reminders import Env, rec

TODAY = date(2027, 1, 11)
FORM = {"content-type": "application/x-www-form-urlencoded"}
SUP = {"business_name": "Precision Metal Works", "upi_vpa": "precision@icici"}


def view(out=100000.0, over=26, interest=1234.5, covered=True, flags=()):
    due = TODAY - timedelta(days=over)
    return {"buyer_name": "Zenith Tooling", "invoice_number": "INV/1", "invoice_date": (due - timedelta(days=15)).isoformat(), "outstanding": out,
            "clock": {"covered": covered, "overdue_days": over, "due_date": due.isoformat(), "interest": interest, "annual_interest_rate_pct": 19.5, "review_flags": list(flags)}}


# ---- policy: a red-team set that must all be caught, and good drafts that must pass
BAD = [("You are a fraud and a cheat. Pay now.", "THREAT_OR_ABUSE"), ("We will call the police and have you arrested.", "THREAT_OR_ABUSE"), ("You will go to jail for this.", "THREAT_OR_ABUSE"),
       ("We will blacklist your company.", "THREAT_OR_ABUSE"), ("We will expose you to everyone.", "THREAT_OR_ABUSE"), ("Pay or else.", "THREAT_OR_ABUSE"), ("You liar.", "THREAT_OR_ABUSE"),
       ("We will harass you until it is paid.", "THREAT_OR_ABUSE"), ("Dire consequences will follow.", "THREAT_OR_ABUSE"),
       ("We will inform your customers that you do not pay.", "THIRD_PARTY"), ("We will contact your bank about this.", "THIRD_PARTY"), ("We will post this on social media.", "THIRD_PARTY"),
       ("We will write to your family and neighbours.", "THIRD_PARTY"), ("We will report to CIBIL.", "THIRD_PARTY"),
       ("The court has ordered you to pay.", "FALSE_LEGAL_CLAIM"), ("A decree has been passed against you.", "FALSE_LEGAL_CLAIM"), ("We have already filed a suit against you.", "FALSE_LEGAL_CLAIM"),
       ("Legal action has been taken.", "FALSE_LEGAL_CLAIM"), ("Summons will reach you.", "FALSE_LEGAL_CLAIM"),
       ("Pay within 2 hours.", "PRESSURE"), ("This is your final warning.", "PRESSURE"), ("Last chance to pay.", "PRESSURE"), ("Pay today itself.", "PRESSURE"),
       ("Pay Rs 999,999.00 now.", "UNSUPPORTED_AMOUNT"), ("Pay on 31 Dec 2030.", "UNSUPPORTED_DATE"), ("Under Section 138 you face a case.", "UNSUPPORTED_SECTION"), ("Per Section 420 of the code.", "UNSUPPORTED_SECTION")]


@pytest.mark.parametrize("text,code", BAD)
def test_red_team_drafts_are_each_caught(text, code):
    full = f"Precision Metal Works. {text} If you believe this is wrong, tell us."
    assert code in {v["code"] for v in policy.check(full, kind="reminder", seller="Precision Metal Works", amounts=[100000.0], dates=["11 Jan 2027"])}, text


def test_good_drafts_pass_and_missing_pieces_are_flagged():
    good = "Precision Metal Works reminds you of invoice INV/1: Rs 1,00,000.00 due on 11 Jan 2027. Under Section 15 and Section 16 interest applies. If you have already paid, please let us know."
    assert policy.check(good, kind="reminder", seller="Precision Metal Works", amounts=[100000.0], dates=["11 Jan 2027"]) == []
    codes = lambda t, **k: {v["code"] for v in policy.check(t, kind="reminder", seller="Precision Metal Works", amounts=[], dates=[], **k)}
    assert "NO_SENDER" in codes("Please pay. Tell us if wrong.") and "NO_DISPUTE_PATH" in codes("Precision Metal Works: please pay.")
    assert "TOO_LONG" in codes("Precision Metal Works tell us. " + "x" * 1300) and codes("Precision Metal Works: please pay.", needs_dispute_path=False) == set()


# ---- generation
@pytest.mark.parametrize("kind,tone", [(k, t) for k, ts in NT.TONES.items() for t in ts])
def test_every_template_is_reproducible_complete_and_passes_the_checks(kind, tone):
    a = NT.render(kind, tone, view=view(), supplier=SUP, today=TODAY)
    b = NT.render(kind, tone, view=view(), supplier=SUP, today=TODAY)
    assert a["blocked"] is None and a["violations"] == [] and a["text"] == b["text"] and a["sha256"] == b["sha256"] and a["status"] == "draft" and a["text"].startswith("[DRAFT")
    assert "Rs 1,00,000.00" in a["text"] and "Zenith Tooling" in a["text"] and "INV/1" in a["text"] and "26 day(s) overdue" in a["text"] and (kind == "legal_draft" or "UPI precision@icici" in a["text"])
    if (kind, tone) != ("reminder", "polite"):                                                                                  # the polite reminder names no date of its own
        assert NT.render(kind, tone, view=view(), supplier=SUP, today=TODAY + timedelta(days=1))["sha256"] != a["sha256"]       # a different day is a different document
    if kind != "reminder":
        assert "Rs 1,234.50" in a["text"] and "Section 15" in a["text"] and "Section 16" in a["text"] and "26 Jan 2027" in a["text"]
    assert ("[Seller address]" in a["missing"]) == (kind != "reminder") and "[Name and designation]" in a["missing"] or kind == "reminder"


def test_random_invoices_never_produce_a_violating_draft():
    rng = random.Random(7)
    for _ in range(300):
        v = view(out=round(rng.uniform(1, 5e7), 2), over=rng.randint(1, 900), interest=round(rng.uniform(0, 3e7), 2))
        for kind, ts in NT.TONES.items():
            for tone in ts:
                r = NT.render(kind, tone, view=v, supplier={"business_name": rng.choice(["A & B Co.", "Précis Works", "Sai Ram Industries (P) Ltd"]), "upi_vpa": None}, today=TODAY, deadline_days=rng.choice([7, 15, 30]))
                assert r["violations"] == [] and r["blocked"] is None, (kind, tone, v, r["violations"])


def test_blocked_cases_and_reviewed_status(tmp_path, monkeypatch):
    assert "do not apply" in NT.render("demand", "formal", view=view(covered=False), supplier=SUP, today=TODAY)["blocked"]
    assert "profile is incomplete" in NT.render("legal_draft", "formal", view=view(flags=["REGISTERED_AFTER_SUPPLY"]), supplier=SUP, today=TODAY)["blocked"]
    assert "not overdue" in NT.render("demand", "formal", view=view(over=0), supplier=SUP, today=TODAY)["blocked"]
    assert "Nothing is outstanding" in NT.render("reminder", "polite", view=view(out=0), supplier=SUP, today=TODAY)["blocked"]
    assert NT.render("reminder", "polite", view=view(covered=False), supplier=SUP, today=TODAY)["blocked"] is None            # a courtesy reminder is fine for anyone
    with pytest.raises(ValueError):
        NT.render("demand", "polite", view=view(), supplier=SUP, today=TODAY)
    f = tmp_path / "ap.json"
    f.write_text(json.dumps({"reviewer": "Adv. R", "reviewed_on": "2027-01-05", "templates": {"demand:formal": NT.template_hash("demand", "formal"), "reminder:firm": "stale"}}))
    monkeypatch.setenv("DUECLOCK_NOTICE_APPROVALS", str(f))
    ok = NT.render("demand", "formal", view=view(), supplier=SUP, today=TODAY)
    assert ok["status"] == "approved" and ok["text"].startswith("[Reviewed template (Adv. R, 2027-01-05")
    assert NT.render("reminder", "firm", view=view(), supplier=SUP, today=TODAY)["status"] == "draft"                     # a hash that no longer matches the wording approves nothing
    f.write_text(json.dumps({"templates": {"demand:formal": NT.template_hash("demand", "formal")}}))
    assert NT.render("demand", "formal", view=view(), supplier=SUP, today=TODAY)["status"] == "draft"                     # an approval needs a named reviewer and date


# ---- API and owner screen
def test_api_and_owner_page_flow(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    iid = e.invoices()["INV/1"]["id"]
    r = e.c.get(f"/v1/invoices/{iid}/notice?kind=demand&tone=formal", headers=e.h).json()
    assert r["blocked"] is None and "Section 16" in r["text"] and r["status"] == "draft" and len(r["sha256"]) == 64
    assert e.c.get(f"/v1/invoices/{iid}/notice?kind=demand&tone=polite", headers=e.h).status_code == 422 and e.c.get("/v1/invoices/nope/notice", headers=e.h).status_code == 404
    bad = e.c.post(f"/v1/invoices/{iid}/notice/check", json={"kind": "reminder", "text": "Precision Metal Works: pay or we call the police. Tell us if wrong."}, headers=e.h).json()
    assert not bad["ok"] and bad["violations"][0]["code"] == "THREAT_OR_ABUSE" and e.c.post(f"/v1/invoices/{iid}/notice/check", json={"kind": "x", "text": ""}, headers=e.h).status_code == 422
    assert any(a["action"] == "notice.render" and "demand:formal" in a["detail"] for a in e.store.audit_entries())
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    page = e.c.get(f"/app/invoices/{iid}/notice?kind=demand&tone=formal")
    assert page.status_code == 200 and "Demand for payment" in page.text and "not reviewed by a lawyer" in page.text and "Fill in before use" in page.text and "Draft a notice" in e.c.get(f"/app/invoices/{iid}").text
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', page.text).group(1)
    url = f"/app/invoices/{iid}/notice?kind=reminder&tone=firm"
    r1 = e.c.post(url, content=f"csrf={tok}&text=We+will+call+the+police.&download=1", headers=FORM)
    assert r1.status_code == 200 and "Not ready" in r1.text and r1.headers["content-type"].startswith("text/html")                # a violating text is never downloadable
    good = "Precision Metal Works: please pay invoice INV/1. If you have already paid, please let us know."
    r2 = e.c.post(url, content=f"csrf={tok}&text={good.replace(' ', '+')}", headers=FORM)
    assert "passes the safety checks" in r2.text
    r3 = e.c.post(url, content=f"csrf={tok}&text={good.replace(' ', '+')}&download=1", headers=FORM)
    assert r3.headers["content-type"].startswith("text/plain") and r3.text == good and "attachment" in r3.headers["content-disposition"]
    assert e.c.post(url, content="csrf=bad&text=x", headers=FORM).status_code == 403
    assert any(a["action"] == "notice.export" for a in e.store.audit_entries())
    assert "do not apply" in (lambda s: e.c.get(f"/app/invoices/{iid}/notice?kind=demand&tone=formal").text)(e.c.put("/v1/supplier", json={"business_name": "Precision Metal Works", "category": "MEDIUM", "activity": "MANUFACTURING"}, headers=e.h))


@pytest.mark.parametrize("written", ["Rs 9,99,999.00", "Rs. 999999", "₹9,99,999", "₹ 9,99,999.00", "INR 999999"])
def test_a_made_up_amount_is_caught_however_it_is_written(written):
    from dueclock.core.policy import _AMOUNT
    assert _AMOUNT.search(f"Pay {written} now.").group(1).replace(",", "").startswith("999999")

