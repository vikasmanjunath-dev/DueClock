import importlib.util
import json
import pathlib
import shutil
import subprocess

import pytest

from tests.core.test_reminders import Env, rec

ROOT = pathlib.Path(__file__).resolve().parents[2]


def python_sdk():
    spec = importlib.util.spec_from_file_location("dc_sdk", ROOT / "sdk/python/dueclock_client.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_python_sdk_reuses_the_body_on_304_and_refreshes_on_change(tmp_path):
    e = Env(tmp_path)
    codes = []
    e.c.event_hooks["response"] = [lambda r: codes.append(r.status_code)]
    dc = python_sdk().DueClock("http://testserver", e.h["X-API-Key"], http=e.c)
    first = dc.invoices()
    first["invoices"].clear()                                        # a caller's edit must not poison the next answer
    assert len(dc.invoices()["invoices"]) == 1 and codes == [200, 304]
    assert dc.invoices(include_paid=True)["invoices"] and codes[-1] == 200          # other parameters, other entry
    e.sync([rec(1, pending=400)])
    assert dc.invoices()["invoices"][0]["outstanding"] == 400 and codes[-1] == 200
    dc.CACHED = 1
    dc.invoice(dc.invoices()["invoices"][0]["id"])
    assert len(dc._seen) <= 2 and len(dc._seen) >= 1


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node 18+")
def test_js_sdk_sends_the_tag_and_reuses_the_body(tmp_path):
    script = f'''
import {{ DueClock }} from {json.dumps((ROOT / "sdk/js/dueclock.mjs").as_uri())};
const sent = [];
const answers = [[200, '{{"n":1}}', 'W/"a"'], [304, null, 'W/"a"'], [200, '{{"n":2}}', 'W/"b"']];
const fake = async (url, o) => {{ sent.push(o.headers["If-None-Match"] ?? null); const [s, b, t] = answers.shift();
  return new Response(b, {{ status: s, headers: {{ "content-type": "application/json", etag: t }} }}); }};
const dc = new DueClock("http://x", "k", fake);
const got = [await dc.invoices(), await dc.invoices(), await dc.invoices()];
console.log(JSON.stringify([sent, got.map((g) => g.n)]));
'''
    out = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-500:]
    assert json.loads(out.stdout) == [[None, 'W/"a"', 'W/"a"'], [1, 1, 2]]
