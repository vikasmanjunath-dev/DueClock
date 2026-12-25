"""Holds the words on the main pages to docs/content-rules.md."""
import html
import re

from tests.core.test_accessibility import Env, rec

BANNED = re.compile(r"\b(unlock|elevate|supercharge|seamless|streamline|empower|effortless|leverage|revolutionise|game-changing|next-gen|cutting-edge|delve|unleash|tapestry)", re.I)
BLOCKS = r"</?(?:p|li|h\d|div|td|th|dt|dd|label|button|summary|br|option|footer|header|nav|table|tr|ul|ol|form|a)\b[^>]*>"


def lines(page):
    page = re.sub(r"<(style|script|textarea|code)[^>]*>.*?</\1>", " ", page, flags=re.S)
    return [t for t in (html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.split(BLOCKS, page)) if t]


def test_page_wording_follows_the_content_rules(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-12-10"), rec(2, date_="2026-09-10")])
    iid = e.invoices()["INV/2"]["id"]
    link = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    paths = [f"/p/{link}", f"/p/{link}/statement", f"/p/{link}/privacy", "/exposure-scan", "/app/login", "/privacy", "/terms"]
    pages = {p: e.c.get(p).text for p in paths}
    e.c.post("/app/login", content="key=" + e.h["X-API-Key"], headers={"content-type": "application/x-www-form-urlencoded"})
    for p in ("/app", "/app/worklist", "/app/insights", "/app/treds", "/app/payments", "/app/settings", "/app/report", "/app/start", "/app/approvals", "/app/privacy", f"/app/invoices/{iid}"):
        pages[p] = e.c.get(p).text
    wrong = []
    for path, page in pages.items():
        for line in lines(page):
            if "—" in line or BANNED.search(line) or line in ("Submit", "Learn more", "Click here", "Get started"):
                wrong.append((path[:30], line[:90]))
            wrong += [(path[:30], s[:90]) for s in re.split(r"(?<=[.!?])\s+", line) if s.endswith((".", "!", "?")) and len(s.split()) > 25]
    assert wrong == [], wrong
