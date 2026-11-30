"""Docs audit: every command a guide tells a person to type must exist."""
import glob
import importlib.util
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOCS = [os.path.join(ROOT, p) for p in ("README.md", "README_CORE.md", "deploy/README_DEPLOY.md")] + glob.glob(os.path.join(ROOT, "docs", "*.md")) + glob.glob(os.path.join(ROOT, "packaging", "**", "*.md"), recursive=True)


def _text():
    return "\n".join(open(p, encoding="utf-8").read() for p in DOCS if os.path.exists(p))


def test_every_python_module_named_in_the_guides_exists():
    mods = sorted(set(re.findall(r"python3? -m ([A-Za-z_][A-Za-z0-9_.]*)", _text())))
    assert "dueclock.core.cli" in mods and len(mods) >= 8, mods
    missing = [m for m in mods if importlib.util.find_spec(m) is None]
    assert missing == [], missing


def test_every_connector_and_server_subcommand_named_in_the_guides_exists():
    from dueclock.connector import cli as connector_cli
    src = open(os.path.join(ROOT, "dueclock", "connector", "cli.py"), encoding="utf-8").read()
    choices = set(re.findall(r'"([a-z\-]+)"', re.search(r'choices=\[(.*?)\]', src, re.S).group(1)))
    named = set(re.findall(r"dueclock-connector ([a-z][a-z\-]+)", _text())) | set(re.findall(r"dueclock\.connector ([a-z][a-z\-]+)", _text()))
    named = {n for n in named if not n.startswith("-")}
    assert named, "the guides should name connector commands"
    unknown = sorted(n for n in named if n not in choices and n not in ("is", "to", "and", "or", "the", "on", "in", "for", "can", "will", "runs", "has", "uses", "with", "reads", "does", "never"))
    assert unknown == [], (unknown, sorted(choices))
