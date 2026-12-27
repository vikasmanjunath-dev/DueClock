import json
import struct
import zlib

from dueclock.core import a11y, pwa
from tests.core.test_reminders import Env

FORM = {"content-type": "application/x-www-form-urlencoded"}


def png_size(b):
    assert b[:8] == b"\x89PNG\r\n\x1a\n"
    w, h = struct.unpack(">II", b[16:24])
    idat = b[b.index(b"IDAT") + 4: b.index(b"IEND") - 8]
    zlib.decompress(idat)                                                    # a valid zlib stream: the file really decodes
    return w, h


def test_manifest_is_installable_shaped_and_icons_are_real_pngs(tmp_path):
    e = Env(tmp_path)
    m = e.c.get("/app/manifest.webmanifest")
    assert m.status_code == 200 and m.headers["content-type"].startswith("application/manifest+json")
    d = m.json()
    assert d["display"] == "standalone" and d["start_url"].startswith("/app") and d["scope"] == "/app" and d["name"] and d["short_name"] and d["theme_color"] == pwa.THEME
    sizes = {(i["sizes"], i["purpose"]) for i in d["icons"]}
    assert ("192x192", "any") in sizes and ("512x512", "any") in sizes and ("512x512", "maskable") in sizes
    for i in d["icons"]:
        r = e.c.get(i["src"])
        assert r.status_code == 200 and r.headers["content-type"] == "image/png" and png_size(r.content) == tuple(int(x) for x in i["sizes"].split("x"))


def test_service_worker_never_caches_signed_in_pages_and_is_scoped(tmp_path):
    e = Env(tmp_path)
    sw = e.c.get("/app/sw.js")
    assert sw.status_code == 200 and sw.headers["service-worker-allowed"] == "/app" and sw.headers["content-type"].startswith("application/javascript") and sw.headers["x-content-type-options"] == "nosniff"
    t = sw.text
    assert "/app/offline" in t and "caches.match('/app/offline')" in t and "r.method !== 'GET'" in t and "u.origin !== self.location.origin" in t
    assert "cache.put" not in t and "c.put" not in t and "addAll(SHELL)" in t                      # only the fixed shell is ever stored
    assert all(p in ("/app/offline", "/app/icon-192.png", "/app/icon-512.png") for p in pwa.SHELL)
    off = e.c.get("/app/offline")
    assert off.status_code == 200 and "You are offline" in off.text and a11y.check_html(off.text.replace('<a href="#m" style="position:absolute;left:-999px">', '<a href="#m">')) == []
    assert "no connection" not in off.text and e.c.get("/app/pwa.js").text.startswith("if('serviceWorker'")


def test_pages_link_the_app_under_a_csp_that_allows_only_our_own_script(tmp_path):
    e = Env(tmp_path)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    r = e.c.get("/app")
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "manifest-src 'self'" in csp and "unsafe-inline" not in csp and "default-src 'none'" in csp
    assert 'rel="manifest"' in r.text and '<script src="/app/pwa.js" defer></script>' in r.text and r.text.count("<script") == 1
    assert a11y.check_html(r.text) == []
    assert "no-store" in r.headers["cache-control"]                                                  # signed-in pages are never cacheable


def test_larger_text_is_remembered_and_cannot_redirect_off_site(tmp_path):
    e = Env(tmp_path)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    assert 'class="big"' not in e.c.get("/app").text and "Larger text" in e.c.get("/app").text
    r = e.c.get("/app/prefs?size=large&next=/app/settings")
    assert r.status_code == 303 and r.headers["location"] == "/app/settings" and "dc_size=large" in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"]
    page = e.c.get("/app")
    assert '<html lang="en" class="big">' in page.text and "Normal text" in page.text and "html.big{font-size:125%}" in page.text
    for evil in ("https://evil.example", "//evil.example", "/app\\evil", "/other", "/app%0d%0aSet-Cookie:x"):
        assert e.c.get("/app/prefs", params={"size": "large", "next": evil}).headers["location"] in ("/app", evil) and not e.c.get("/app/prefs", params={"next": evil}).headers["location"].startswith(("http", "//"))
    assert e.c.get("/app/prefs", params={"next": "/other"}).headers["location"] == "/app"
    e.c.get("/app/prefs?size=normal")
    assert 'class="big"' not in e.c.get("/app").text
    assert a11y.check_html(e.c.get("/app").text) == []


def test_buyer_page_larger_text_via_link_and_cookie(tmp_path):
    e = Env(tmp_path)
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    plain = e.c.get(f"/p/{tok}")
    assert 'class="big"' not in plain.text and f"/p/{tok}?lang=en&amp;size=large" in plain.text and "dc_size" not in plain.headers.get("set-cookie", "")
    big = e.c.get(f"/p/{tok}?size=large")
    assert '<html lang="en" class="big">' in big.text and "size=normal" in big.text and "dc_size=large" in big.headers["set-cookie"] and "Path=/p/" in big.headers["set-cookie"] and "HttpOnly" in big.headers["set-cookie"]
    for path in (f"/p/{tok}", f"/p/{tok}/statement", f"/p/{tok}/privacy", f"/p/{tok}/terms"):      # the cookie carries to every buyer page
        assert 'class="big"' in e.c.get(path).text, path
    back = e.c.get(f"/p/{tok}?size=normal")
    assert 'class="big"' not in back.text and "dc_size=normal" in back.headers["set-cookie"]
    assert 'class="big"' not in e.c.get(f"/p/{tok}").text
    junk = e.c.get(f"/p/{tok}?size=<script>")
    assert "<script>" not in junk.text and "set-cookie" not in junk.headers
