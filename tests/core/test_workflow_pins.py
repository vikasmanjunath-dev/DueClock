"""CI hygiene (T-115, T-116): every third-party action is pinned and every workflow sets minimal permissions."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
WF = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))


def test_workflows_exist():
    assert len(WF) >= 3


def test_every_action_is_pinned_to_a_full_commit_or_a_version_tag():
    loose = []
    for p in WF:
        for ln in p.read_text().splitlines():
            m = re.match(r"\s*-?\s*uses:\s*([^\s#]+)", ln)
            if m and not m.group(1).startswith("./"):
                ref = m.group(1).split("@", 1)[1] if "@" in m.group(1) else ""
                if not (re.fullmatch(r"[0-9a-f]{40}", ref) or re.fullmatch(r"v\d+(\.\d+){0,2}", ref)):
                    loose.append((p.name, m.group(1)))
    assert loose == [], loose                                  # a branch name such as @main can change under us; a version tag or a SHA cannot (silently)


def test_every_workflow_limits_the_token_permissions():
    open_ = [p.name for p in WF if not re.search(r"^permissions:", p.read_text(), re.M) and not re.search(r"^\s+permissions:", p.read_text(), re.M)]
    assert open_ == [], open_


def test_dependabot_watches_pip_and_actions_weekly():
    text = (ROOT / ".github" / "dependabot.yml").read_text()
    for eco in ("pip", "github-actions"):
        assert f'package-ecosystem: "{eco}"' in text
    assert text.count('interval: "weekly"') == 2
