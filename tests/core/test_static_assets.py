"""The fixed files the browser loads (service worker, manifest, icons) are the same whatever the address says (B-125)."""
import pytest

from tests.core.test_owner_ui import Env

ASSETS = ("/app/pwa.js", "/app/sw.js", "/app/offline", "/app/manifest.webmanifest", "/app/icon-192.png", "/app/icon-512.png")
FORGED = "_b=%3Cscript%3Ealert(1)%3C%2Fscript%3E&_c=text/html&_h=x&body=x&content_type=text/html&headers=x"


@pytest.mark.parametrize("path", ASSETS)
def test_the_query_string_cannot_change_what_is_served(tmp_path, path):
    e = Env(tmp_path)
    plain, forged = e.c.get(path), e.c.get(f"{path}?{FORGED}")
    assert plain.status_code == forged.status_code == 200
    assert (forged.content, forged.headers["content-type"]) == (plain.content, plain.headers["content-type"])


def test_a_character_outside_latin_1_in_the_query_is_not_a_server_error(tmp_path):
    e = Env(tmp_path)
    assert e.c.get("/app/manifest.webmanifest?_c=%F0%9F%92%A5").status_code == 200
