"""Fails (exit 1) when a tracked file contains something that looks like a live secret. Used by CI and runnable locally:  python scripts/scan_secrets.py [paths...]"""
import os
import re
import subprocess
import sys

RULES = [
    ("DueClock API key", re.compile(r"\bdc_(?!replace_with)[A-Za-z0-9_\-]{30,}")),
    ("Supabase secret key", re.compile(r"\bsb_secret_[A-Za-z0-9_\-]{10,}")),
    ("Postgres URL with password", re.compile(r"postgres(?:ql)?://[^:/\s@'\"<>$]+:(?!\*+|<|\{|\$|xxx|password|PASS|\[)[^@\s'\"<>]{4,}@(?!localhost|127\.0\.0\.1)")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Meta access token", re.compile(r"\bEAA[A-Za-z0-9]{40,}")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("Generic secret assignment", re.compile(r"(?i)\b(?:secret|token_secret|api_secret|password)\s*=\s*[\"'][A-Za-z0-9+/_\-]{24,}[\"']")),
]
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "dist", "build", "data"}
SKIP_EXT = (".png", ".jpg", ".webp", ".pdf", ".xlsx", ".docx", ".zip", ".db", ".pyc", ".exe")
ALLOW = "scan-secrets: allow"


def files(paths):
    try:
        out = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split("\n")
        if out and not paths:
            return [f for f in out if f]
    except Exception:
        pass
    for root in paths or ["."]:
        if os.path.isfile(root):
            yield root
            continue
        for d, dirs, fs in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
            for f in fs:
                yield os.path.join(d, f)


def scan(paths=None):
    hits = []
    for f in files(paths):
        if f.endswith(SKIP_EXT) or any(part in SKIP_DIRS or part.startswith(".venv") for part in f.split(os.sep)):
            continue
        try:
            text = open(f, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        for ln, line in enumerate(text.splitlines(), 1):
            if ALLOW in line:
                continue
            for name, rx in RULES:
                if rx.search(line):
                    hits.append((f, ln, name))
    return hits


if __name__ == "__main__":
    h = scan(sys.argv[1:])
    for f, ln, name in h:
        print(f"{f}:{ln}: {name}")           # never prints the value
    print(f"{len(h)} possible secret(s) found" if h else "no secrets found")
    sys.exit(1 if h else 0)
