"""The planning files stay consistent: unique IDs, resolvable references, no orphan KR or risk, progress block current."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
import check_os_files as C  # noqa: E402


def test_planning_files_are_consistent_and_progress_is_current(capsys):
    rc = C.main(check_only=True)
    out = capsys.readouterr().out
    assert rc == 0, out
