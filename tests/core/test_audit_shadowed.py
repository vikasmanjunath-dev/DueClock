"""A second method or function with the same name silently replaces the first; the dead one then reads as live code."""
import ast
import collections
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2] / "dueclock"


def test_nothing_in_the_package_is_defined_twice():
    twice = []
    for path in sorted(ROOT.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, (ast.Module, ast.ClassDef)):
                continue
            seen = collections.Counter(b.name for b in node.body
                                       if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                                       and not any("setter" in ast.dump(d) or "overload" in ast.dump(d) for d in b.decorator_list))
            twice += [f"{path.name}:{getattr(node, 'name', '<module>')}.{name}" for name, n in seen.items() if n > 1]
    assert twice == []
