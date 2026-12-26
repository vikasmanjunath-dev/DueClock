"""T-117: the changelog stays readable: dated sections go forward in time, none is empty, and no entry runs past 300 characters."""
import pathlib
import re

TEXT = (pathlib.Path(__file__).resolve().parents[2] / "CHANGELOG.md").read_text(encoding="utf-8")


def sections():
    out = []
    for line in TEXT.split("\n"):
        if line.startswith("## "):
            out.append((line[3:], []))
        elif line.startswith("- ") and out:
            out[-1][1].append(line)
    return out


def test_every_section_has_entries_and_every_entry_is_short():
    assert len(sections()) > 5
    for title, entries in sections():
        assert entries, title
        for entry in entries:
            assert len(entry) <= 300, (title, entry[:80])


def test_dated_sections_go_forward():
    firsts = [m.group(0) for title, _ in sections() if (m := re.match(r"\d{4}-\d\d-\d\d", title))]
    assert firsts == sorted(firsts)
