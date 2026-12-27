"""T-131, T-132, T-148: security headers on every answer; one h1, no skipped levels, one main and labelled fields on every owner page."""
import re
from html.parser import HTMLParser

from tests.core.test_reminders import Env
from tests.core.test_route_sweep import env, fill, gets  # noqa: F401
from tests.core.test_users_roles import FORM


def test_security_headers_on_every_answer(env):
    env.c.post("/app/login", content="key=" + env.h["X-API-Key"], headers=FORM)
    for p in gets(env.app):
        if "{" in p and "{invoice_id}" not in p or p.startswith(("/docs", "/redoc")):
            continue
        r = env.c.get(fill(env, p), headers=env.h)
        h = r.headers
        assert h["x-content-type-options"] == "nosniff" and h["referrer-policy"] == "no-referrer" and h["x-request-id"], p
        if h.get("content-type", "").startswith("text/html") and p.startswith(("/app", "/p/")):
            assert "default-src" in h.get("content-security-policy", ""), p
            assert h.get("x-frame-options") == "DENY" or "frame-ancestors 'none'" in h["content-security-policy"], p


class Outline(HTMLParser):
    def __init__(self):
        super().__init__()
        self.levels, self.mains, self.unlabelled, self.fors, self.inputs, self.in_label = [], 0, [], set(), [], 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if re.fullmatch("h[1-6]", tag):
            self.levels.append(int(tag[1]))
        self.mains += tag == "main"
        if tag == "label":
            self.in_label += 1
            self.fors.add(a.get("for"))
        if tag in ("input", "select", "textarea") and a.get("type") not in ("hidden", "submit", "button"):
            self.inputs.append((a.get("name"), a.get("id"), bool(self.in_label or a.get("aria-label") or a.get("aria-labelledby"))))

    def handle_endtag(self, tag):
        self.in_label -= tag == "label"


def test_one_h1_no_skipped_levels_one_main_every_field_labelled(env):
    env.c.post("/app/login", content="key=" + env.h["X-API-Key"], headers=FORM)
    seen, problems = 0, []
    for p in gets(env.app):
        if not p.startswith("/app") or "{" in p and "{invoice_id}" not in p:
            continue
        r = env.c.get(fill(env, p))
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("text/html"):
            continue
        o = Outline()
        o.feed(r.text)
        seen += 1
        if o.levels.count(1) != 1 or o.mains != 1 or any(b > a + 1 for a, b in zip(o.levels, o.levels[1:])):
            problems.append((p, "headings", o.levels, o.mains))
        problems += [(p, "unlabelled", n) for n, i, ok in o.inputs if not ok and i not in o.fors]
    assert seen >= 15 and problems == []


def test_refusals_are_not_stored(tmp_path):
    e = Env(tmp_path, api_rate_per_min=3, optin=False)
    answers = [e.c.get("/v1/invoices", headers=e.h) for _ in range(3)]
    assert answers[-1].status_code == 429 and answers[-1].headers["cache-control"] == "no-store"
