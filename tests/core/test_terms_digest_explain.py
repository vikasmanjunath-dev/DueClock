import re
from datetime import date

import pytest

from dueclock.core import digest as DG, explain as EX, gstin as G, rule_index
from tests.core.test_reminders import Env, rec, at

FORM = {"content-type": "application/x-www-form-urlencoded"}
VALID = "27AAPFU0939F1ZV"


# ---- F-041
def test_gstin_known_number_checks_out_and_each_mistake_is_explained():
    ok = G.check(VALID.lower())
    assert ok["ok"] and ok["state"] == "27" and ok["pan"] == "AAPFU0939F" and ok["holder"] == "firm or LLP"
    assert G.fix_check_char(VALID[:14]) == VALID
    bad = [("", "No GSTIN"), ("27AAPFU0939F1Z", "15 characters"), ("27AAPFU0939F1ZX", "should be V"), ("00AAPFU0939F1ZV", "state code"), ("27AAPFU09391FZV", "pattern"), ("27aapfu0939f1z!", "pattern")]
    for g, word in bad:
        r = G.check(g)
        assert not r["ok"] and word in " ".join(r["reasons"]) and r["state"] is None, g
    for n in range(40):                                                       # every number we generate verifies, and any single-character change is caught
        base = f"{n % 38 + 1:02d}ABCDE{1000 + n}K1Z"
        good = G.fix_check_char(base)
        assert G.check(good)["ok"]
        flipped = good[:5] + ("B" if good[5] != "B" else "C") + good[6:]
        assert not G.check(flipped)["ok"]


def test_supplier_profile_rejects_a_mistyped_gstin_with_a_reason(tmp_path):
    e = Env(tmp_path)
    r = e.c.put("/v1/supplier", json={"business_name": "X", "category": "MICRO", "activity": "MANUFACTURING", "gstin": "27AAPFU0939F1ZX"}, headers=e.h)
    assert r.status_code == 422 and "should be V" in r.text
    assert e.c.put("/v1/supplier", json={"business_name": "X", "category": "MICRO", "activity": "MANUFACTURING", "gstin": VALID}, headers=e.h).status_code == 200
    assert e.c.get(f"/v1/gstin/{VALID}", headers=e.h).json()["ok"] and not e.c.get("/v1/gstin/27AAPFU0939F1ZX", headers=e.h).json()["ok"]


def test_invalid_buyer_gstin_in_tally_data_is_one_data_check(tmp_path):
    e = Env(tmp_path, records=[{**rec(1), "buyer_gstin": "27AAPFU0939F1ZX"}, {**rec(2), "buyer_gstin": "27AAPFU0939F1ZX"}, {**rec(3, buyer="Good Co"), "buyer_gstin": VALID}])
    kinds = [a for a in e.store.list_anomalies() if a["kind"] == "GSTIN_INVALID"]
    assert len(kinds) == 1 and "should be V" in kinds[0]["detail"]


# ---- F-038
def test_explanation_covers_every_flag_the_engine_can_raise_and_reads_plainly(tmp_path):
    src = open("dueclock/core/clock.py").read()
    raised = set(re.findall(r'flags\.append\("([A-Z_]+)"\)', src)) | set(re.findall(r'^\s+flag = "([A-Z_]+)"', src, re.M)) | {"REGISTRATION_DATE_MISSING", "REGISTERED_AFTER_SUPPLY"}
    assert raised and raised <= set(EX.FLAG_TEXT), raised - set(EX.FLAG_TEXT)
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    iid = e.invoices()["INV/1"]["id"]
    x = e.c.get(f"/v1/invoices/{iid}/explanation", headers=e.h).json()
    titles = [s["title"] for s in x["steps"]]
    assert titles[:4] == ["Does the Act apply?", "Where the clock starts", "Days allowed", "Due date"] and "Interest" in titles and "Income-tax effect" in titles
    text = " ".join(s["text"] for s in x["steps"])
    assert "15 days" in text and "2026-12-25" in text and "overdue" in text and "Rs " in text
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    page = e.c.get(f"/app/invoices/{iid}").text
    assert "How this was worked out" in page and "not tax or legal advice" in page and "Income-tax effect" in page


def test_explanation_for_not_covered_not_due_and_capped():
    base = {"coverage": "NOT_COVERED_TRADER", "covered": False, "base_date": "2027-01-01", "due_date": "2027-01-31", "statutory_cap_days": None, "effective_days": 30, "days_remaining": 5, "overdue_days": 0, "is_overdue": False,
            "outstanding": 1000.0, "annual_interest_rate_pct": 0, "interest": 0, "disallowance_exposure": False, "financial_year": "FY2026-27", "review_flags": [], "trace": ["base date = invoice date 2027-01-01"]}
    s = EX.explain(base)
    assert "no statutory clock" in s["steps"][2]["text"] and "5 day(s) away" in s["steps"][3]["text"] and s["summary"].endswith("not covered by the Act.")
    cov = {**base, "coverage": "COVERED", "covered": True, "statutory_cap_days": 45, "effective_days": 45, "trace": ["base date = delivery date 2027-01-01", "agreed 60 days capped at 45 (MSMED s.15)"], "review_flags": ["AGREEMENT_CAPPED"]}
    s = EX.explain(cov)
    assert "limit of 45 days" in s["steps"][2]["text"] and s["steps"][1]["text"].startswith("It starts on the delivery date") and s["flags"][0]["text"].startswith("The agreed credit period")
    assert s["steps"][-1]["text"] == "Nothing is overdue, so no interest has accrued."


# ---- F-027
def accept_flow(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-01"), rec(2, date_="2027-01-11")])
    bid = e.store.get_invoice(e.invoices()["INV/1"]["id"])["buyer_id"]
    return e, bid


def test_terms_acceptance_counts_from_the_acceptance_date(tmp_path):
    e, bid = accept_flow(tmp_path)
    old, new = e.invoices()["INV/1"]["id"], e.invoices()["INV/2"]["id"]
    assert e.c.post(f"/v1/buyers/{bid}/terms?days=60", headers=e.h).status_code == 422                 # more than 45
    assert e.c.post("/v1/buyers/nope/terms?days=30", headers=e.h).status_code == 404
    oid = e.c.post(f"/v1/buyers/{bid}/terms?days=30&note=Thanks", headers=e.h).json()["offer_id"]
    tok = e.c.post(f"/v1/invoices/{new}/link", headers=e.h).json()["url"].split("/p/")[1]
    assert "proposed payment terms" in e.c.get(f"/p/{tok}").text
    page = e.c.get(f"/p/{tok}/terms").text
    assert "within 30 days of delivery" in page and "Thanks" in page and "I accept" in page
    assert e.c.post(f"/p/{tok}/terms", content="name=A&agree=on", headers=FORM).status_code == 400          # name too short
    assert e.c.post(f"/p/{tok}/terms", content="name=Asha+Rao", headers=FORM).status_code == 400            # box not ticked
    assert e.store.get_buyer(bid)["has_written_agreement"] == 0
    assert e.c.post(f"/p/{tok}/terms", content="name=Asha+Rao&agree=on", headers=FORM).status_code == 400            # a code is needed when the buyer has a phone on file
    assert e.c.post(f"/p/{tok}/terms/code", headers=FORM, follow_redirects=False).status_code == 303
    code = e.sender.sent[-1]["vars"][0]
    r = e.c.post(f"/p/{tok}/terms", content=f"name=Asha+Rao&agree=on&code={code}", headers={**FORM, "user-agent": "TestBrowser/1"})
    assert r.status_code == 303 and "Terms accepted" in e.c.get(f"/p/{tok}/terms?ok=1").text
    assert e.c.post(f"/p/{tok}/terms", content="name=Again&agree=on", headers=FORM).status_code == 200      # nothing left to accept; no second record
    assert len([t for t in e.store.list_terms(bid) if t["status"] == "accepted"]) == 1
    inv = e.invoices()
    assert inv["INV/2"]["clock"]["effective_days"] == 30 and inv["INV/1"]["clock"]["effective_days"] == 15                # counts from acceptance, not backwards
    ev = e.c.get(f"/v1/terms/{oid}/evidence", headers=e.h).json()
    assert ev["accepted_name"] == "Asha Rao" and ev["text_matches_hash"] and ev["applies_to"] == "supplies dated 2027-01-11 or later" and ev["audit_chain_ok"]
    assert ev["phone_code_confirmed"] and ev["phone_ending"] == "2345" and "98450" not in str(ev)
    assert len(ev["network_fingerprint"]) == 32 and "testclient" not in str(ev).lower() and "I accept these payment terms" in ev["consent_statement"]
    assert any(a["action"] == "terms.accept" for a in e.store.audit_entries())
    listed = e.c.get(f"/v1/buyers/{bid}/terms", headers=e.h).json()["terms"]
    assert listed[0]["status"] == "accepted" and "ip_hash" not in listed[0]


def test_withdrawn_or_replaced_offer_cannot_be_accepted_and_manual_agreement_clears_the_date(tmp_path):
    e, bid = accept_flow(tmp_path)
    new = e.invoices()["INV/2"]["id"]
    tok = e.c.post(f"/v1/invoices/{new}/link", headers=e.h).json()["url"].split("/p/")[1]
    first = e.c.post(f"/v1/buyers/{bid}/terms?days=30", headers=e.h).json()["offer_id"]
    second = e.c.post(f"/v1/buyers/{bid}/terms?days=20", headers=e.h).json()["offer_id"]
    assert e.store.get_terms(first)["status"] == "withdrawn" and not e.store.accept_terms(first, "Late Name", "a", "b", "2027-01-11T10:00:00+00:00")
    assert "within 20 days" in e.c.get(f"/p/{tok}/terms").text
    assert e.store.withdraw_terms(bid, "seller") and "no payment terms waiting" in e.c.get(f"/p/{tok}/terms").text.lower() and e.store.open_terms_offer(bid) is None
    e.store.create_terms_offer(bid, 25, "", "seller", "Precision")
    o = e.store.open_terms_offer(bid)
    assert e.store.accept_terms(o["id"], "Asha Rao", "i", "u", "2027-01-11T10:00:00+00:00") and e.store.get_invoice(e.invoices()["INV/1"]["id"])["buyer_agreement"] == 0
    e.store.set_buyer_agreement(bid, True, "seller", 40)                                                    # a paper agreement recorded by hand applies to every invoice again
    assert e.store.get_invoice(e.invoices()["INV/1"]["id"])["buyer_agreement"] == 1 and e.invoices()["INV/1"]["clock"]["effective_days"] == 40


def test_owner_screen_proposes_withdraws_and_downloads_evidence(tmp_path):
    e, bid = accept_flow(tmp_path)
    iid = e.invoices()["INV/2"]["id"]
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get(f"/app/invoices/{iid}").text).group(1)
    assert "invalid" in e.c.post(f"/app/invoices/{iid}/terms", content=f"csrf={tok}&days=0", headers=FORM).headers["location"]
    assert "msg=terms_offered" in e.c.post(f"/app/invoices/{iid}/terms", content=f"csrf={tok}&days=30&note=Hi", headers=FORM).headers["location"]
    assert "Withdraw the open offer" in e.c.get(f"/app/invoices/{iid}").text
    o = e.store.open_terms_offer(bid)
    e.store.accept_terms(o["id"], "Asha Rao", "i", "u", "2027-01-11T10:00:00+00:00")
    page = e.c.get(f"/app/invoices/{iid}").text
    assert "by Asha Rao" in page and "invoices dated 11 Jan 2027 or later" in page
    r = e.c.get(f"/app/invoices/{iid}/terms/{o['id']}/evidence")
    assert r.status_code == 200 and r.json()["accepted_name"] == "Asha Rao" and e.c.get(f"/app/invoices/{iid}/terms/nope/evidence").status_code == 404


# ---- F-045
def test_digest_text_totals_and_csv_guard(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10"), rec(2, buyer="=Evil Co", date_="2026-12-20", amount=50000), rec(3, date_="2027-01-01")])
    d = e.c.get("/v1/digest", headers=e.h).json()
    assert d["totals"]["overdue_count"] == 2 and d["totals"]["due_in_7_days"] == 1 and d["totals"]["overdue"] == 150000.0 and not d["enabled"]
    assert "Chase first:" in d["text"] and "Turn it off under Settings" in d["text"] and "9845012345" not in d["text"].replace(" ", "") and "Rs 150,000 overdue" in d["subject"]
    csv_text = e.c.get("/v1/receivables.csv", headers=e.h).text
    lines = csv_text.strip().splitlines()
    assert lines[0].startswith("buyer,invoice") and len(lines) == 4 and "'=Evil Co" in csv_text and e.c.get("/v1/receivables.csv").status_code == 401
    assert DG.build("Co", date(2027, 1, 11), {"items": []}, [], 0, 0)["subject"] == "Co: nothing overdue"


def test_digest_sends_once_a_day_after_eight_and_only_when_on(tmp_path):
    from datetime import datetime
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    e.store.set_supplier_profile({"business_name": "Precision", "category": "MICRO", "activity": "MANUFACTURING", "email": "owner@precision.example"}) if hasattr(e.store, "set_supplier_profile") else e.c.put("/v1/supplier", json={"business_name": "Precision Metal Works", "category": "MICRO", "activity": "MANUFACTURING", "email": "owner@precision.example"}, headers=e.h)
    from dueclock.core.channels import MockChannel
    mail = MockChannel()
    make = e.app.state.digest
    morning, early = datetime(2027, 1, 11, 9, 0), datetime(2027, 1, 11, 7, 0)
    assert DG.send_if_due(e.store, {"email": mail}, morning, make) is None                                  # off by default
    assert e.c.put("/v1/digest?enabled=true", headers=e.h).json()["enabled"]
    assert DG.send_if_due(e.store, {"email": mail}, early, make) is None and not mail.sent                 # too early
    assert "no email" in DG.send_if_due(e.store, {}, morning, make) and not mail.sent
    assert DG.send_if_due(e.store, {"email": mail}, morning, make) == "sent" and mail.sent[0]["to"] == "owner@precision.example" and mail.sent[0]["subject"]
    assert DG.send_if_due(e.store, {"email": mail}, morning, make) is None and len(mail.sent) == 1          # once a day
    assert DG.send_if_due(e.store, {"email": mail}, datetime(2027, 1, 12, 9, 0), make) == "sent" and len(mail.sent) == 2


def test_owner_digest_switch_needs_an_email_and_csv_download_works(tmp_path):
    e = Env(tmp_path)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get("/app/settings").text).group(1)
    assert "err=digest_no_email" in e.c.post("/app/settings/digest", content=f"csrf={tok}&on=yes", headers=FORM).headers["location"]
    e.c.put("/v1/supplier", json={"business_name": "Precision Metal Works", "category": "MICRO", "activity": "MANUFACTURING", "email": "owner@precision.example"}, headers=e.h)
    assert "msg=saved" in e.c.post("/app/settings/digest", content=f"csrf={tok}&on=yes", headers=FORM).headers["location"] and e.store.get_setting("digest_enabled") == "1"
    assert e.c.get("/app/receivables.csv").text.startswith("buyer,invoice")


# ---- F-065
def test_rule_index_links_resolve_and_every_flag_has_a_rule():
    import importlib
    import os
    doc = open("docs/Statutory_Rules.md").read()
    slugs = {re.sub(r"[^a-z0-9 -]", "", h.lower()).strip().replace(" ", "-") for h in re.findall(r"^#+ (.+)$", doc, re.M)}
    flags_in_rules = set()
    for r in rule_index.RULES:
        assert r["doc"] in slugs, (r["id"], r["doc"])
        mod, name = r["code"].split(":")
        obj = importlib.import_module("dueclock.core." + mod)
        for part in name.split("."):
            obj = getattr(obj, part)
        assert r["tests"], r["id"]
        for t in r["tests"]:
            path, fn = t.split("::")
            assert os.path.exists(path) and f"def {fn}(" in open(path).read(), t
        flags_in_rules |= set(r["flags"])
    ids = [r["id"] for r in rule_index.RULES]
    assert len(ids) == len(set(ids))
    assert set(EX.FLAG_TEXT) <= flags_in_rules | {"RATE_BEFORE_TABLE"}, set(EX.FLAG_TEXT) - flags_in_rules
    assert open("docs/Rules_Index.md").read() == rule_index.markdown(), "run: python3 scripts/make_docs.py"


def test_every_explanation_step_names_real_rule_ids(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01"), rec(2, date_="2027-01-11", buyer="Orbit")])
    ids = {r["id"] for r in rule_index.RULES}
    for inv in e.invoices().values():
        steps = e.c.get(f"/v1/invoices/{inv['id']}/explanation", headers=e.h).json()["steps"]
        for st in steps:
            assert set(st["rule_ids"]) <= ids and (st["rule_ids"] or st["title"] == "Due date"), st
    overdue = e.c.get(f"/v1/invoices/{e.invoices()['INV/1']['id']}/explanation", headers=e.h).json()["steps"]
    assert {"R-01", "R-02", "R-03", "R-06", "R-07", "R-10"} <= {i for st in overdue for i in st["rule_ids"]}


def test_phone_code_rules_cooldown_limit_expiry_wrong_tries_and_no_phone_fallback(tmp_path):
    from datetime import timedelta
    e, bid = accept_flow(tmp_path)
    new = e.invoices()["INV/2"]["id"]
    e.c.post(f"/v1/buyers/{bid}/terms?days=30", headers=e.h)
    tok = e.c.post(f"/v1/invoices/{new}/link", headers=e.h).json()["url"].split("/p/")[1]
    page = e.c.get(f"/p/{tok}/terms").text
    assert "ending 2345" in page and "98450" not in page and "Send me a code" in page and 'name="code"' in page
    assert e.c.post(f"/p/{tok}/terms/code", headers=FORM, follow_redirects=False).status_code == 303
    assert "A code was sent" in e.c.get(f"/p/{tok}/terms?sent=1").text
    assert e.c.post(f"/p/{tok}/terms/code", headers=FORM).status_code == 429                                # one a minute
    acc = lambda c: e.c.post(f"/p/{tok}/terms", content=f"name=Asha+Rao&agree=on&code={c}", headers=FORM)
    good = e.sender.sent[-1]["vars"][0]
    bad = "000000" if good != "000000" else "111111"
    for _ in range(5):
        assert acc(bad).status_code == 400
    assert acc(good).status_code == 400                                                                      # five wrong tries spent the code
    e.now += timedelta(minutes=2)
    e.c.post(f"/p/{tok}/terms/code", headers=FORM)
    fresh = e.sender.sent[-1]["vars"][0]
    e.now += timedelta(minutes=11)
    assert acc(fresh).status_code == 400                                                                     # expired after 10 minutes
    assert e.c.post(f"/p/{tok}/terms/code", headers=FORM).status_code == 303                                 # third in the hour
    e.now += timedelta(minutes=2)
    assert e.c.post(f"/p/{tok}/terms/code", headers=FORM).status_code == 429                                 # fourth is refused
    ok = e.sender.sent[-1]["vars"][0]
    assert acc(ok).status_code == 303 and acc(ok).status_code == 200
    assert e.sender.sent[-1]["template"] == "dueclock_code" and any(a["action"] == "terms.code_sent" for a in e.store.audit_entries())


def test_no_phone_or_no_sender_means_acceptance_without_a_code_and_the_evidence_says_so(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2027-01-11", mobile="")])
    iid = e.invoices()["INV/1"]["id"]
    bid = e.store.get_invoice(iid)["buyer_id"]
    oid = e.c.post(f"/v1/buyers/{bid}/terms?days=30", headers=e.h).json()["offer_id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    assert "Send me a code" not in e.c.get(f"/p/{tok}/terms").text
    assert e.c.post(f"/p/{tok}/terms/code", headers=FORM, follow_redirects=False).status_code == 303 and not e.sender.sent
    assert e.c.post(f"/p/{tok}/terms", content="name=Asha+Rao&agree=on", headers=FORM).status_code == 303
    ev = e.c.get(f"/v1/terms/{oid}/evidence", headers=e.h).json()
    assert ev["phone_code_confirmed"] is False and ev["phone_ending"] is None
    assert any("no phone code" in a["detail"] for a in e.store.audit_entries() if a["action"] == "terms.accept")


def test_same_gstin_under_two_names_and_same_pan_under_two_gstins_are_data_checks(tmp_path):
    g1, g2, other = "27AAPFU0939F1ZV", "29AAPFU0939F1ZR", "27AABCZ1234A1ZU"
    e = Env(tmp_path, records=[{**rec(1, buyer="Zenith Tooling"), "buyer_gstin": g1}, {**rec(2, buyer="Zenith Tooling Pvt Ltd"), "buyer_gstin": g1},
                               {**rec(3, buyer="Zenith Tooling Bengaluru"), "buyer_gstin": g2}, {**rec(4, buyer="Unrelated"), "buyer_gstin": other},
                               {**rec(5, buyer="Mistyped"), "buyer_gstin": "27AAPFU0939F1ZX"}])
    a = {k: [x for x in e.store.list_anomalies() if x["kind"] == k] for k in ("BUYER_SAME_GSTIN", "BUYER_SAME_PAN")}
    assert len(a["BUYER_SAME_GSTIN"]) == 1 and g1 in a["BUYER_SAME_GSTIN"][0]["detail"]
    assert len(a["BUYER_SAME_PAN"]) == 1 and "AAPFU0939F" in a["BUYER_SAME_PAN"][0]["detail"]
    e.store.detect_duplicates()
    assert len([x for x in e.store.list_anomalies() if x["kind"].startswith("BUYER_SAME")]) == 2                  # re-running adds nothing
    assert not any("Unrelated" in x["detail"] or "Mistyped" in x["detail"] for x in e.store.list_anomalies() if x["kind"].startswith("BUYER_SAME"))


def test_daily_snapshot_and_monday_weekly_report(tmp_path):
    from datetime import datetime
    from dueclock.core.channels import MockChannel
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10"), rec(2, date_="2027-01-05")])
    e.c.put("/v1/supplier", json={"business_name": "Precision", "category": "MICRO", "activity": "MANUFACTURING", "email": "owner@precision.example"}, headers=e.h)
    mail, make, wl = MockChannel(), e.app.state.digest, e.app.state.worklist
    S = lambda dt: DG.snapshot_and_weekly(e.store, {"email": mail}, dt, make, wl, "http://x")
    mon, mon_early, tue = datetime(2027, 1, 4, 9, 0), datetime(2027, 1, 11, 7, 0), datetime(2027, 1, 12, 9, 0)
    assert S(datetime(2027, 1, 4, 9, 0)) is None and e.store.snapshot_on_or_before("2027-01-04")["day"] == "2027-01-04"          # a snapshot every day, report not switched on
    calls = []
    orig = e.app.state.digest
    DG.snapshot_and_weekly(e.store, {"email": mail}, mon, lambda *a: calls.append(1) or orig(*a), wl)
    assert not calls                                                                                      # already recorded today: totals not recomputed
    assert e.c.put("/v1/digest?enabled=true", headers=e.h).json()["enabled"]
    e.store.set_setting("weekly_enabled", "1")
    assert S(mon_early) is None and not mail.sent and S(tue) is None                                      # too early / not a Monday
    assert S(datetime(2027, 1, 11, 9, 0)) == "sent" and len(mail.sent) == 1
    m = mail.sent[0]
    assert m["to"] == "owner@precision.example" and "weekly" in m["subject"] and "since 2027-01-04" in m["text"] and "Start the week with" in m["text"] and "Open DueClock: http://x/app" in m["text"]
    assert "98450" not in m["text"] and S(datetime(2027, 1, 11, 9, 30)) is None and len(mail.sent) == 1     # once, no contact details
    e.store.set_setting("weekly_last", "")
    e.store.db.execute("DELETE FROM snapshots WHERE tenant_id = ?", (e.store.tid,))
    assert S(datetime(2027, 1, 18, 9, 0)) == "sent" and "first weekly report" in mail.sent[-1]["text"]     # no history: says so, invents nothing


def test_weekly_switch_on_the_settings_page(tmp_path):
    e = Env(tmp_path)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    e.c.put("/v1/supplier", json={"business_name": "Precision", "category": "MICRO", "activity": "MANUFACTURING", "email": "owner@precision.example"}, headers=e.h)
    page = e.c.get("/app/settings").text
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', page).group(1)
    assert "weekly report" in page and "Monday" in page
    assert "msg=saved" in e.c.post("/app/settings/digest", content=f"csrf={tok}&which=weekly&on=yes", headers=FORM).headers["location"]
    assert e.store.get_setting("weekly_enabled") == "1" and e.store.get_setting("digest_enabled") != "1"
    assert "msg=saved" in e.c.post("/app/settings/digest", content=f"csrf={tok}&which=weekly&on=no", headers=FORM).headers["location"] and e.store.get_setting("weekly_enabled") == "0"


def test_digest_mentions_privacy_requests_that_are_due_soon_or_late(tmp_path):
    from datetime import date, timedelta
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    bid = e.store.get_invoice(e.invoices()["INV/1"]["id"])["buyer_id"]
    today = date.today()                                                                                       # requests are stamped with the real clock
    assert "privacy request" not in e.app.state.digest(e.store, today)["text"]
    e.store.add_privacy_request(bid, "access", "please send my data")
    soon = e.app.state.digest(e.store, today)["text"]
    assert "privacy request" not in soon                                                                       # just filed: plenty of time
    late = e.app.state.digest(e.store, today + timedelta(days=400))["text"]
    assert "1 privacy request(s)" in late and "Waiting on you" in late


def test_late_evening_acceptance_counts_from_the_indian_date_not_the_utc_date(tmp_path):
    """Accepted at 00:30 IST on 12 Jan (19:00 UTC on 11 Jan): an invoice dated 11 Jan was supplied BEFORE the agreement and must keep the 15-day rule."""
    from datetime import datetime, timezone
    from dueclock.core.store import ist_date
    assert ist_date("2027-01-11T19:00:00+00:00") == "2027-01-12" and ist_date("2027-01-11T18:29:00+00:00") == "2027-01-11" and ist_date("2027-01-11T19:00:00") == "2027-01-12"
    e, bid = accept_flow(tmp_path)                                                    # INV/1 dated 1 Dec, INV/2 dated 11 Jan
    oid = e.c.post(f"/v1/buyers/{bid}/terms?days=30", headers=e.h).json()["offer_id"]
    e.now = datetime(2027, 1, 11, 19, 0, tzinfo=timezone.utc)
    assert e.store.accept_terms(oid, "Asha Rao", "ip", "ua", e.now.isoformat(timespec="seconds"))
    assert e.store.get_buyer(bid)["agreement_from"] == "2027-01-12"
    inv = e.invoices()
    assert inv["INV/2"]["clock"]["effective_days"] == 15                              # dated the 11th: supplied before the agreement
    assert e.c.get(f"/v1/terms/{oid}/evidence", headers=e.h).json()["applies_to"] == "supplies dated 2027-01-12 or later"
