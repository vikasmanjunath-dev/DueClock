"""After a form is submitted the owner is told what happened: every message code a screen can redirect with has words for it."""
import re
from pathlib import Path

from dueclock.core import owner_pages as P

SOURCES = [p.read_text(encoding="utf-8") for p in (Path(__file__).resolve().parents[2] / "dueclock" / "core").glob("*.py")
           if p.name != "scan_ui.py"]                                    # the public scan page words its own messages


def codes(kind):
    """``kind`` is "err" or "msg": the query name, or for success messages also the second argument of ``back(path, "code")``."""
    found = set()
    for text in SOURCES:
        found |= set(re.findall(rf'\b{kind}="([a-z_]{{2,}})"', text)) | set(re.findall(rf"[?&]{kind}=([a-z_]{{2,}})", text))
        if kind == "msg":
            found |= set(re.findall(r'\bback\((?:f?"[^"]*"|[a-z_]+), "([a-z_]{2,})"', text))
    return found - {"user_"}                                                  # "user_" + one of the three endings checked below


def test_every_error_code_has_words_that_say_what_happened():
    used = codes("err") | {"user_password", "user_invalid", "user_last_owner"}
    assert len(used) > 15 and sorted(used - set(P.FLASH_ERR)) == []
    assert all(len(words) > 20 and words.endswith((".", ")")) for words in P.FLASH_ERR.values())


def test_every_success_code_has_words():
    used = codes("msg")
    assert len(used) > 10 and sorted(used - set(P.FLASH)) == []
