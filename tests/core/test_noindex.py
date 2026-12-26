from tests.core.test_reminders import Env
from tests.core.test_users_roles import FORM


def test_every_app_page_is_noindex_and_private_pages_are_not_stored(tmp_path):
    e = Env(tmp_path)
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers=FORM)
    paths = sorted({r.path for r in e.app.routes if getattr(r, "path", "").startswith("/app") and "GET" in (getattr(r, "methods", None) or ()) and "{" not in r.path})
    assert len(paths) >= 15
    for p in paths + [f"/app/invoices/{e.invoices()['INV/1']['id']}", "/app/nothing-here", "/p/bad-token"]:
        r = e.c.get(p)
        assert "noindex" in r.headers.get("x-robots-tag", ""), p
        if r.headers.get("content-type", "").startswith("text/html") and p != "/app/offline":
            assert r.headers.get("cache-control") == "no-store", p
    robots = e.c.get("/robots.txt").text
    assert "Disallow: /app" in robots and "Disallow: /p/" in robots
