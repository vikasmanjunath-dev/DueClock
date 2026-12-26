from dueclock.core import polish

from tests.core.test_accessibility import FORM, Env, rec


def test_signed_and_typed_wording_is_shown_exactly_as_stored():
    html = '<p translate="no">Pay by 2027-01-05.</p><span class="muted" translate="no">NEFT 2027-01-05T10:00</span><p>UPI 2027-01-05 10:00</p>'
    out = polish.readable_dates(html)
    assert "Pay by 2027-01-05." in out and "NEFT 2027-01-05T10:00" in out and "UPI 5 Jan 2027 10:00" in out          # only machine stamps are shifted


def test_visible_iso_dates_become_readable_and_values_are_left_alone():
    html = '<p>Due 2027-01-05, synced 2027-01-05T09:30:00Z, ref INV/2027-01-05, bad 2027-13-40</p><input value="2027-01-05"><textarea>2027-01-05</textarea>'
    out = polish.readable_dates(html)
    assert "Due 5 Jan 2027, synced 5 Jan 2027, 15:00 IST, ref INV/2027-01-05, bad 2027-13-40</p>" in out
    assert 'value="2027-01-05"' in out and "<textarea>2027-01-05</textarea>" in out


def test_destructive_buttons_need_a_second_press():
    form = '<form method="post" action="/x"><button class="alt red" type="submit">Revoke links</button></form>'
    out = polish.confirm_destructive('<form><button>Keep</button></form>' + form)
    assert out.startswith('<form><button>Keep</button></form><details class="confirm"><summary>Revoke links…</summary>') and out.endswith(form + "</details>")


def test_stack_tables_get_their_headings_on_each_cell():
    out = polish.label_cells('<table><thead><tr><th>Buyer</th><th class="n">Due</th></tr></thead><tbody><tr><td>A</td><td class="n">1</td></tr><tr><td colspan="2">none</td></tr></tbody></table>')
    assert '<td data-label="Buyer">A</td><td data-label="Due" class="n">1</td>' in out and '<td colspan="2">' in out


def test_the_next_reminder_shown_is_the_one_the_sender_would_send(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    page = e.c.get("/app").text
    assert "30 days late: due now" in page and "Heads-up: due now" not in page


def test_search_finds_by_buyer_and_says_so_when_nothing_matches(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-09-10")])
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    assert "INV/1</a>" in e.c.get("/app?q=zenith&sort=amount").text
    none = e.c.get("/app?q=nobody&sort=bogus").text
    assert 'No invoice matches "nobody"' in none and "INV/1</a>" not in none.split('class="stack"')[1]


def test_a_refused_acceptance_keeps_the_typed_name(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    iid = e.invoices()["INV/1"]["id"]
    e.store.create_terms_offer(e.store.get_invoice(iid)["buyer_id"], 30, "", "seller", "Precision")
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    r = e.c.post(f"/p/{tok}/terms", content="name=Asha+Rao", headers=FORM)
    assert r.status_code == 400 and 'value="Asha Rao"' in r.text


def test_a_role_is_only_shown_what_it_can_use():
    page = ('<a href="/app/users">Team</a><a href="/app">Home</a><a href="#s1">Agreement</a><a href="#s2">Why</a>'
            '<div class="c"><h2 id="s1">Agreement</h2><form method="post" action="/app/invoices/x/agreement"><button>Save</button></form></div>'
            '<div class="c"><h2 id="s2">Why</h2><p>Because.</p></div><form method="post" action="/app/logout"><button>Sign out</button></form>')
    seen = polish.only_allowed(page, "viewer")
    assert "/app/users" not in seen and "Agreement" not in seen and "Because." in seen and 'href="/app"' in seen and "Sign out" in seen
    assert polish.only_allowed(page, "owner") == page and polish.only_allowed(page, None) == page


def test_an_error_about_one_field_lands_on_that_field():
    from dueclock.core.owner_pages import ERR_FIELD, layout
    for code, field in ERR_FIELD.items():
        page = layout("Settings", f'<input id="{field}" name="x">', csrf="t", err=code)
        assert f'id="{field}" aria-invalid="true" aria-describedby="err_field" autofocus name="x"><div class="fe" id="err_field">' in page and 'role="alert" id="err"' in page
    picked = layout("Settings", '<select id="pk"><option>a</option></select><p>after</p>', csrf="t", err="pack_unknown")
    assert '</select><div class="fe" id="err_field">' in picked
    assert "autofocus" not in layout("Settings", '<input id="ge">', csrf="t", err="conflict")
