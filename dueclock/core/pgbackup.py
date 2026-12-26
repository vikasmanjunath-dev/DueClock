"""Encrypted PostgreSQL backups that stream (F-050): ``pg_dump`` output is cut into 1 MiB frames, each sealed with the vault's AES-256-GCM key, so memory stays flat however big
the database is (the SQLite archive in backup.py holds everything in memory and does not cover PostgreSQL customers). A trailer frame records the frame count and a SHA-256 of
the whole dump, so truncation, reordering and tampering are all detected; without the master key the file is unreadable, and nothing is written when no key is configured.

    create(url, out_path, vault)            pg_dump --format=custom of the database (or only the shared schema in the URL's ?schema=)
    verify(path, vault)                     decrypt every frame, check the trailer
    restore(path, target_url, vault)        decrypt to a temporary file, check it, pg_restore into an EMPTY target (refuses anything that already holds tables)

Needs the PostgreSQL client tools (pg_dump, pg_restore) on PATH. Keep the master key somewhere other than with the backup.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .backup import BackupError
from .store import split_schema_param
from .vault import Vault

MAGIC = b"DCPG1\n"
FRAME = 1024 * 1024
_LEN = struct.Struct(">I")


def _tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise BackupError(f"{name} was not found: install the PostgreSQL client tools")
    return path


def _write_frame(f, kind: str, payload: bytes, vault: Vault, idx: int) -> None:
    token = vault.encrypt("backup", f"pg:{kind}:{idx}", payload).encode()          # the frame number is bound into the key context: frames cannot be moved or repeated
    f.write(_LEN.pack(len(token)) + token)


def create(url: str, out_path: str, vault: Vault, now: Optional[datetime] = None) -> Dict[str, Any]:
    if not vault.enabled:
        raise BackupError("no master key is configured (DUECLOCK_MASTER_KEYS): a backup is never written unencrypted")
    dsn, schema = split_schema_param(url)
    cmd = [_tool("pg_dump"), "--format=custom", "--no-owner", "--no-privileges", "--dbname", dsn] + (["--schema", schema] if schema else [])
    now = now or datetime.now(timezone.utc)
    tmp = out_path + ".part"
    sha, total, n = hashlib.sha256(), 0, 0
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with open(tmp, "wb") as f:
            f.write(MAGIC)
            while True:
                chunk = proc.stdout.read(FRAME)
                if not chunk:
                    break
                sha.update(chunk)
                total += len(chunk)
                _write_frame(f, "d", chunk, vault, n)
                n += 1
            err = proc.stderr.read().decode("utf-8", "ignore")[:300]
            if proc.wait() != 0 or n == 0:
                raise BackupError("pg_dump failed: " + (err or "no output"))
            meta = {"format": 1, "created_at": now.isoformat(timespec="seconds"), "frames": n, "bytes": total, "sha256": sha.hexdigest(), "schema": schema, "key_id": vault.current}
            _write_frame(f, "t", json.dumps(meta).encode(), vault, n)
        os.replace(tmp, out_path)                                                   # never leave a half-written backup under the real name
        os.chmod(out_path, 0o600)
        return meta
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _frames(path: str, vault: Vault):
    """Yield ('d', bytes) for each dump frame, then ('t', meta). Raises BackupError on anything wrong, including a missing trailer (truncated file)."""
    with open(path, "rb") as f:
        if f.read(len(MAGIC)) != MAGIC:
            raise BackupError("not a DueClock PostgreSQL backup")
        idx, seen_trailer = 0, False
        while True:
            head = f.read(_LEN.size)
            if not head:
                break
            if seen_trailer or len(head) != _LEN.size:
                raise BackupError("the file has extra or cut-off data")
            (size,) = _LEN.unpack(head)
            token = f.read(size)
            if len(token) != size:
                raise BackupError("the file was cut short")
            for kind in ("d", "t"):
                try:
                    data = vault.decrypt("backup", f"pg:{kind}:{idx}", token.decode(), as_bytes=True)
                except Exception:                                                  # noqa: BLE001 - wrong key, tampering, reordering
                    continue
                if kind == "t":
                    seen_trailer = True
                    yield "t", json.loads(data)
                else:
                    yield "d", data
                    idx += 1
                break
            else:
                raise BackupError("cannot decrypt: wrong master key, or the file was changed")
        if not seen_trailer:
            raise BackupError("the file was cut short (no trailer)")


def _check(path: str, vault: Vault, sink=None) -> Dict[str, Any]:
    sha, total, n, meta = hashlib.sha256(), 0, 0, None
    for kind, data in _frames(path, vault):
        if kind == "d":
            sha.update(data)
            total += len(data)
            n += 1
            if sink is not None:
                sink.write(data)
        else:
            meta = data
    if meta is None or meta["frames"] != n or meta["bytes"] != total or meta["sha256"] != sha.hexdigest():
        raise BackupError("the backup does not match its trailer")
    return meta


def verify(path: str, vault: Vault) -> Dict[str, Any]:
    return _check(path, vault)


_BLOCK = re.compile(r"^pg_restore: error:", re.M)


def _blocks(stderr: str) -> list:
    starts = [m.start() for m in _BLOCK.finditer(stderr)]
    return [stderr[a:b].strip() for a, b in zip(starts, starts[1:] + [len(stderr)])]


def real_errors(stderr: str, schema: Optional[str] = None) -> list:
    """Errors from pg_restore that matter. A dump made by NEWER client tools than the server can start with settings the server does not know (e.g. `SET transaction_timeout = 0` from
    PostgreSQL 17 tools restored into a 16 server); those lines are harmless and ignored, as is "already exists" for the deployment's own ``schema`` (a host may hand out an empty database
    with it made already; restore has checked that it holds no tables). Every other error is real."""
    return [b for b in _blocks(stderr) if not ("unrecognized configuration parameter" in b and "Command was: SET " in b)
            and not (schema and f'schema "{schema}" already exists' in b)]


def benign_only(stderr: str, schema: Optional[str] = None) -> bool:
    return bool(_blocks(stderr)) and not real_errors(stderr, schema)


def restore(path: str, target_url: str, vault: Vault) -> Dict[str, Any]:
    """pg_restore into an empty database (or empty schema). Refuses a target that already holds tables: restoring over live data is a decision for a person."""
    from .store import Database
    dsn, schema = split_schema_param(target_url)
    probe = Database(dsn)                       # without ?schema: looking at the target must not create anything in it
    held = probe.one("SELECT COUNT(*) AS n FROM information_schema.tables WHERE table_schema = %s" % ("'" + schema + "'" if schema else "current_schema()"))
    if held and int(held["n"]) > 0:
        raise BackupError("the target already holds tables: restore into an empty database")
    probe.close_idle()
    with tempfile.TemporaryDirectory() as d:
        dump = os.path.join(d, "dump")
        with open(dump, "wb") as f:
            meta = _check(path, vault, sink=f)
        r = subprocess.run([_tool("pg_restore"), "--no-owner", "--no-privileges", "--dbname", dsn, dump], capture_output=True)
        err = r.stderr.decode("utf-8", "ignore")
        bad = real_errors(err, schema)
        if bad or (r.returncode != 0 and "error" in err.lower() and not benign_only(err, schema)):
            raise BackupError("pg_restore failed (drop the target and retry): " + (bad[0] if bad else err)[:300])
    return meta
