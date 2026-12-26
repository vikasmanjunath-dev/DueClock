import re

from dueclock.core import onboarding, packs as PK
from tests.core.test_reminders import Env, rec

FORM = {"content-type": "application/x-www-form-urlencoded"}


def test_pack_contents_are_valid_and_carry_no_statistics():
    from dueclock.core.evidence import KINDS
    assert {"auto_components", "textiles", "food", "pharma", "general", "engineering", "packaging_printing", "chemicals_plastics", "electrical_electronics", "furniture_wood", "leather_footwear", "agro_processing"} == set(PK.PACKS)
    for k, p in PK.PACKS.items():
        assert p["activity"] == "MANUFACTURING" and 1 <= p["terms_days"] <= 45 and set(p["evidence"]) <= set(KINDS) and p["notes"], k
        assert not any(ch.isdigit() and "%" in n for n in p["notes"] for ch in n), k          # customs and checklists only: no invented percentages
    assert PK.get("nope") is None and PK.get(None) is None and len(PK.listing()) == 12


def test_choosing_a_pack_removes_a_profile_step_and_never_overwrites(tmp_path):
    e = Env(tmp_path)
    e.c.put("/v1/supplier", json={"business_name": "Precision Metal Works", "category": "UNKNOWN", "activity": "UNKNOWN"}, headers=e.h)
    assert PK.profile_gaps(e.store.get_supplier()) == ["category", "activity"]
    r = e.c.put("/v1/packs/auto_components", headers=e.h).json()
    assert r["gaps_before"] == ["category", "activity"] and r["gaps_after"] == ["category"]           # fewer fields to fill: the category cannot be guessed
    assert e.c.get("/v1/packs", headers=e.h).json()["current"]["id"] == "auto_components" and e.c.put("/v1/packs/nope", headers=e.h).status_code == 404
    e.c.put("/v1/supplier", json={"business_name": "Precision Metal Works", "category": "MICRO", "activity": "SERVICES"}, headers=e.h)
    PK.apply(e.store, "textiles", "seller")
    assert e.store.get_supplier()["activity"] == "SERVICES"                                             # what the owner chose is kept
    assert any(a["action"] == "settings.industry_pack" for a in e.store.audit_entries())


def test_owner_screen_prefills_activity_and_terms_days_from_the_pack(tmp_path):
    e = Env(tmp_path)
    e.c.put("/v1/supplier", json={"business_name": "Precision Metal Works", "category": "UNKNOWN", "activity": "UNKNOWN"}, headers=e.h)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    tok = re.search(r'name="csrf" value="([0-9a-f]+)"', e.c.get("/app/settings").text).group(1)
    assert "pack_unknown" in e.c.post("/app/settings/pack", content=f"csrf={tok}&pack=zzz", headers=FORM).headers["location"]
    assert "msg=pack_saved" in e.c.post("/app/settings/pack", content=f"csrf={tok}&pack=food", headers=FORM).headers["location"]
    page = e.c.get("/app/settings").text
    assert "Chosen: <b>Food and beverages</b>" in page and "Section 43B(h)" in page and re.search(r'<option value="MANUFACTURING" selected', page)
    iid = e.invoices()["INV/1"]["id"]
    inv = e.c.get(f"/app/invoices/{iid}").text
    assert 'name="days" type="number" min="1" max="45" value="15"' in inv and "For Food and beverages, usually: POD, EWAY_BILL" in inv


def test_onboarding_is_unchanged_by_packs_but_profile_step_stays_honest():
    facts = {"syncs": 1, "invoices": 1, "consented_buyers": 0, "links": 0, "credits": 0}
    ob = onboarding.build(facts, {"business_name": "X", "category": "UNKNOWN", "activity": "MANUFACTURING"}, False, False)
    assert next(s for s in ob["steps"] if s["key"] == "profile")["done"] is False                      # activity alone is not enough: the category decides coverage
