import re

import pytest

from dueclock.core import theme
from dueclock.core import a11y, buyer_page, owner_pages
from tests.core.test_reminders import Env, rec

FORM = {"content-type": "application/x-www-form-urlencoded"}


def test_checker_catches_each_kind_of_defect():
    bad = ("<html><head></head><body><h1>A</h1><h3>B</h3><h1>C</h1><img src=x><input name=q><button></button><a href=/x></a>"
           "<svg viewBox='0 0 1 1'></svg><table><tr><td>x</td></tr></table><div id=d></div><div id=d></div><script>1</script><p onclick='x()'></p></body></html>")
    found = " | ".join(a11y.check_html(bad))
    for word in ("no language", "no title", "no viewport", "exactly one h1", "jumps from h1 to h3", "no alt text", "has no label", "button has no text", "link has no text",
                 "svg has no accessible name", "no header cells", "duplicate ids", "no main landmark", "no skip link", "inline script", "inline event handler"):
        assert word in found, word
    good = ('<!doctype html><html lang="en"><head><title>T</title><meta name="viewport" content="width=device-width,initial-scale=1"></head><body><a href="#m">skip</a>'
            '<main id="m"><h1>A</h1><h2>B</h2><label for="q">Q</label><input id="q"><label>R <input name="r"></label><input type="hidden" name="h"><button>Go</button>'
            '<table><tr><th>H</th></tr></table><table role="presentation"><tr><td>x</td></tr></table><svg role="img" aria-label="chart"></svg></main></body></html>')
    assert a11y.check_html(good) == []


def test_contrast_maths_and_stylesheets_meet_aa():
    assert a11y.contrast("#000000", "#ffffff") == pytest.approx(21.0) and a11y.contrast("#ffffff", "#ffffff") == pytest.approx(1.0)
    assert a11y.css_contrast_failures("a{color:#999}") and not a11y.css_contrast_failures("a{color:#333}")
    assert a11y.css_contrast_failures("header{background:#0b3a6f;color:#fff}header a{color:#dbe9ff}") == []
    for mode in (0, 1):                                                       # light and dark, on every surface text can sit on
        surfaces = tuple(theme.COLORS[n][mode] for n in theme.SURFACES)
        for css in (buyer_page.CSS, owner_pages.CSS):
            assert a11y.css_contrast_failures(theme.resolve(css, mode), surfaces=surfaces, text=theme.COLORS["text"][mode], on_button=theme.COLORS["on-accent"][mode]) == []
        for edge in ("field", "accent"):                                      # control edges and the focus ring
            assert all(a11y.contrast(theme.COLORS[edge][mode], s) >= 3 for s in surfaces)
    for css in (buyer_page.CSS, owner_pages.CSS):
        assert "px/" not in css.split("body{")[1][:60] and "outline:3px" in css            # text scales with the browser setting; focus is visible


def test_every_page_a_person_sees_passes_the_automated_checks(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    iid = e.invoices()["INV/1"]["id"]
    bid = e.store.get_invoice(iid)["buyer_id"]
    e.store.create_terms_offer(bid, 30, "", "seller", "Precision")
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    public = [f"/p/{tok}", f"/p/{tok}/statement", f"/p/{tok}/privacy", f"/p/{tok}/terms", "/p/not-a-link", "/exposure-scan", "/app/login"]
    owner = ["/app", "/app/settings", "/app/insights", "/app/worklist", "/app/report", "/app/start", "/app/users", "/app/approvals", "/app/privacy", "/app/payments", f"/app/invoices/{iid}", f"/app/invoices/{iid}/settlement", f"/app/invoices/{iid}/notice?kind=demand&tone=formal", "/app/ask?q=top+5+buyers"]
    seen = {}
    for p in public:
        r = e.c.get(p)
        assert r.status_code in (200, 404), p
        seen[p] = a11y.check_html(r.text)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    for p in owner:
        r = e.c.get(p)
        assert r.status_code == 200, p
        seen[p] = a11y.check_html(r.text)
    assert {p: v for p, v in seen.items() if v} == {}, {p: v for p, v in seen.items() if v}


def test_pages_stay_light_and_public_responses_are_compressed(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    plain = e.c.get(f"/p/{tok}", headers={"accept-encoding": "identity"})
    zipped = e.c.get(f"/p/{tok}", headers={"accept-encoding": "gzip"})
    assert len(plain.content) < 20_000 and "script" not in plain.text.lower().replace("transcript", "")                  # no scripts, no images, one inline stylesheet
    assert zipped.headers["content-encoding"] == "gzip" and zipped.headers["vary"] == "Accept-Encoding" and zipped.text == plain.text
    assert zipped.num_bytes_downloaded < plain.num_bytes_downloaded * 0.6                                                               # a real saving on 3G
    assert "content-encoding" not in plain.headers
    api = e.c.get("/v1/invoices", headers={**e.h, "accept-encoding": "gzip"})
    assert api.status_code == 200 and api.json()["count"] == 1
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    owner = e.c.get("/app", headers={"accept-encoding": "gzip"})
    assert "content-encoding" not in owner.headers and len(owner.content) < 40_000                                       # the owner screen (CSRF token) is never compressed
    assert e.c.get("/v1/health", headers={"accept-encoding": "gzip"}).json()["status"] == "ok"                           # tiny bodies pass through untouched


def test_a_mistyped_address_gets_a_readable_page(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10")])
    for path in ("/app/nope", "/p/x/nope"):
        r = e.c.get(path, headers={"accept": "text/html"})
        assert r.status_code == 404 and r.headers["content-type"].startswith("text/html") and "not found" in r.text.lower() and a11y.check_html(r.text) == []
    assert e.c.get("/v1/nope").headers["content-type"].startswith("application/json")
