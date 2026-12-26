"""LOG.md format gate (T-118): the planning-files check rejects a malformed or out-of-order log line and accepts the real log."""
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_os_files", ROOT / "scripts" / "check_os_files.py")
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)


def _errs(tmp_path, text):
    p = tmp_path / "LOG.md"
    p.write_text(text, encoding="utf-8")
    return C.log_errors(str(p))


def test_good_lines_pass_and_prose_lines_are_ignored(tmp_path):
    assert _errs(tmp_path, "# LOG\n\nFormat: x\n2026-11-23 | did a thing | 10 passed | abc\n2026-11-23 | same day\n2026-11-24 | next day |\n") == []


def test_bad_dates_backwards_dates_empty_text_and_control_characters_are_found(tmp_path):
    out = _errs(tmp_path, "2026-13-01 | month 13 | x\n2026-11-24 | ok | x\n2026-11-23 | goes back | x\n2026-11-25 |\n2026-11-26 | has \x00 nul | x\n")
    text = " ".join(out)
    assert "not a date" in text and "goes back" in text and "needs a date and a text" in text and "control character" in text


def test_the_real_log_is_clean():
    assert C.log_errors(str(ROOT / "LOG.md")) == []
