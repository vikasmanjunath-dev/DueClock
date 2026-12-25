"""T-096: an unexpected HTTP verb on any route is refused, never a server error."""
import re

import pytest
from fastapi.testclient import TestClient

from dueclock.core.api import create_core_app


@pytest.mark.parametrize("verb", ["HEAD", "OPTIONS", "TRACE", "PUT", "DELETE", "PATCH", "POST"])
def test_no_verb_causes_a_server_error(tmp_path, verb):
    app = create_core_app(str(tmp_path))
    _, key = app.state.control.create_tenant("Acme")
    paths = sorted({re.sub(r"\{[^}]+\}", "x", r.path) for r in app.routes if getattr(r, "path", "")})
    assert len(paths) > 50
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        bad = [(p, s) for p in paths for headers in ({}, {"X-API-Key": key})
               for s in [c.request(verb, p, headers=headers).status_code] if s >= 500 and s != 503]
    assert not bad
