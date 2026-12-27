"""Mutation test for any module (T-065). Applies ONE small bug at a time (comparison flipped, + and - swapped, and/or swapped, a number off by one, `not` dropped) to a COPY
of the module and runs the tests that mention it. A mutant the tests do not catch ("survived") is either a missing test or an equivalent change. The real source is never touched.

    python scripts/mutate_module.py dueclock/core/settlement.py [--tests tests/core/test_x.py ...] [--max 60] [--min-score 90] [--workers 4] [--seed 1]
A line containing `# nomut` (with the reason after it) is skipped. Exit code 1 when the kill rate is below --min-score.
"""
import argparse
import ast
import concurrent.futures as cf
import copy
import os
import random
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CMP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq}
_ARITH = {ast.Add: ast.Sub, ast.Sub: ast.Add}


def _docstring_ids(tree):
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(getattr(n.body[0], "value", None), ast.Constant):
            out.add(id(n.body[0].value))
    return out


def sites(tree, skip_lines=()):
    """(node, kind) for every place a mutation applies, in a stable order."""
    doc = _docstring_ids(tree)
    out = []
    for n in ast.walk(tree):
        if getattr(n, "lineno", None) in skip_lines:
            continue
        if isinstance(n, ast.Compare) and any(type(o) in _CMP for o in n.ops):
            out.append((n, "compare"))
        elif isinstance(n, ast.BinOp) and type(n.op) in _ARITH:
            out.append((n, "arith"))
        elif isinstance(n, ast.BoolOp):
            out.append((n, "boolop"))
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            out.append((n, "not"))
        elif isinstance(n, ast.Constant) and type(n.value) is int and id(n) not in doc:
            out.append((n, "number"))
    return out


def mutants(source: str):
    """[(description, mutated source)]; every one differs from the original by exactly one change."""
    tree = ast.parse(source)
    skip = {i for i, line in enumerate(source.splitlines(), 1) if "# nomut" in line}
    found = sites(tree, skip)
    out = []
    for idx, (node, kind) in enumerate(found):
        t2 = copy.deepcopy(tree)
        target = sites(t2, skip)[idx][0]
        desc = f"line {node.lineno}: "
        if kind == "compare":
            i = next(k for k, o in enumerate(target.ops) if type(o) in _CMP)
            desc += f"{type(target.ops[i]).__name__} -> {_CMP[type(target.ops[i])].__name__}"
            target.ops[i] = _CMP[type(target.ops[i])]()
        elif kind == "arith":
            desc += f"{type(target.op).__name__} -> {_ARITH[type(target.op)].__name__}"
            target.op = _ARITH[type(target.op)]()
        elif kind == "boolop":
            desc += "and <-> or"
            target.op = ast.Or() if isinstance(target.op, ast.And) else ast.And()
        elif kind == "not":
            desc += "drop `not`"
        else:
            desc += f"{target.value} -> {target.value + 1}"
            target.value += 1
        if kind == "not":
            t2 = copy.deepcopy(tree)
            _drop_not(t2, idx, skip)
        ast.fix_missing_locations(t2)
        try:
            out.append((desc, ast.unparse(t2)))
        except Exception:
            continue
    return out


def _drop_not(tree, idx, skip):
    target = sites(tree, skip)[idx][0]
    for parent in ast.walk(tree):
        for f, v in ast.iter_fields(parent):
            if v is target:
                setattr(parent, f, target.operand)
            elif isinstance(v, list):
                for k, item in enumerate(v):
                    if item is target:
                        v[k] = target.operand


def default_tests(module_path: str):
    stem = os.path.splitext(os.path.basename(module_path))[0]
    found = []
    for root, _, files in os.walk(os.path.join(ROOT, "tests")):
        for f in sorted(files):
            if f.startswith("test_") and f.endswith(".py") and f != "test_mutate_module.py":          # not the tool's own test, which names modules as examples
                p = os.path.join(root, f)
                if stem in open(p, encoding="utf-8", errors="ignore").read():
                    found.append(os.path.relpath(p, ROOT))
    return sorted(found)


def run_one(args):
    module_rel, desc, mutated, tests = args
    tmp = tempfile.mkdtemp(prefix="mutm")
    try:
        shutil.copytree(os.path.join(ROOT, "dueclock"), os.path.join(tmp, "dueclock"), ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(os.path.join(ROOT, "tests"), os.path.join(tmp, "tests"), ignore=shutil.ignore_patterns("__pycache__"))      # a copy, not a link: pytest must import the mutated package, not the real one
        with open(os.path.join(tmp, module_rel), "w", encoding="utf-8") as f:
            f.write(mutated)
        try:
            r = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *tests], cwd=tmp, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            return desc, "killed"                                             # a hang is a detected change
        return desc, "survived" if r.returncode == 0 else "killed"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("module")
    ap.add_argument("--tests", nargs="*", default=None)
    ap.add_argument("--max", type=int, default=60)
    ap.add_argument("--min-score", type=float, default=90)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    module_rel = os.path.relpath(os.path.abspath(a.module), ROOT)
    src = open(os.path.join(ROOT, module_rel), encoding="utf-8").read()
    muts = mutants(src)
    random.Random(a.seed).shuffle(muts)
    muts = muts[:a.max]
    tests = a.tests or default_tests(module_rel)
    if not tests or not muts:
        print("nothing to do: no tests mention the module" if not tests else "no mutation sites")
        return 1
    print(f"{module_rel}: {len(muts)} mutants against {len(tests)} test files")
    with cf.ThreadPoolExecutor(a.workers) as ex:
        res = list(ex.map(run_one, [(module_rel, d, m, tests) for d, m in muts]))
    survived = [d for d, s in res if s == "survived"]
    score = 100.0 * (len(res) - len(survived)) / len(res)
    for d in survived:
        print("SURVIVED:", d)
    print(f"killed {len(res) - len(survived)}/{len(res)} = {score:.0f}%")
    return 0 if score >= a.min_score else 1


if __name__ == "__main__":
    sys.exit(main())
