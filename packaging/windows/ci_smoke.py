"""Windows-only behaviour of the connector, run against the real operating system: DPAPI, log rotation and Task Scheduler.

    python packaging/windows/ci_smoke.py

It needs no TallyPrime and no cloud. It registers the real task name, so it refuses to start where that task already exists
(a PC with the connector installed) and removes what it registered.
"""
import json
import logging
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from dueclock.connector.config import ConnectorConfig  # noqa: E402
from dueclock.connector.protect import DpapiProtector, get_protector  # noqa: E402
from dueclock.connector.service import setup_logging  # noqa: E402
from dueclock.connector import task_scheduler as ts  # noqa: E402

KEY = "dc_" + "s" * 30


def check(ok, what):
    if not ok:
        raise SystemExit(f"FAIL: {what}")
    print(f"ok: {what}")


def dpapi(folder):
    p = get_protector()
    check(isinstance(p, DpapiProtector), "Windows uses DPAPI")
    for secret in (KEY, "\u0926\u0941\u0915\u093e\u0928 " * 500):
        blob = p.protect(secret)
        check(blob.startswith("dpapi:") and p.unprotect(blob) == secret, f"DPAPI round trip ({len(secret)} characters)")
    check(KEY not in p.protect(KEY), "the protected value does not show the key")
    path = os.path.join(folder, "connector.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"cloud_url": "https://x.example.com", "api_key_protected": p.protect(KEY)}, f)
    os.environ.pop("DUECLOCK_API_KEY", None)
    check(ConnectorConfig.load(path).api_key == KEY, "a config with a DPAPI key loads")


def rotation(folder):
    log = os.path.join(folder, "connector.log")
    setup_logging(ConnectorConfig("https://x.example.com", KEY, log_path=log))
    stderr_handlers = [h for h in logging.getLogger().handlers if not isinstance(h, logging.FileHandler)]
    for h in stderr_handlers:                                  # 13 MB of lines belongs in the file, not in the job log
        logging.getLogger().removeHandler(h)
    errors = []
    original, logging.Handler.handleError = logging.Handler.handleError, lambda self, record: errors.append(sys.exc_info()[1])
    try:
        for i in range(13_000):
            logging.getLogger("dueclock.connector").info("line %d %s %s", i, KEY, "x" * 1000)
    finally:
        logging.Handler.handleError = original
        logging.shutdown()
        logging.getLogger().handlers.clear()
    check(not errors, f"no error while rotating {errors[:1]}")
    names = sorted(n for n in os.listdir(folder) if n.startswith("connector.log"))
    check(names == ["connector.log"] + [f"connector.log.{i}" for i in range(1, 6)], f"five old logs are kept: {names}")
    check(all(os.path.getsize(os.path.join(folder, n)) <= 2_000_000 for n in names), "no log is over 2 MB")
    with open(log, encoding="utf-8") as f:
        check(KEY not in f.read(), "the key is not in the log")


def scheduler(folder):
    check(ts.task_status() == "missing", "no connector task exists before the test (never overwrite a real install)")
    command, arguments = ts.action_for_run(os.path.join(folder, "a folder & more", "connector.json"), frozen=False)
    try:
        check(ts.install_task(command, arguments) == "installed", "schtasks accepts the task definition")
        check(ts.task_status() == "installed", "the task is found")
        r = subprocess.run(["schtasks", "/Query", "/TN", ts.TASK_NAME, "/XML"], capture_output=True, timeout=60)
        check(r.returncode == 0, "the registered task can be read back")
        raw = r.stdout
        text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", errors="replace")
        root = ET.fromstring(text[text.index("<Task"):])
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}

        def value(path):
            node = root.find(path, ns)
            return None if node is None else node.text

        check(value(".//t:Actions/t:Exec/t:Command") == command, "the command is kept")
        check(value(".//t:Actions/t:Exec/t:Arguments") == arguments, "the arguments are kept")
        check(value(".//t:TimeTrigger/t:Repetition/t:Interval") == "PT1H" or value(".//t:TimeTrigger/t:Repetition/t:Interval") == "PT60M", "it repeats every hour")
        check(root.find(".//t:LogonTrigger", ns) is not None, "it also runs at sign-in")
        check(value(".//t:RunLevel") in (None, "LeastPrivilege"), "it does not ask for elevation")
        check(ts.install_task(command, arguments) == "installed", "installing again replaces the task")
    finally:
        removed = ts.remove_task()
    check(removed == "removed", "the task is removed")
    check(ts.task_status() == "missing" and ts.remove_task() == "not found", "it is gone, and removing twice is harmless")


if __name__ == "__main__":
    if not sys.platform.startswith("win"):
        raise SystemExit("this smoke test runs on Windows only")
    with tempfile.TemporaryDirectory() as tmp:
        for step in (dpapi, rotation, scheduler):
            sub = os.path.join(tmp, step.__name__)
            os.makedirs(sub)
            step(sub)
    print("Windows smoke test passed")
