"""Hostile filenames on evidence uploads (audit): whatever the name, the download header carries only safe characters, so a name cannot inject a header or escape the quotes."""
import base64
import re

from tests.core.test_reminders import Env, rec

NAMES = ['a"b.pdf', "a\r\nX-Evil: 1.pdf", "../../etc/passwd.pdf", "..\\..\\win.pdf", "नमस्ते.pdf", "a\x00b.pdf", "tab\tname.pdf", "x" * 400 + ".pdf", ";\\\".pdf", "\u202egnp.pdf"]


def test_download_header_never_carries_anything_but_safe_filename_characters(tmp_path):
    e = Env(tmp_path, records=[rec(1, date_="2026-11-01")])
    iid = e.invoices()["INV/1"]["id"]
    for i, name in enumerate(NAMES):
        body = {"kind": "PO", "filename": name, "content_base64": base64.b64encode(b"%PDF-1.4 " + bytes([65 + i]) * 9).decode()}
        r = e.c.post(f"/v1/invoices/{iid}/evidence", json=body, headers=e.h)
        assert r.status_code == 200, (name[:20], r.status_code, r.text[:100])
        eid = r.json().get("id") or r.json().get("evidence_id") or r.json()["evidence"]["id"]
        d = e.c.get(f"/v1/evidence/{eid}/download", headers=e.h)
        assert d.status_code == 200 and d.headers["x-content-type-options"] == "nosniff"
        disp = d.headers["content-disposition"]
        assert re.fullmatch(r'attachment; filename="[A-Za-z0-9._ -]{1,100}"', disp), (name[:20], disp)
        assert "x-evil" not in {k.lower() for k in d.headers}


def test_long_names_are_shortened_without_losing_the_extension():
    from dueclock.core.evidence import clean_filename
    n = clean_filename("a" * 400 + ".pdf")
    assert len(n) == 100 and n.endswith(".pdf")
    assert clean_filename("b" * 400) == "b" * 100                          # no extension: plain cut
    assert clean_filename("c" * 400 + "." + "z" * 30) == ("c" * 400 + "." + "z" * 30)[:100]     # an absurdly long "extension" is cut like text
    assert clean_filename("report.pdf") == "report.pdf" and clean_filename("") == "file" and clean_filename("...") == "file"
