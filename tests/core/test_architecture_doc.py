import pathlib


def test_architecture_names_every_core_module():
    doc = pathlib.Path("docs/Architecture.md").read_text(encoding="utf-8")
    missing = [p.name for p in sorted(pathlib.Path("dueclock/core").glob("*.py")) if f"`{p.name}`" not in doc]
    assert missing == []
