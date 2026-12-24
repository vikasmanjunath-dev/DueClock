"""The generic mutation tool (T-065): it makes one change per mutant, skips docstrings and `# nomut` lines, and its mutants are valid Python."""
import importlib.util
import os

spec = importlib.util.spec_from_file_location("mutate_module", os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "mutate_module.py"))
mm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mm)

SRC = '''"""Doc 5."""
def f(a, b):
    if a < b and not b == 3:
        return a + 7
    return a - b  # nomut
'''


def test_one_change_per_mutant_and_every_mutant_compiles():
    ms = mm.mutants(SRC)
    kinds = " | ".join(d for d, _ in ms)
    assert "Lt -> LtE" in kinds and "and <-> or" in kinds and "drop `not`" in kinds and "Add -> Sub" in kinds and "7 -> 8" in kinds and "Eq -> NotEq" in kinds
    assert "Doc" not in kinds and not any("line 5" in d for d, _ in ms)             # docstring number and the nomut line are left alone
    for d, m in ms:
        compile(m, "m", "exec")
        assert m != SRC
    dropped = next(m for d, m in ms if "drop `not`" in d)
    assert "not" not in dropped and "b == 3" in dropped


def test_default_tests_find_files_that_mention_the_module():
    assert any(t.endswith("test_settlement.py") for t in mm.default_tests("dueclock/core/settlement.py")) and not any(t.endswith("test_mutate_module.py") for t in mm.default_tests("dueclock/core/settlement.py"))
    assert mm.default_tests("dueclock/core/" + "zz" + "qq" + "x.py") == []


def test_a_mutant_that_the_tests_catch_is_reported_killed_and_one_they_miss_survived(tmp_path):
    """End to end on a throw-away copy: the runner must import the MUTATED package (a symlinked tests folder once let the real one win and hid every kill)."""
    killed = mm.run_one(("dueclock/core/settlement.py", "x", open(os.path.join(mm.ROOT, "dueclock/core/settlement.py")).read().replace("if pay_amount is not None and pay_amount <= 0:", "if pay_amount is not None and pay_amount <= -1:"), ["tests/core/test_settlement.py"]))
    assert killed[1] == "killed"
    same = mm.run_one(("dueclock/core/settlement.py", "same", open(os.path.join(mm.ROOT, "dueclock/core/settlement.py")).read(), ["tests/core/test_settlement.py"]))
    assert same[1] == "survived"
