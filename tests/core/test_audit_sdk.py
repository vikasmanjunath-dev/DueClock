"""The two client libraries report a non-JSON error as an API error and survive a date-style Retry-After."""
import json
import os
import shutil
import subprocess
import sys

import httpx
import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, os.path.join(ROOT, "sdk", "python"))


def test_python_client_handles_a_proxy_error_and_a_date_retry_after():
    import dueclock_client as C
    seen = []

    def handler(request):
        seen.append(1)
        if len(seen) == 1:
            return httpx.Response(429, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})
        return httpx.Response(502, text="<html>Bad Gateway</html>")

    dc = C.DueClock("https://x.test", "k", http=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(C.ApiError) as err:
        dc.invoices()
    assert err.value.status == 502 and "Bad Gateway" in err.value.detail


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_javascript_client_handles_a_proxy_error_and_a_date_retry_after():
    sdk = "file://" + os.path.abspath(os.path.join(ROOT, "sdk", "js", "dueclock.mjs"))
    script = f"""import {{ DueClock }} from {json.dumps(sdk)};
let n = 0;
const dc = new DueClock("https://x.test/", "k", async () => ++n === 1
  ? new Response("", {{ status: 429, headers: {{ "Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT" }} }})
  : new Response("<html>Bad Gateway</html>", {{ status: 502 }}));
try {{ await dc.invoices(); }} catch (e) {{ console.log(e.name, e.constructor.name, e.status, e.detail); }}"""
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
    assert "ApiError 502 <html>Bad Gateway</html>" in r.stdout and "TimeoutNaN" not in r.stderr, (r.stdout, r.stderr)
