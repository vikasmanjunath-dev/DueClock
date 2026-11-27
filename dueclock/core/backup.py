"""Encrypted backups and a disaster-recovery drill (F-050).

``create`` writes one file holding the control database, every SQLite customer database (copied with SQLite's online backup, so it is consistent while the
server runs) and the token secret, sealed with the vault's AES-256-GCM key; without the master key the file is unreadable, and a backup is refused when no
key is configured. ``verify`` decrypts and checks every file's hash; ``restore`` writes into an empty folder; ``drill`` does create, restore and a check of the
restored data end to end, which is what proves a backup is usable. Customers on PostgreSQL are NOT in the archive (the manifest lists them): back those up with
the database host's own tools or ``pg_dump``, and keep that dump encrypted too. Keep the master key somewhere other than with the backup.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sqlite3
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .vault import Vault, VaultError

MAGIC = b"DCBK1\n"
_NAME = re.compile(r"^(control\.db|token_secret|tenants/[0-9a-f]{8,32}\.db)$")


class BackupError(Exception):
    pass


def _sqlite_copy(src: str, dst: str) -> None:
    s = sqlite3.connect(src)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)                                                   # consistent snapshot even while the server writes
    finally:
        d.close()
        s.close()


def create(data_dir: str, out_path: str, vault: Vault, now: Optional[datetime] = None) -> Dict[str, Any]:
    if not vault.enabled:
        raise BackupError("no master key is configured (DUECLOCK_MASTER_KEYS): a backup is never written unencrypted")
    now = now or datetime.now(timezone.utc)
    files: Dict[str, bytes] = {}
    with tempfile.TemporaryDirectory() as tmp:
        cdb = os.path.join(data_dir, "control.db")
        if os.path.exists(cdb):
            _sqlite_copy(cdb, os.path.join(tmp, "c.db"))
            files["control.db"] = open(os.path.join(tmp, "c.db"), "rb").read()
        tdir = os.path.join(data_dir, "tenants")
        for n in sorted(os.listdir(tdir)) if os.path.isdir(tdir) else []:
            if n.endswith(".db"):
                _sqlite_copy(os.path.join(tdir, n), os.path.join(tmp, "t.db"))
                files["tenants/" + n] = open(os.path.join(tmp, "t.db"), "rb").read()
    sec = os.path.join(data_dir, "token_secret")
    if os.path.exists(sec):
        files["token_secret"] = open(sec, "rb").read()
    external = []
    if os.path.exists(cdb):
        c = sqlite3.connect(cdb)
        try:
            external = [r[0] for r in c.execute("SELECT id FROM tenants WHERE db_url NOT LIKE 'sqlite:%'")]
        except sqlite3.Error:
            external = []
        finally:
            c.close()
    manifest = {"format": 1, "created_at": now.isoformat(timespec="seconds"), "files": {n: {"sha256": hashlib.sha256(b).hexdigest(), "size": len(b)} for n, b in files.items()},
                "key_id": vault.current, "tenants_not_included_postgresql": external}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for n, b in [("manifest.json", json.dumps(manifest, indent=1).encode())] + list(files.items()):
            ti = tarfile.TarInfo(n)
            ti.size, ti.mtime, ti.mode = len(b), int(now.timestamp()), 0o600
            tar.addfile(ti, io.BytesIO(b))
    token = vault.encrypt("backup", "archive", buf.getvalue())
    tmp_out = out_path + ".part"
    with open(tmp_out, "wb") as f:
        f.write(MAGIC + token.encode())
    os.replace(tmp_out, out_path)                                     # never leave a half-written backup under the real name
    os.chmod(out_path, 0o600)
    return manifest


def _open(path: str, vault: Vault) -> Dict[str, bytes]:
    raw = open(path, "rb").read()
    if not raw.startswith(MAGIC):
        raise BackupError("not a DueClock backup")
    try:
        plain = vault.decrypt("backup", "archive", raw[len(MAGIC):].decode(), as_bytes=True)
    except (VaultError, ValueError, Exception) as e:               # noqa: BLE001 - wrong key, tampering and truncation all end here
        raise BackupError("cannot decrypt: wrong master key, or the file was changed or cut short") from e
    out: Dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(plain), mode="r:gz") as tar:
        for m in tar.getmembers():
            if not m.isfile() or not (m.name == "manifest.json" or _NAME.match(m.name)):
                raise BackupError(f"unexpected entry in the archive: {m.name[:40]}")
            out[m.name] = tar.extractfile(m).read()
    if "manifest.json" not in out:
        raise BackupError("the archive has no manifest")
    man = json.loads(out["manifest.json"])
    for n, meta in man["files"].items():
        if n not in out or hashlib.sha256(out[n]).hexdigest() != meta["sha256"] or len(out[n]) != meta["size"]:
            raise BackupError(f"{n} does not match the manifest")
    if set(out) - set(man["files"]) - {"manifest.json"}:
        raise BackupError("the archive holds files the manifest does not list")
    return out


def verify(path: str, vault: Vault) -> Dict[str, Any]:
    out = _open(path, vault)
    return json.loads(out["manifest.json"])


def restore(path: str, target_dir: str, vault: Vault) -> Dict[str, Any]:
    """Unpack into an empty (or new) folder. Refuses a folder that already holds data: restoring over a live system is a decision for a person."""
    if os.path.isdir(target_dir) and os.listdir(target_dir):
        raise BackupError("the target folder is not empty")
    out = _open(path, vault)
    man = json.loads(out["manifest.json"])
    for n in man["files"]:
        dest = os.path.join(target_dir, n)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(out[n])
        os.chmod(dest, 0o600)
    return man


def drill(data_dir: str, vault: Vault, archive: Optional[str] = None) -> Dict[str, Any]:
    """Back up, restore into a scratch folder and prove the restored data works: every customer opens, its audit chain verifies and its invoice count matches the source."""
    from .store import ControlPlane
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        arc, target = os.path.join(tmp, "drill.dcbk"), os.path.join(tmp, "restored")
        if archive:                                                   # rehearse an existing backup: the live data has moved on since, so it may hold MORE invoices, never fewer
            arc = archive
            man = verify(arc, vault)
        else:
            man = create(data_dir, arc, vault)
        restore(arc, target, vault)
        src, dst = ControlPlane(data_dir), ControlPlane(target)
        checks, ok = [], True
        for t in src.list_tenants():
            if t["id"] in man["tenants_not_included_postgresql"]:
                continue
            a = src.store_for(src.context_by_id(t["id"]))
            b = dst.store_for(dst.context_by_id(t["id"]))
            n1 = a.db.one("SELECT COUNT(*) AS n FROM invoices WHERE tenant_id = ?", (t["id"],))["n"]
            n2 = b.db.one("SELECT COUNT(*) AS n FROM invoices WHERE tenant_id = ?", (t["id"],))["n"]
            chain = b.audit_verify()
            good = (n2 <= n1 if archive else n1 == n2) and bool(chain.get("ok"))
            ok = ok and good
            checks.append({"tenant": t["id"], "invoices_source": n1, "invoices_restored": n2, "audit_chain_ok": bool(chain.get("ok")), "ok": good})
        return {"ok": ok, "tenants_checked": len(checks), "checks": checks, "files": len(man["files"]), "seconds": round(time.monotonic() - t0, 2), "not_included_postgresql": man["tenants_not_included_postgresql"]}


# ---- scheduled backups (the scheduler calls run_scheduled on every pass; it acts only when the newest backup is older than the interval)
_FILE = re.compile(r"^dueclock-(\d{8}T\d{6}Z)\.dcbk$")


def _list(folder: str) -> list:
    return sorted(n for n in os.listdir(folder) if _FILE.match(n)) if os.path.isdir(folder) else []


def run_scheduled(data_dir: str, folder: str, vault: Vault, every_s: int = 86400, keep: int = 7, copy_to: Optional[str] = None, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Write a new backup when the newest one is older than ``every_s``, verify it by decrypting it again, optionally copy it to a second folder (a mounted
    network or removable drive), and keep only the newest ``keep`` in each folder. Returns ``{"ran": False}`` when nothing was due."""
    now = now or datetime.now(timezone.utc)
    names = _list(folder)
    if names:
        last = datetime.strptime(_FILE.match(names[-1]).group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        if (now - last).total_seconds() < every_s:
            return {"ran": False, "last": names[-1]}
    os.makedirs(folder, exist_ok=True)
    name = f"dueclock-{now.strftime('%Y%m%dT%H%M%SZ')}.dcbk"
    path = os.path.join(folder, name)
    man = create(data_dir, path, vault, now)
    verify(path, vault)                                               # a backup that cannot be read back is worse than none: fail loudly now
    out: Dict[str, Any] = {"ran": True, "file": name, "files": len(man["files"]), "bytes": os.path.getsize(path), "copied": False, "pruned": 0}
    if copy_to:
        import shutil
        os.makedirs(copy_to, exist_ok=True)
        tmp = os.path.join(copy_to, name + ".part")
        shutil.copyfile(path, tmp)
        os.chmod(tmp, 0o600)
        os.replace(tmp, os.path.join(copy_to, name))
        out["copied"] = True
    for d in {folder, copy_to} - {None}:
        old = _list(d)[:-max(1, keep)]
        for n in old:
            os.remove(os.path.join(d, n))
        out["pruned"] += len(old)
    return out
