"""Gate for goals.md / blueprint.md / plan.md / tracker.md: unique IDs, every reference resolves, no orphan KR/risk/task, estimates ≤8 h, vague words quantified,
no TBD without an owner or date. Rewrites the progress block in tracker.md.   python3 scripts/check_os_files.py [--check]   (--check: fail instead of rewriting)"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
read = lambda n: open(os.path.join(ROOT, n), encoding="utf-8").read()
VAGUE = re.compile(r"\b(fast|scalable|robust|secure|simple|reliable)\b", re.I)
REF = re.compile(r"\b(KR\d\.\d|O\d|G\d|K\d|R-\d{3}|D-\d{3}|A-\d{3}|Q-\d{3}|M\d|F-\d{3}|B-\d{3}|T-\d{3})\b")


def rows(text, first_col_re):
    return [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in text.splitlines() if ln.startswith("|") and re.match(first_col_re, ln.strip("| ").split("|")[0].strip())]


def log_errors(path: str) -> list:
    """LOG.md is append-only: every entry starts with a real date, has at least a date and a text field separated by bars, dates never go backwards, and no control characters."""
    import datetime as _dt
    if not os.path.exists(path):
        return []
    errs, last = [], ""
    for n, ln in enumerate(open(path, encoding="utf-8").read().split("\n"), 1):
        if re.search(r"[\x00-\x08\x0b-\x1f]", ln):
            errs.append(f"LOG.md:{n}: control character")
        if not re.match(r"^\d{4}-\d\d-\d\d \|", ln):
            continue
        d = ln[:10]
        try:
            _dt.date.fromisoformat(d)
        except ValueError:
            errs.append(f"LOG.md:{n}: not a date: {d}")
            continue
        if len([c for c in ln.split("|") if c.strip()]) < 2:
            errs.append(f"LOG.md:{n}: needs a date and a text")
        if d < last:
            errs.append(f"LOG.md:{n}: date {d} goes back from {last}")
        last = max(last, d)
    return errs


def main(check_only: bool = False) -> int:
    goals, bp, plan, tr = read("goals.md"), read("blueprint.md"), read("plan.md"), read("tracker.md")
    errs = []
    defined = {}
    for kind, text, rx in (("KR", goals, r"^KR\d\.\d$"), ("O", goals, r"^O\d$"), ("G", goals, r"^$"), ("R", bp, r"^R-\d{3}$"), ("D", bp, r"^D-\d{3}$"), ("A", bp, r"^A-\d{3}$"),
                           ("M", plan, r"^M\d$"), ("T", tr, r"^T-\d{3}$")):
        ids = [r[0] for r in rows(text, rx)] if kind != "G" else [f"G{i}" for i in range(1, 10) if re.search(rf"\bG{i}\b", goals)]
        if len(ids) != len(set(ids)):
            errs.append(f"duplicate {kind} ids: {sorted({i for i in ids if ids.count(i) > 1})}")
        defined[kind] = set(ids)
    defined["K"] = set(re.findall(r"^K(\d) ", goals, re.M)) and {f"K{n}" for n in re.findall(r"^K(\d) ", goals, re.M)}
    defined["Q"] = set(re.findall(r"\bQ-\d{3}\b", bp))
    all_ids = set().union(*defined.values())
    tasks = rows(tr, r"^T-\d{3}$")
    traced = set()
    for t in tasks:
        tid, m, est, status, deps, acc, traces = t[0], t[1], t[5], t[6], t[7], t[8], t[9]
        if m not in defined["M"]:
            errs.append(f"{tid}: unknown milestone {m}")
        if not traces or not acc:
            errs.append(f"{tid}: missing acceptance or traces")
        if est not in ("—", "") and float(est) > 8:
            errs.append(f"{tid}: estimate {est} h > 8")
        for ref in REF.findall(traces):
            traced.add(ref)
            if ref not in all_ids and not re.match(r"^(F|B)-", ref):
                errs.append(f"{tid}: unresolved trace {ref}")
    for kind in ("KR", "R"):
        for i in sorted(defined[kind] - traced):
            errs.append(f"orphan {kind}: {i} has no task")
    plan_rows = {r[0]: r for r in rows(plan, r"^M\d$")}
    for m in sorted(defined["M"]):
        if not any(t[1] == m for t in tasks) and "done" not in plan_rows[m][5 if len(plan_rows[m]) > 5 else -1].lower() and "done" not in " ".join(plan_rows[m]).lower():
            errs.append(f"milestone {m} has no tasks")
    for name, text in (("goals.md", goals), ("blueprint.md", bp), ("plan.md", plan)):
        for n, ln in enumerate(text.splitlines(), 1):
            if VAGUE.search(ln) and not re.search(r"\d", REF.sub("", ln)) and not ln.startswith("```"):
                errs.append(f"{name}:{n}: unquantified vague word: {ln[:70]}")
            if "TBD" in ln and not (re.search(r"20\d\d-\d\d", ln) and re.search(r"owner|reviewer|dev", ln, re.I)):
                errs.append(f"{name}:{n}: TBD without owner and date")
    for ref in set(REF.findall(goals + bp + plan + tr)):
        if ref[0] in "KRDAMQ" and re.match(r"^(KR\d\.\d|R-\d{3}|D-\d{3}|A-\d{3}|M\d|Q-\d{3}|K\d)$", ref) and ref not in all_ids:
            errs.append(f"dangling reference {ref}")
    # progress
    lines = []
    for m in sorted(defined["M"]):
        ts = [t for t in tasks if t[1] == m and t[6] != "⏸"]
        done = sum(1 for t in ts if t[6] == "✅")
        hrs = sum(float(t[5]) for t in ts if t[5] not in ("—", "") and t[6] != "✅")
        history = not ts and "done" in " ".join(plan_rows[m]).lower()
        lines.append(f"| {m} | {'history (done, no tracked tasks)' if history else f'{done}/{len(ts)}'} | {100 if history else (round(100 * done / len(ts)) if ts else 0)}% | {hrs:g} h open |")
    block = "| M | done/total (parked excluded) | % | open dev hours |\n|---|---|---|---|\n" + "\n".join(lines)
    new = re.sub(r"(<!-- progress:start -->\n).*?(\n<!-- progress:end -->)", lambda mo: mo.group(1) + block + mo.group(2), tr, flags=re.S)
    if new != tr:
        if check_only:
            errs.append("tracker.md progress block is stale: run python3 scripts/check_os_files.py")
        else:
            open(os.path.join(ROOT, "tracker.md"), "w", encoding="utf-8").write(new)
    errs += log_errors(os.path.join(ROOT, "LOG.md"))
    for e in errs:
        print("FAIL", e)
    print("OK" if not errs else f"{len(errs)} problem(s)", "| tasks", len(tasks), "| KR", len(defined["KR"]), "| R", len(defined["R"]), "| D", len(defined["D"]))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
