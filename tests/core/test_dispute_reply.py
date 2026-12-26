"""F08, F09: the buyer learns how a dispute ended, and reads what the supplier wrote for them, but not the supplier's private note."""
from urllib.parse import urlencode

import pytest

from dueclock.core import privacy
from tests.core.test_reminders import Env, rec

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def disputed(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    e.iid = e.invoices()["INV/1"]["id"]
    e.tok = e.c.post(f"/v1/invoices/{e.iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    assert e.c.post(f"/p/{e.tok}/dispute", content="reason=Other&note=short", headers=FORM).status_code == 303
    return e


@pytest.mark.parametrize("lang,result,said", [("en", "did not accept it", "The supplier wrote: Signed challan attached &lt;i&gt;"), ("hi", "स्वीकार नहीं किया", "आपूर्तिकर्ता ने लिखा"),
                                              ("kn", "ಒಪ್ಪಲಿಲ್ಲ", "ಪೂರೈಕೆದಾರರು ಬರೆದಿದ್ದಾರೆ")])
def test_outcome_and_reply_reach_the_buyer_in_their_language(tmp_path, lang, result, said):
    e = disputed(tmp_path)
    r = e.c.put(f"/v1/invoices/{e.iid}/dispute", json={"outcome": "not_valid", "note": "PRIVATE weighbridge row 7", "reply": "Signed challan attached <i>"}, headers=e.h)
    assert r.json() == {"resolved": True}
    page = e.c.get(f"/p/{e.tok}?lang={lang}").text
    assert result in page and said in page and "PRIVATE" not in page


def test_without_an_outcome_or_reply_the_page_says_only_that_it_closed(tmp_path):
    e = disputed(tmp_path)
    e.c.put(f"/v1/invoices/{e.iid}/dispute", json={}, headers=e.h)
    page = e.c.get(f"/p/{e.tok}").text
    assert "was closed by the supplier" in page and "Result:" not in page and "The supplier wrote" not in page


def test_the_owner_screen_sends_the_reply_and_erasure_removes_it(tmp_path):
    e = disputed(tmp_path)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    page = e.c.get(f"/app/invoices/{e.iid}").text
    assert "Message to the buyer (they will see this)" in page
    token = page.split('name="csrf" value="')[1].split('"')[0]
    e.c.post(f"/app/invoices/{e.iid}/dispute/resolve", content=urlencode({"csrf": token, "outcome": "credit_note", "note": "", "reply": "Credit note sent to Ravi"}), headers=FORM)
    assert "Told the buyer: Credit note sent to Ravi" in e.c.get(f"/app/invoices/{e.iid}").text
    buyer = e.store.get_invoice(e.iid)["buyer_id"]
    privacy.erase_buyer(e.store, buyer, "owner")
    assert "Ravi" not in str(e.store.events_for_invoice(e.iid))
