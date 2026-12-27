"""Regenerates the parts of docs/ that come straight from the code, so they cannot drift:
docs/API_Reference.md (routes, methods, summaries, request fields), docs/Data_Model.md (tables and columns), docs/CLI_and_Config.md (commands, env vars).
Run:  python scripts/make_docs.py"""
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DOCS = os.path.join(ROOT, "docs")


def api_reference():
    from dueclock.core.api import create_core_app
    app = create_core_app(tempfile.mkdtemp())
    spec = app.openapi()
    out = ["# API reference", "", "Generated from the running application by `scripts/make_docs.py`. Authentication: header `X-API-Key` (a tenant key; see `Security.md` for scopes). "
           "`connector` keys reach only `/v1/connector/*`; `read` keys may only GET.", ""]
    groups = {"Public and health": [], "Connector": [], "Invoices and buyers": [], "Evidence, adjustments, certificates": [], "Reconciliation": [], "Reminders and WhatsApp": [], "Other": []}

    def group(p):
        if p in ("/", "/v1/health", "/v1/ready") or p.startswith(("/p/", "/exposure-scan", "/privacy", "/v1/scan")):
            return "Public and health"
        if p.startswith("/v1/connector"):
            return "Connector"
        if any(x in p for x in ("/evidence", "/adjustments", "/certificate", "/settlement", "/audit", "/impact")):
            return "Evidence, adjustments, certificates"
        if any(x in p for x in ("/invoices", "/buyers", "/supplier", "/syncs")):
            return "Invoices and buyers"
        if any(x in p for x in ("reconcil", "payments", "credits", "bank")):
            return "Reconciliation"
        if any(x in p for x in ("reminder", "webhook", "cron")):
            return "Reminders and WhatsApp"
        return "Other"

    for path, ops in sorted(spec["paths"].items()):
        for method, op in ops.items():
            fields = ""
            body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
            ref = body.get("$ref", "").split("/")[-1]
            if ref and ref in spec.get("components", {}).get("schemas", {}):
                props = spec["components"]["schemas"][ref].get("properties", {})
                req = set(spec["components"]["schemas"][ref].get("required", []))
                fields = ", ".join(f"`{k}`{'*' if k in req else ''}" for k in props)
            params = ", ".join(f"`{p['name']}`" for p in op.get("parameters", []) if p.get("in") == "query")
            summ = (op.get("description") or op.get("summary") or "").strip().split("\n")[0]
            groups[group(path)].append(f"| `{method.upper()}` | `{path}` | {summ} | {fields or '-'} | {params or '-'} |")
    for g, rows in groups.items():
        if rows:
            out += [f"## {g}", "", "| Method | Path | What | Body fields (* required) | Query |", "|---|---|---|---|---|", *rows, ""]
    owner = sorted({(m, r.path) for r in app.routes if getattr(r, "path", "").startswith("/app") for m in getattr(r, "methods", [])})
    out += ["## Owner screen (browser, cookie session + CSRF; not for integrations)", "", "| Method | Path |", "|---|---|", *[f"| `{m}` | `{p}` |" for m, p in owner if m != "HEAD"], ""]
    import json as _json
    open(os.path.join(DOCS, "openapi.json"), "w", encoding="utf-8").write(_json.dumps(spec, indent=1, sort_keys=True))
    import fastapi as _fa
    open(os.path.join(DOCS, "openapi.version"), "w", encoding="utf-8").write(_fa.__version__ + "\n")        # the schema text varies with the FastAPI release that produced it
    open(os.path.join(DOCS, "API_Reference.md"), "w", encoding="utf-8").write("\n".join(out))
    return len(spec["paths"])


def data_model():
    from dueclock.core import store
    out = ["# Data model", "", "Generated from `dueclock/core/store.py`. Money is stored as integer paise. Every tenant table carries `tenant_id` and every query filters on it "
           "(tests compare identical data across tenants). On PostgreSQL the tables sit in a non-public schema with row-level security enabled and no access for `anon`/`authenticated`.", ""]

    def tables(stmts, title):
        out.append(f"## {title}")
        out.append("")
        for st in stmts:
            m = re.match(r"\s*CREATE TABLE IF NOT EXISTS (\w+) \((.*)\)\s*$", st, re.S)
            if not m:
                continue
            cols = [c.strip() for c in re.split(r",\s*(?![^()]*\))", m.group(2)) if c.strip()]
            names = [c.split()[0] for c in cols if c.split()[0].upper() not in ("UNIQUE", "PRIMARY", "FOREIGN", "CONSTRAINT")]
            extras = [c for c in cols if c.split()[0].upper() in ("UNIQUE", "PRIMARY")]
            out.append(f"### `{m.group(1)}`")
            out.append(", ".join(f"`{n}`" for n in names) + ("  \nConstraints: " + "; ".join(f"`{e}`" for e in extras) if extras else ""))
            out.append("")
        return out

    tables(store.TENANT_SCHEMA, "Customer database (one per tenant, or one shared schema)")
    mig = {}
    for t, c, d in store.MIGRATIONS:
        mig.setdefault(t, []).append(f"`{c}`")
    out += ["### Columns added by migrations", ""] + [f"- `{t}`: " + ", ".join(cs) for t, cs in mig.items()] + [""]
    tables(store.CONTROL_SCHEMA, "Control database (API keys, tenant list, scans)")
    open(os.path.join(DOCS, "Data_Model.md"), "w", encoding="utf-8").write("\n".join(out))
    return len(store.TENANT_SCHEMA) + len(store.CONTROL_SCHEMA)


def cli_and_config():
    envs = {}
    for d, dirs, fs in sorted(os.walk(os.path.join(ROOT, "dueclock"))):
        dirs.sort()                                                  # directory listing order differs between file systems (macOS vs Linux): the "defined in" file must not
        for f in sorted(fs):
            if f.endswith(".py"):
                for ln, line in enumerate(open(os.path.join(d, f), encoding="utf-8"), 1):
                    for m in re.finditer(r"DUECLOCK_[A-Z_]+|CRON_SECRET|\bPGPASSWORD\b", line):
                        envs.setdefault(m.group(0), os.path.relpath(os.path.join(d, f), ROOT))
    cli_src = open(os.path.join(ROOT, "dueclock", "core", "cli.py"), encoding="utf-8").read()
    cmds = re.search(r'choices=\[(.*?)\]\)', cli_src, re.S).group(1)
    cmds = [c.strip().strip('"') for c in cmds.split(",")]
    out = ["# Command line and configuration", "", "Generated by `scripts/make_docs.py`; descriptions of each variable are in `Operations_Runbook.md`.", "",
           "## Server commands (`python -m dueclock.core.cli <command>`)", "", ", ".join(f"`{c}`" for c in cmds), "",
           "Other modules with a command line: `python -m dueclock.core.review_pack` (build, check, rulings), `rate_feed` (check, export, confirm, verify), `language_review` (status, sheet, sign), "
           "`certificate` (verify), `evidence` (verify), `python -m dueclock.connector` (setup, probe, diagnose, doctor, status, version, run-once, serve, tally-check, tally-fixture, install-task, remove-task, import-export), "
           "`python scripts/scan_secrets.py`, `scripts/mutate_clock.py`, `scripts/make_docs.py`, `scripts/make_roadmap_tracker.py`.", "",
           "## Environment variables found in the code", "", "| Variable | First seen in |", "|---|---|"]
    out += [f"| `{k}` | `{v}` |" for k, v in sorted(envs.items())]
    from dueclock.core.envcfg import NUMERIC
    out += ["", "## Numeric settings", "", "A value that is not a number, or is below the minimum, is ignored with a warning and the default is used.", "", "| Variable | Default | Minimum |", "|---|---|---|"]
    out += [f"| `{k}` | {default} | {minimum} |" for k, (_, minimum, default) in sorted(NUMERIC.items())]
    open(os.path.join(DOCS, "CLI_and_Config.md"), "w", encoding="utf-8").write("\n".join(out) + "\n")
    return len(envs), len(cmds)


if __name__ == "__main__":
    os.makedirs(DOCS, exist_ok=True)
    from dueclock.core import metrics as _metrics, rule_index, webhooks
    open(os.path.join(DOCS, "Webhook_Events.md"), "w", encoding="utf-8").write(webhooks.catalogue_markdown())
    open(os.path.join(os.path.dirname(DOCS), "deploy", "alerts.yml"), "w", encoding="utf-8").write(_metrics.alert_rules_yaml())
    open(os.path.join(DOCS, "Rules_Index.md"), "w", encoding="utf-8").write(rule_index.markdown())
    print("API paths:", api_reference(), "| schema statements:", data_model(), "| env vars, commands:", cli_and_config())
