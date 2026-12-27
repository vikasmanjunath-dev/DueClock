"""Environment drift (T-111): every DUECLOCK_* variable the code reads is documented, and nothing documented is unknown to the code."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
NAME = re.compile(r"\bDUECLOCK_[A-Z0-9_]+\b")
TEST_ONLY = {"DUECLOCK_TEST_PG_SHARED", "DUECLOCK_TEST_PG_CONTROL", "DUECLOCK_TEST_PG_URL", "DUECLOCK_TEST_PG_ADMIN"}


def _names(paths):
    out = {}
    for p in paths:
        for n in NAME.findall(p.read_text(errors="ignore")):
            out.setdefault(n, p.name)
    return out


def test_every_variable_the_server_reads_is_documented():
    code = _names(sorted((ROOT / "dueclock" / "core").glob("*.py")))
    docs = set(_names([ROOT / "docs" / "CLI_and_Config.md", ROOT / "deploy" / "README_DEPLOY.md", ROOT / "docs" / "Operations_Runbook.md", ROOT / "docs" / "Owner_Guide.md"]))
    missing = sorted(n for n in code if n not in docs and n not in TEST_ONLY and not n.endswith("_"))
    assert len(code) >= 30, len(code)
    assert missing == [], missing


def test_no_document_names_a_variable_the_code_does_not_know():
    code = set(_names(sorted((ROOT / "dueclock").rglob("*.py")) + sorted((ROOT / "scripts").glob("*.py")) + sorted((ROOT / "deploy").rglob("*")) if False else sorted((ROOT / "dueclock").rglob("*.py")) + sorted((ROOT / "scripts").glob("*.py"))))
    code |= set(_names([p for p in (ROOT / "deploy").rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml", ".sh", ".toml", ".service", ".env", ".example", ".json", ".py", ".ps1", ".bat", ".iss")]))
    docs = _names([ROOT / "docs" / "CLI_and_Config.md", ROOT / "deploy" / "README_DEPLOY.md"])
    ghosts = sorted(n for n in docs if n not in code and not n.endswith("_") and n not in TEST_ONLY)
    assert ghosts == [], ghosts
