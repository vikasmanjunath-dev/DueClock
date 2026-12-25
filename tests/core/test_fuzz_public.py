"""Buyer-page POST fuzz (T-077): every public POST gets hostile form fields (NUL, huge numbers and dates, very long text, emoji). No server error, and also on PostgreSQL where a NUL
or a huge integer is a database error rather than text."""
import urllib.parse

import pytest

from tests.core.test_reminders import Env, rec
from tests.core.test_users_roles import FORM

HOSTILE = ["a\x00b", "x" * 20_000, "99999999999999999999999", "1e309", "2026-02-30", "0001-01-01", "9999-12-31", "💥 नमस्ते", "<script>alert(1)</script>", "' OR 1=1 --", "-5", "", "\u202e\u0000"]
FIELDS = ["date", "note", "reason", "kind", "name", "code", "rid", "agree", "amount", "resend", "answer", "email", "mobile", "paid_on", "reference"]
PATHS = ["received", "recon", "promise", "dispute", "privacy", "privacy/verify", "terms", "terms/code", "dispute/file"]


@pytest.mark.parametrize("round_", range(3))
def test_no_public_post_gives_a_server_error(tmp_path, round_):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    tok = e.c.post(f"/v1/invoices/{iid}/link", headers=e.h).json()["url"].split("/p/")[1]
    bad, n = [], 0
    for path in PATHS:
        for i, v in enumerate(HOSTILE):
            body = urllib.parse.urlencode({f: HOSTILE[(i + j + round_) % len(HOSTILE)] if (j + i) % 3 else v for j, f in enumerate(FIELDS)}, errors="replace")
            r = e.c.post(f"/p/{tok}/{path}", content=body.encode("utf-8", "replace"), headers=FORM)
            n += 1
            if r.status_code >= 500:
                bad.append((path, v[:15], r.status_code))
    assert n >= 100 and bad == [], bad[:6]
    assert e.c.get(f"/p/{tok}").status_code == 200                                      # the page still works after the abuse
