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
    """The named paths, else every file git tracks, else (outside a repository) every file below here."""
    if not paths:
        try:
            tracked = [f for f in subprocess.run(["git", "ls-files", "-z"], capture_output=True, text=True, check=True).stdout.split("\0") if f]
        except Exception:
            tracked = []
        if tracked:
            yield from tracked
            return
    for root in paths or ["."]:
        if os.path.isfile(root):
            yield root
            continue
        for d, dirs, fs in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".venv")]      # only when walking: a tracked file is always read
            for f in fs:
                yield os.path.join(d, f)


def scan(paths=None):
    """Returns (hits, number of files read)."""
    hits, read = [], 0
    for f in files(paths):
        if f.endswith(SKIP_EXT):
            continue
        try:
            text = open(f, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        read += 1
        for ln, line in enumerate(text.splitlines(), 1):
            if ALLOW in line:
                continue
            for name, rx in RULES:
                if rx.search(line):
                    hits.append((f, ln, name))
    return hits, read


def scan_history(repo="."):
    """Every line ever added on any ref: a secret removed later is still readable by anyone with a clone. Returns (hits, commits read)."""
    log = subprocess.run(["git", "-C", repo, "log", "--all", "-p", "-U0", "--no-color", "--format=%x00%h"], capture_output=True, check=True).stdout.decode("utf-8", "ignore")
    hits, commit, path, commits = set(), "", "", 0
    for line in log.split("\n"):
        if line.startswith("\0"):
            commit, commits = line[1:], commits + 1
        elif line.startswith("+++ "):
            path = line[6:]
        elif line.startswith("+") and ALLOW not in line and not path.endswith(SKIP_EXT):
            hits.update((commit, path, name) for name, rx in RULES if rx.search(line))
    return sorted(hits), commits


if __name__ == "__main__" and sys.argv[1:2] == ["--history"]:
    h, read = scan_history(*sys.argv[2:3])
    for commit, f, name in h:
        print(f"{commit} {f}: {name}")           # never prints the value
    print(f"{len(h)} possible secret(s) in history" if h else f"no secrets found in {read} commits")
    sys.exit(2 if not read else 1 if h else 0)

if __name__ == "__main__":
    h, read = scan(sys.argv[1:])
    if not read:                                       # a scan that looked at nothing must never pass
        print("no files were scanned")
        sys.exit(2)
    for f, ln, name in h:
        print(f"{f}:{ln}: {name}")           # never prints the value
    print(f"{len(h)} possible secret(s) found" if h else f"no secrets found in {read} files")
    sys.exit(1 if h else 0)
