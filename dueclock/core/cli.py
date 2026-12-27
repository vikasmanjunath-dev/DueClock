"""Command line: create customers and run the core API.

    python -m dueclock.core.cli create-tenant "Precision Metal Works" --data-dir ./data
    python -m dueclock.core.cli list-tenants --data-dir ./data
    python -m dueclock.core.cli serve --data-dir ./data --port 8100
"""
import argparse
import os
import sys
from typing import Optional

from .store import ControlPlane


def _copy_to_clipboard(text: str) -> bool:
    import subprocess
    for cmd in (["pbcopy"], ["clip"], ["wl-copy"], ["xclip", "-selection", "clipboard"]):
        try:
            subprocess.run(cmd, input=text.encode(), check=True, timeout=5)
            return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False


def _deliver_key(label: str, key: str, copy: bool) -> None:
    if copy and _copy_to_clipboard(key):
        print(f"{label}: copied to the clipboard (not shown). Paste it into a password manager now; it cannot be displayed again.")
    else:
        if copy:
            print("could not reach the clipboard; showing the key instead", file=sys.stderr)
        print(f"{label} (shown once, store it safely): {key}")


def _explain_db_error(e: Exception) -> str:
    text = " ".join(str(e).split())
    hints = (("no password supplied", "no password. In this terminal run:  read -s PGPASSWORD; export PGPASSWORD   then try again"),
             ("password authentication failed", "wrong password (or wrong user). Check the user in Supabase's Connect screen; reset the password if unsure"),
             ("tenant or user not found", "wrong user or region. Copy the user and host exactly from Supabase's Connect screen (session pooler)"),
             ("could not translate host", "host name not found. Copy the host exactly from the Connect screen"),
             ("timeout", "timed out. Check your network; use the session pooler (port 5432), not the direct host"),
             ("must use its own schema", "the URL needs ?schema=... (a name other than public)"))
    for key, msg in hints:
        if key in text.lower():
            return msg
    return f"{type(e).__name__}: {text[:200]}"


def _need_data_dir(path: str) -> None:
    """Fail with one clear line (exit 2), not a traceback, when the data folder cannot be created or written (read-only disk, wrong path, a file in the way) (B-046)."""
    import tempfile
    try:
        os.makedirs(path, exist_ok=True)
        with tempfile.TemporaryFile(dir=path):
            pass
    except OSError as e:
        print(f"error: the data folder {path!r} cannot be used ({e.strerror or e}). Point --data-dir or DUECLOCK_DATA_DIR at a folder this program may write to.", file=sys.stderr)
        sys.exit(2)


def serve_limits(env=None) -> dict:
    """Connection limits for ``serve`` so one slow or abusive client cannot hold the process: short keep-alive, a cap on open connections (0 = no cap) and a cap on header size."""
    from .envcfg import number
    env = os.environ if env is None else env
    return {"timeout_keep_alive": number("DUECLOCK_KEEPALIVE_SECONDS", env), "limit_concurrency": number("DUECLOCK_MAX_CONNECTIONS", env) or None,
            "h11_max_incomplete_event_size": number("DUECLOCK_MAX_HEADER_BYTES", env)}


def _check_tenant_argument(command: str, name: Optional[str], tenants: list) -> None:
    """A mistyped tenant id must stop the command: during an incident "it printed a new key" has to mean the old one is dead."""
    needs_one = ("rotate-key", "contain-tenant", "list-keys", "repair-tally-payments")
    optional = ("send-reminders", "breach-report", "migrate-status", "vault-status", "rekey")
    if command not in needs_one and not (command in optional and name):
        return
    if not name:
        print(f"error: {command} needs a tenant id (see list-tenants)", file=sys.stderr)
        sys.exit(2)
    # key commands also work on a deactivated tenant; the others open its data, which needs an active one
    known = {t["id"] for t in tenants if t["active"] or command in ("rotate-key", "list-keys")}
    if name not in known:
        print("error: unknown tenant id", file=sys.stderr)
        sys.exit(2)


def main() -> None:
    p = argparse.ArgumentParser(prog="dueclock-core")
    p.add_argument("command", choices=["create-tenant", "repair-tally-payments", "list-tenants", "rotate-key", "serve", "send-reminders", "db-check", "migrate-control", "deactivate-tenant", "preflight", "create-key", "list-keys", "revoke-key", "audit-verify", "create-sandbox", "vault-keygen", "vault-status", "rekey", "migrate-status", "breach-report", "contain-tenant", "retention-run", "create-adviser", "synthetic-check", "backup-create", "pg-backup-create", "pg-backup-verify", "pg-backup-restore", "backup-verify", "backup-restore", "backup-drill"])
    p.add_argument("name", nargs="?", help="customer name (create-tenant) or tenant id (rotate-key)")
    p.add_argument("--data-dir", default=os.environ.get("DUECLOCK_DATA_DIR", "./data"))
    p.add_argument("--port", type=int, default=8100)
    p.add_argument("--host", default="127.0.0.1", help="serve: address to listen on (0.0.0.0 inside a container)")
    p.add_argument("--label", default="", help="create-key: what the key is for, e.g. 'Tally PC at the factory'")
    p.add_argument("--scope", default="connector", help="create-key: connector (sync only), read (GET only) or full")
    p.add_argument("--days", type=int, default=None, help="create-key: expire after this many days")
    p.add_argument("--anchor", default=None, help="audit-verify: SEQ:HASH saved earlier; breach-report: only events since this ISO time")
    p.add_argument("--probe", action="store_true", help="preflight: also connect to the databases")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--apply", action="store_true", help="repair-tally-payments: make the safe changes (without it, only list them)")
    p.add_argument("--copy-key", action="store_true", help="create-tenant / rotate-key: copy the new API key to the clipboard and do NOT print it (keeps it out of screenshots and scrollback)")
    p.add_argument("--control", action="store_true", help="db-check: check the control database (DUECLOCK_CONTROL_DB_URL) instead of a tenant database")
    p.add_argument("--db-url", default=os.environ.get("DUECLOCK_TENANT_DB_URL"), help="create-tenant: put this customer on its own database (postgresql://user@host/dbname); default is a SQLite file. Keep passwords out of the URL (use PGPASSWORD or a .pgpass file): the URL is stored in the control database.")
    a = p.parse_args()
    if a.command == "serve":
        _need_data_dir(a.data_dir)
        import uvicorn
        os.environ["DUECLOCK_DATA_DIR"] = a.data_dir
        trust = bool(os.environ.get("DUECLOCK_TRUST_PROXY"))
        uvicorn.run("dueclock.core.main:app", host=a.host, port=int(os.environ.get("PORT") or a.port),
                    proxy_headers=True, forwarded_allow_ips="*" if trust else None,     # "*" only when the app is reachable solely through the host's proxy
                    **serve_limits())
        return
    if a.command == "preflight":
        from .preflight import check_env, failures
        res = check_env(os.environ, probe_db=a.probe)
        for f in res:
            print(f"[{f['level'].upper():4}] {f['code']}: {f['message']}")
        sys.exit(1 if failures(res) else 0)
    if a.command == "migrate-control":
        from .store import migrate_control
        dst = os.environ.get("DUECLOCK_CONTROL_DB_URL")
        if not dst:
            p.error("set DUECLOCK_CONTROL_DB_URL to the destination control database")
        import json
        print(json.dumps(migrate_control(os.path.join(a.data_dir, "control.db"), dst), indent=2))
        return
    if a.command == "db-check":
        from .store import db_check
        url = os.environ.get("DUECLOCK_CONTROL_DB_URL") if a.control else a.db_url
        if not url:
            p.error("--db-url (or DUECLOCK_TENANT_DB_URL), or DUECLOCK_CONTROL_DB_URL with --control, required")
        import json
        try:
            res = db_check(url, control=a.control)
        except Exception as e:                                       # connection problems: one readable line, never the URL or a traceback
            print(f"cannot use this database: {_explain_db_error(e)}", file=sys.stderr)
            sys.exit(2)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["ok"] else 1)
    if a.command in ("pg-backup-create", "pg-backup-verify", "pg-backup-restore"):
        from . import pgbackup as PB
        from .backup import BackupError as _BE
        from .vault import Vault
        try:
            if not a.name:
                p.error("usage: pg-backup-create OUT.dcpg --db-url URL | pg-backup-verify FILE | pg-backup-restore FILE --db-url EMPTY_DATABASE_URL")
            vt = Vault.from_env()
            if a.command == "pg-backup-verify":
                m = PB.verify(a.name, vt)
                print(f"backup is intact: {m['frames']} frames, {m['bytes']} bytes, made {m['created_at']}")
            else:
                url = a.db_url or os.environ.get("DUECLOCK_TENANT_DB_URL") or os.environ.get("DUECLOCK_CONTROL_DB_URL")
                if not url:
                    p.error("--db-url (or DUECLOCK_TENANT_DB_URL) is required")
                if a.command == "pg-backup-create":
                    m = PB.create(url, a.name, vt)
                    print(f"backup written: {m['frames']} frames, {m['bytes']} bytes, key {m['key_id']}")
                else:
                    m = PB.restore(a.name, url, vt)
                    print(f"restored a backup made {m['created_at']}")
        except _BE as ex:
            print(f"pg backup: {ex}", file=sys.stderr)
            sys.exit(2)
        sys.exit(0)
    if a.command in ("backup-create", "backup-verify", "backup-restore", "backup-drill"):
        from . import backup as BK
        from .vault import Vault
        vt = Vault.from_env()
        try:
            if a.command == "backup-drill":
                res = BK.drill(a.data_dir, vt)
                import json as _json
                print(_json.dumps(res, indent=2))
                sys.exit(0 if res["ok"] else 1)
            if not a.name:
                p.error("usage: backup-create OUT.dcbk | backup-verify FILE | backup-restore FILE --data-dir EMPTY_FOLDER | backup-drill")
            if a.command == "backup-create":
                m = BK.create(a.data_dir, a.name, vt)
                print(f"backup written: {len(m['files'])} files, key {m['key_id']}" + (f"; NOT included (PostgreSQL, back up separately): {', '.join(m['tenants_not_included_postgresql'])}" if m["tenants_not_included_postgresql"] else ""))
            elif a.command == "backup-verify":
                m = BK.verify(a.name, vt)
                print(f"backup is intact: {len(m['files'])} files, made {m['created_at']}")
            else:
                m = BK.restore(a.name, a.data_dir, vt)
                print(f"restored {len(m['files'])} files into {a.data_dir}")
        except BK.BackupError as ex:
            print(f"backup: {ex}", file=sys.stderr)
            sys.exit(2)
        return                                   # done: opening the control database here would create a data folder as a side effect
    _need_data_dir(a.data_dir)
    cp = ControlPlane(a.data_dir)
    _check_tenant_argument(a.command, a.name, cp.list_tenants())
    if a.command == "send-reminders":
        from dataclasses import asdict
        from .messaging import sender_from_env
        from .reminders import ReminderEngine
        from .tokens import TokenSigner, load_secret
        engine = ReminderEngine(sender_from_env(), TokenSigner(load_secret(a.data_dir)), public_base_url=os.environ.get("DUECLOCK_PUBLIC_URL", "http://127.0.0.1:8100"),
                                index_message=cp.index_message)
        for t in cp.list_tenants():
            if not t["active"] or (a.name and a.name != t["id"]):
                continue
            ctx = cp.context_by_id(t["id"])
            res = engine.run(cp.store_for(ctx), dry_run=a.dry_run)
            d = asdict(res)
            print(t["name"], {k: d[k] for k in ("status", "sent", "retried", "failed", "receipts", "confirmations")}, "decisions:", len(d["decisions"]))
        return
    if a.command == "create-tenant":
        if not a.name:
            p.error("customer name required")
        try:
            tid, key = cp.create_tenant(a.name, a.db_url)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            sys.exit(2)
        print(f"tenant id: {tid}")
        _deliver_key("API key", key, a.copy_key)
    elif a.command == "rotate-key":
        _deliver_key("new API key", cp.rotate_key(a.name), a.copy_key)
    elif a.command == "repair-tally-payments":
        from . import tally_repair
        store = cp.store_for(cp.context_by_id(a.name))
        rows = tally_repair.apply(store, "operator") if a.apply else tally_repair.review(store)
        for r in rows:
            print(f"{r['invoice_number']:<24} {r['buyer'][:32]:<32} excess {r['excess_paise'] / 100:>14.2f}  {'remove' if r['action'] == 'remove' else 'owner to check (bill was re-priced)'}")
        done = sum(r["action"] == "remove" for r in rows)
        print(f"{len(rows)} bill(s) affected; {done} {'removed' if a.apply else 'can be removed safely with --apply'}, {len(rows) - done} for the owner to check")
    elif a.command == "create-key":
        try:
            kid, key = cp.create_key(a.name or "", a.label, a.scope, a.days)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            sys.exit(2)
        print(f"key id: {kid} (scope {a.scope}{', expires in %d days' % a.days if a.days else ''})")
        _deliver_key("API key", key, a.copy_key)
    elif a.command == "list-keys":
        for k in cp.list_keys(a.name or ""):
            print(f"{k['id']}  {k['scope']:<9} {k['label']:<30} created {k['created_at']}  expires {k['expires_at'] or '-'}  {'REVOKED ' + k['revoked_at'] if k['revoked_at'] else ''}")
    elif a.command == "breach-report":
        from datetime import datetime as _dt, timedelta as _td, timezone as _tz
        from . import breach
        since = (a.anchor or (_dt.now(_tz.utc) - _td(days=30)).isoformat(timespec="seconds"))
        ids = [a.name] if a.name else [t["id"] for t in cp.list_tenants() if t["active"]]
        print(breach.render([breach.tenant_section(cp, i, since) for i in ids], since))
    elif a.command == "synthetic-check":
        import httpx
        from . import synthetic
        if not a.name:
            p.error("usage: synthetic-check https://your-host")
        def _get(url):
            r = httpx.get(url, timeout=10, follow_redirects=False)
            return r.status_code, r.text
        res = synthetic.run(_get, a.name)
        for r in res:
            print(f"{'PASS' if r['ok'] else 'FAIL'}  {r['check']} ({r['ms']} ms){'  ' + r['error'] if r['error'] else ''}")
        raise SystemExit(0 if all(r["ok"] for r in res) else 1)
    elif a.command == "create-adviser":
        import getpass
        if not a.name or not a.label:
            p.error("usage: create-adviser EMAIL --label 'Full name' (the password is asked for, never given on the command line)")
        pw = getpass.getpass("Password for the adviser: ")
        if pw != getpass.getpass("Repeat it: "):
            p.error("the two passwords differ")
        try:
            cp.create_adviser(a.name, a.label, pw)
        except ValueError as ex:
            p.error(str(ex))
        print(f"adviser created: {a.name.strip().lower()} (an owner gives them access under Team > Advisers)")
    elif a.command == "contain-tenant":
        if not a.name:
            p.error("tenant id required")
        res = cp.contain_tenant(a.name)
        cp.store_for(cp.context_by_id(a.name)).audit("system", "incident.contain", f"users_disabled={res['users_disabled']}")
        for ep in cp.store_for(cp.context_by_id(a.name)).list_webhook_endpoints():
            cp.store_for(cp.context_by_id(a.name)).delete_webhook_endpoint(ep["id"])
        print(f"contained: extra keys revoked, {res['users_disabled']} users disabled, webhook endpoints removed")
        _deliver_key("new company API key", res["new_key"], a.copy_key)
    elif a.command == "retention-run":
        from .privacy import run_retention
        for t in cp.list_tenants():
            if t["active"]:
                print(t["id"], run_retention(cp.store_for(cp.context_by_id(t["id"]))))
    elif a.command == "migrate-status":
        import json as _j
        from . import migrations
        for t in ([cp.context_by_id(a.name)] if a.name else [cp.context_by_id(x["id"]) for x in cp.list_tenants() if x["active"]]):
            st = cp.store_for(t)
            print(t.tenant_id, _j.dumps(migrations.status(st.db)))
    elif a.command == "vault-keygen":
        from .vault import generate_key
        print("Add as the FIRST entry of DUECLOCK_MASTER_KEYS (keep older keys after it until `rekey` has run for every tenant):")
        _deliver_key("master key", generate_key(a.name or "k" + __import__("datetime").date.today().strftime("%Y%m")), a.copy_key)
    elif a.command in ("vault-status", "rekey"):
        import json as _j
        targets = [a.name] if a.name else [t["id"] for t in cp.list_tenants() if t["active"]]
        for tid in targets:
            ctx = cp.context_by_id(tid)
            if ctx is None:
                print("error: unknown tenant id", file=sys.stderr)
                sys.exit(2)
            st = cp.store_for(ctx)
            try:
                result = st.vault_status() if a.command == "vault-status" else st.rekey()
            except ValueError as e:                                  # e.g. no master key configured
                print(f"error: {e}", file=sys.stderr)
                sys.exit(2)
            print(tid, _j.dumps(result))
    elif a.command == "create-sandbox":
        from datetime import date as _d
        from .sandbox import seed
        db_url = a.db_url or os.environ.get("DUECLOCK_TENANT_DB_URL")
        tid, key = cp.create_tenant("Sandbox: " + (a.name or "integration"), db_url)
        info = seed(cp.store_for(cp.context_by_id(tid)), _d.today())
        print(f"sandbox tenant id: {tid} ({info['invoices']} fictional invoices; reminders never send)")
        _deliver_key("sandbox API key", key, a.copy_key)
    elif a.command == "audit-verify":
        from .auditchain import parse_anchor
        ctx = cp.context_by_id(a.name or "")
        if not ctx:
            print("error: unknown tenant id", file=sys.stderr)
            sys.exit(2)
        res = cp.store_for(ctx).audit_verify(parse_anchor(a.anchor) if a.anchor else None)
        print(f"audit log: {'OK' if res['ok'] else 'BROKEN'} | {res['entries']} chained entries, {res['legacy']} older entries without hashes")
        if res["head"]:
            print(f"anchor to save elsewhere: {res['head']['seq']}:{res['head']['hash']}")
        if not res["ok"]:
            print("problem:", res["problem"], file=sys.stderr)
            sys.exit(1)
    elif a.command == "revoke-key":
        print("revoked" if cp.revoke_key(a.name or "") else "no such active key")
    elif a.command == "deactivate-tenant":
        if not a.name:
            p.error("tenant id required")
        if not any(t["id"] == a.name for t in cp.list_tenants()):
            print("no such tenant id", file=sys.stderr)
            sys.exit(1)
        cp.deactivate(a.name)
        print(f"tenant {a.name} deactivated: its API key no longer works (its data is kept)")
    else:
        for t in cp.list_tenants():
            print(t["id"], t["name"], "active" if t["active"] else "inactive", t["created_at"])


if __name__ == "__main__":
    main()
