"""Operational SQLite backup and restore for the user database.

V2.0.2 hardens the original helper in four places:

* every backup is a SQLite online-backup snapshot and has a sidecar manifest
  containing its size, SHA-256, schema and creation time;
* restore verifies the manifest, the file hash and the SQLite integrity check
  before it touches the target;
* the pre-restore safety copy is itself an online snapshot with integrity and
  manifest verification, not a raw file copy;
* restore is staged in the target directory, replaces the target atomically,
  re-opens it, and rolls back to the verified safety copy if the post-check
  fails.  WAL/SHM files are checkpointed and removed only after the target is
  quiescent.

The public API does not pretend that a filesystem replacement is safe while
another process is writing.  Restore therefore takes an OS-level exclusive
lock keyed by the absolute database path; normal sessions and backups take a
shared lock.  The desktop API additionally supplies an in-process write gate.

The manifest uses SHA-256 and an unsigned JSON document.  It detects accidental
corruption and a manifest/database mismatch, but it is not a signature and
cannot prove where a backup came from.  An attacker able to rewrite both the
database and its manifest can produce a pair that passes these checks.
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import uuid
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, ContextManager

from app.db_lock import DatabaseLockTimeout, database_file_lock
from app.version import APP_VERSION

SQLITE_HEADER = b"SQLite format 3\x00"
DEFAULT_BACKUP_PREFIX = "hephaestus"
BACKUP_DIR_ENV = "HEPHAESTUS_BACKUP_DIR"
BACKUP_FORMAT = "hephaestus-sqlite-backup"
BACKUP_FORMAT_VERSION = 1
SUPPORTED_SCHEMA_VERSION = 1
MANIFEST_SUFFIX = ".manifest.json"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class BackupError(RuntimeError):
    """A backup/restore failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class RestoreError(BackupError):
    """A restore failure that also reports whether rollback succeeded."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        rolled_back: bool = False,
        safety_backup: str | None = None,
    ) -> None:
        super().__init__(code, message)
        self.rolled_back = rolled_back
        self.safety_backup = safety_backup


@dataclass(frozen=True)
class DatabaseInfo:
    path: str
    size: int
    sha256: str
    integrity: str
    tables: tuple[str, ...]
    note_count: int | None
    mode: str
    schema_version: int | None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BackupResult:
    source: str
    destination: str
    manifest: str
    safety_backup: str | None
    size: int
    sha256: str
    integrity: str
    mode: str
    schema_version: int | None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RestoreResult:
    source: str
    destination: str
    manifest: str
    safety_backup: str | None
    safety_verified: bool
    size: int
    sha256: str
    integrity: str
    mode: str
    schema_version: int | None
    rolled_back: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def utc_now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _quote_uri_path(path: Path) -> str:
    # SQLite URI filenames require percent-encoding for '?' and '#'.  Keeping
    # ':' and '/' readable preserves Windows drive paths.
    from urllib.parse import quote

    return quote(path.resolve().as_posix(), safe="/:")


def _connect(
    path: str | Path, *, readonly: bool = True, timeout: float = 5.0
) -> sqlite3.Connection:
    resolved = Path(path).expanduser().resolve()
    if readonly:
        return sqlite3.connect(
            f"file:{_quote_uri_path(resolved)}?mode=ro",
            uri=True,
            timeout=timeout,
        )
    return sqlite3.connect(str(resolved), timeout=timeout)


def _is_sqlite_header(path: Path) -> bool:
    try:
        with open(path, "rb") as handle:
            return handle.read(len(SQLITE_HEADER)) == SQLITE_HEADER
    except OSError:
        return False


def _integrity(conn: sqlite3.Connection) -> str:
    rows = conn.execute("PRAGMA integrity_check").fetchall()
    text = "; ".join(str(row[0]) for row in rows if row)
    return text or "unknown"


def _table_names(conn: sqlite3.Connection) -> tuple[str, ...]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return tuple(str(row[0]) for row in rows)


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    try:
        return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")}
    except sqlite3.Error:
        return set()


def _count_notes(conn: sqlite3.Connection, tables: tuple[str, ...]) -> int | None:
    for table in ("notes", "v2_notes"):
        if table in tables:
            try:
                row = conn.execute(f"SELECT count(*) FROM {table}").fetchone()
                return int(row[0]) if row else 0
            except sqlite3.DatabaseError:
                return None
    return None


LEGACY_SCHEMA: dict[str, frozenset[str]] = {
    "notes": frozenset(
        {
            "id",
            "title",
            "content",
            "category",
            "is_favorite",
            "created_at",
            "updated_at",
        }
    ),
    "frontend_state": frozenset({"id", "payload", "updated_at"}),
}

# The current physical V2 schema. A backup that only contains v2_notes(id,title)
# is not a usable V2 database; accepting it would make restore appear successful
# while the first real query fails. Additive future columns are accepted because
# this set is a lower bound, but a missing current table/column is rejected.
V2_SCHEMA: dict[str, frozenset[str]] = {
    "v2_notes": frozenset(
        {
            "id",
            "title",
            "content_html",
            "content_text",
            "category",
            "is_favorite",
            "favorited_at",
            "is_trashed",
            "trashed_at",
            "created_at",
            "updated_at",
            "revision",
            "extra_json",
        }
    ),
    "v2_tags": frozenset({"id", "name", "color", "created_at", "updated_at"}),
    "v2_note_tags": frozenset({"note_id", "tag_id"}),
    "v2_attachments": frozenset(
        {
            "id",
            "original_name",
            "mime",
            "size",
            "sha256",
            "kind",
            "stored_name",
            "created_at",
        }
    ),
    "v2_note_attachments": frozenset({"note_id", "attachment_id"}),
    "v2_settings": frozenset({"key", "value_json", "updated_at"}),
    "v2_ai_providers": frozenset(
        {
            "id",
            "kind",
            "label",
            "base_url",
            "model",
            "key_ref",
            "created_at",
            "updated_at",
            "extra_json",
        }
    ),
    "v2_conversations": frozenset(
        {
            "id",
            "title",
            "provider_id",
            "model",
            "created_at",
            "updated_at",
            "archived_at",
            "revision",
            "extra_json",
        }
    ),
    "v2_messages": frozenset(
        {
            "id",
            "conversation_id",
            "role",
            "content",
            "status",
            "sequence",
            "client_id",
            "error_code",
            "created_at",
            "updated_at",
            "revision",
        }
    ),
    "v2_schema_migrations": frozenset({"version", "applied_at", "checksum"}),
    "v2_import_meta": frozenset({"key", "value"}),
}


def _require_schema(
    conn: sqlite3.Connection, tables: tuple[str, ...], required: dict[str, frozenset[str]], label: str
) -> None:
    missing_tables = sorted(set(required) - set(tables))
    if missing_tables:
        raise BackupError(
            "unsupported_schema",
            f"{label}备份缺少表: {', '.join(missing_tables)}，与当前应用结构不兼容。",
        )
    for table, required_columns in required.items():
        columns = _table_columns(conn, table)
        missing = sorted(required_columns - columns)
        if missing:
            raise BackupError(
                "unsupported_schema",
                f"{label}备份的 {table} 表缺少字段: {', '.join(missing)}，与当前应用不兼容。",
            )


def _schema_info(
    conn: sqlite3.Connection, tables: tuple[str, ...]
) -> tuple[str, int | None]:
    legacy = "notes" in tables
    v2 = "v2_notes" in tables
    if not legacy and not v2:
        raise BackupError(
            "unsupported_schema",
            "备份中没有 notes 或 v2_notes 表，无法确认它是 Hephaestus 数据库。",
        )
    if legacy:
        _require_schema(conn, tables, LEGACY_SCHEMA, "旧版")
    if v2:
        _require_schema(conn, tables, V2_SCHEMA, "V2")
        try:
            foreign_keys = conn.execute("PRAGMA foreign_key_check").fetchall()
        except sqlite3.Error as exc:
            raise BackupError("unsupported_schema", "无法检查备份的 V2 外键。") from exc
        if foreign_keys:
            raise BackupError(
                "unsupported_schema", "备份的 V2 外键引用不完整，与当前应用不兼容。"
            )
        row = conn.execute("SELECT max(version) FROM v2_schema_migrations").fetchone()
        version = 1
        if row and row[0] is not None:
            try:
                version = int(row[0])
            except (TypeError, ValueError) as exc:
                raise BackupError(
                    "unsupported_schema", "无法读取备份的 V2 schema 版本。"
                ) from exc
        if version > SUPPORTED_SCHEMA_VERSION:
            raise BackupError(
                "unsupported_schema",
                f"备份 schema 版本 {version} 高于当前应用支持的版本 {SUPPORTED_SCHEMA_VERSION}。",
            )
        return ("mixed" if legacy else "v2"), version
    return "legacy", 1


def inspect_database(
    path: str | Path, *, require_app_schema: bool = False
) -> DatabaseInfo:
    """Verify that *path* is a readable SQLite database and return metadata."""
    target = Path(path)
    if not target.is_file():
        raise BackupError("database_missing", f"数据库不存在: {target.name}")
    if target.is_symlink():
        raise BackupError("unsafe_path", "拒绝操作符号链接数据库。")
    if not _is_sqlite_header(target):
        raise BackupError("corrupt_database", f"不是有效的 SQLite 数据库: {target.name}")
    try:
        conn = _connect(target, readonly=True)
    except sqlite3.Error as exc:
        raise BackupError("database_unreadable", "无法只读打开数据库。") from exc
    try:
        integrity = _integrity(conn)
        if integrity != "ok":
            raise BackupError("corrupt_database", f"数据库完整性检查失败: {integrity}")
        tables = _table_names(conn)
        try:
            mode, schema_version = _schema_info(conn, tables)
        except BackupError:
            if require_app_schema:
                raise
            mode, schema_version = "generic", None
        return DatabaseInfo(
            path=str(target),
            size=target.stat().st_size,
            sha256=sha256_file(target),
            integrity=integrity,
            tables=tables,
            note_count=_count_notes(conn, tables),
            mode=mode,
            schema_version=schema_version,
        )
    except BackupError:
        raise
    except sqlite3.Error as exc:
        raise BackupError("corrupt_database", "数据库读取失败。") from exc
    finally:
        conn.close()


def default_backup_dir(database_path: str | Path) -> Path:
    override = os.environ.get(BACKUP_DIR_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    return Path(database_path).expanduser().resolve().parent / "backups"


def _unique_path(directory: Path, prefix: str, *, suffix: str = ".db") -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    candidate = directory / f"{prefix}-{stamp}{suffix}"
    index = 1
    while candidate.exists() or candidate.with_name(candidate.name + ".partial").exists():
        candidate = directory / f"{prefix}-{stamp}-{index}{suffix}"
        index += 1
    return candidate


def _copy_database(source: Path, destination: Path) -> None:
    """Create a consistent snapshot with SQLite's online backup API."""
    source_conn = _connect(source, readonly=True)
    dest_conn = sqlite3.connect(str(destination), timeout=5.0)
    try:
        source_conn.backup(dest_conn)
        dest_conn.commit()
    finally:
        dest_conn.close()
        source_conn.close()


def _copy_file(source: Path, destination: Path) -> None:
    shutil.copy2(source, destination)


def _replace_file(source: Path, destination: Path) -> None:
    os.replace(source, destination)


def _fsync(path: Path) -> None:
    with open(path, "rb+") as handle:
        os.fsync(handle.fileno())


def _cleanup(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass


def _remove_strict(path: Path) -> None:
    if not path.exists():
        return
    try:
        path.unlink()
    except OSError as exc:
        raise BackupError("database_locked", f"无法清理 WAL/SHM 文件: {path.name}") from exc


def _os_error_code(exc: OSError) -> str:
    if exc.errno == errno.ENOSPC:
        return "disk_full"
    if isinstance(exc, PermissionError):
        return "database_locked"
    return "backup_failed"


def _sqlite_error_code(exc: sqlite3.Error, default: str = "backup_failed") -> str:
    text = str(exc).lower()
    if "locked" in text or "busy" in text:
        return "database_locked"
    if "not a database" in text or "malformed" in text or "corrupt" in text:
        return "corrupt_database"
    return default


def _manifest_path(backup: Path) -> Path:
    return backup.with_name(backup.name + MANIFEST_SUFFIX)


def _manifest_payload(info: DatabaseInfo, backup: Path) -> dict[str, Any]:
    return {
        "format": BACKUP_FORMAT,
        "format_version": BACKUP_FORMAT_VERSION,
        "app_version": APP_VERSION,
        "created_at": utc_now_iso(),
        "database": {
            "filename": backup.name,
            "size": info.size,
            "sha256": info.sha256,
            "integrity": info.integrity,
        },
        "schema": {
            "mode": info.mode,
            "version": info.schema_version,
            "tables": list(info.tables),
            "note_count": info.note_count,
        },
    }


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".partial")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        _replace_file(tmp, path)
    finally:
        _cleanup(tmp)


def _write_manifest(path: Path, info: DatabaseInfo) -> None:
    _write_json_atomic(_manifest_path(path), _manifest_payload(info, path))


def _read_manifest(backup: Path) -> tuple[DatabaseInfo, dict[str, Any]]:
    manifest_path = _manifest_path(backup)
    if backup.is_symlink() or manifest_path.is_symlink():
        raise BackupError("unsafe_path", "拒绝操作符号链接备份。")
    if not manifest_path.is_file():
        raise BackupError(
            "manifest_missing",
            "备份缺少 manifest，无法确认完整性和兼容性；请使用本版本重新创建备份。",
        )
    try:
        with open(manifest_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BackupError("manifest_invalid", "备份 manifest 无法读取或不是有效 JSON。") from exc
    if not isinstance(payload, dict):
        raise BackupError("manifest_invalid", "备份 manifest 格式不正确。")
    if payload.get("format") != BACKUP_FORMAT:
        raise BackupError("manifest_invalid", "备份 manifest 类型不受支持。")
    if payload.get("format_version") != BACKUP_FORMAT_VERSION:
        raise BackupError("unsupported_backup", "备份格式版本高于当前应用支持的版本。")
    database = payload.get("database")
    schema = payload.get("schema")
    if not isinstance(database, dict) or not isinstance(schema, dict):
        raise BackupError("manifest_invalid", "备份 manifest 缺少必要字段。")
    if database.get("filename") != backup.name:
        raise BackupError("manifest_invalid", "备份 manifest 与文件名不一致。")
    expected_size = database.get("size")
    expected_sha = database.get("sha256")
    if not isinstance(expected_size, int) or expected_size < 0:
        raise BackupError("manifest_invalid", "备份 manifest 的大小无效。")
    if not isinstance(expected_sha, str) or not _SHA256_RE.match(expected_sha.lower()):
        raise BackupError("manifest_invalid", "备份 manifest 的 SHA256 无效。")
    try:
        actual_size = backup.stat().st_size
    except OSError as exc:
        raise BackupError("database_missing", "备份文件不存在。") from exc
    if actual_size != expected_size:
        raise BackupError("backup_size_mismatch", "备份文件大小与 manifest 不一致。")
    actual_sha = sha256_file(backup)
    if actual_sha.lower() != expected_sha.lower():
        raise BackupError("backup_checksum_mismatch", "备份文件 SHA256 与 manifest 不一致。")
    info = inspect_database(backup, require_app_schema=True)
    if schema.get("mode") != info.mode or schema.get("version") != info.schema_version:
        raise BackupError("backup_schema_mismatch", "备份 schema 与 manifest 不一致。")
    if schema.get("tables") != list(info.tables):
        raise BackupError("backup_schema_mismatch", "备份表结构与 manifest 不一致。")
    manifest_count = schema.get("note_count")
    if manifest_count is not None and manifest_count != info.note_count:
        raise BackupError("backup_schema_mismatch", "备份笔记数量与 manifest 不一致。")
    return info, payload


def verify_backup(path: str | Path) -> DatabaseInfo:
    """Verify a backup and its sidecar manifest without touching the target."""
    backup = Path(path).expanduser()
    if not backup.is_file():
        raise BackupError("database_missing", "备份文件不存在。")
    backup = backup.resolve()
    info, _ = _read_manifest(backup)
    return info


def create_backup(
    source: str | Path,
    backup_dir: str | Path | None = None,
    *,
    prefix: str = DEFAULT_BACKUP_PREFIX,
) -> BackupResult:
    """Create a verified, manifest-backed online snapshot of *source*.

    A shared cross-process lock is held for the whole snapshot.  A restore in
    another process therefore cannot replace the file while SQLite is copying
    pages out of it.
    """
    source_path = Path(source).expanduser()
    try:
        with database_file_lock(source_path, shared=True):
            return _create_backup_unlocked(source_path, backup_dir, prefix=prefix)
    except DatabaseLockTimeout as exc:
        raise BackupError("database_locked", str(exc)) from exc


def _create_backup_unlocked(
    source: str | Path,
    backup_dir: str | Path | None = None,
    *,
    prefix: str = DEFAULT_BACKUP_PREFIX,
) -> BackupResult:
    source_path = Path(source).expanduser()
    if not source_path.is_file():
        raise BackupError("database_missing", "源数据库不存在。")
    if source_path.is_symlink():
        raise BackupError("unsafe_path", "拒绝备份符号链接数据库。")
    source_path = source_path.resolve()
    inspect_database(source_path, require_app_schema=True)
    directory = (
        Path(backup_dir).expanduser()
        if backup_dir is not None
        else default_backup_dir(source_path)
    )
    if directory.is_symlink():
        raise BackupError("unsafe_path", "拒绝使用符号链接作为备份目录。")
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError(_os_error_code(exc), "无法创建备份目录。") from exc
    if not directory.is_dir():
        raise BackupError("unsafe_path", "备份路径不是目录。")

    final = _unique_path(directory, prefix)
    manifest = _manifest_path(final)
    partial = final.with_name(final.name + ".partial")
    published = False
    try:
        _copy_database(source_path, partial)
        _fsync(partial)
        info = inspect_database(partial, require_app_schema=True)
        manifest_payload = _manifest_payload(info, final)
        _write_json_atomic(manifest.with_name(manifest.name + ".partial"), manifest_payload)
        _replace_file(partial, final)
        published = True
        _write_json_atomic(manifest, manifest_payload)
        verified = verify_backup(final)
        return BackupResult(
            source=str(source_path),
            destination=str(final),
            manifest=str(manifest),
            safety_backup=None,
            size=verified.size,
            sha256=verified.sha256,
            integrity=verified.integrity,
            mode=verified.mode,
            schema_version=verified.schema_version,
        )
    except BackupError:
        if published:
            _cleanup(final)
            _cleanup(manifest)
        raise
    except OSError as exc:
        if published:
            _cleanup(final)
            _cleanup(manifest)
        raise BackupError(_os_error_code(exc), "备份失败。") from exc
    except sqlite3.Error as exc:
        if published:
            _cleanup(final)
            _cleanup(manifest)
        raise BackupError(_sqlite_error_code(exc), "备份失败。") from exc
    finally:
        _cleanup(partial)
        _cleanup(manifest.with_name(manifest.name + ".partial"))


def _sidecar_paths(target: Path) -> tuple[Path, Path]:
    return (
        target.with_name(target.name + "-wal"),
        target.with_name(target.name + "-shm"),
    )


def _copy_sidecars(source: Path, destination: Path) -> None:
    for source_sidecar, destination_sidecar in zip(
        _sidecar_paths(source), _sidecar_paths(destination)
    ):
        if source_sidecar.exists():
            _copy_file(source_sidecar, destination_sidecar)


def _remove_sidecars(target: Path) -> None:
    for sidecar in _sidecar_paths(target):
        _remove_strict(sidecar)


def _checkpoint_target(target: Path) -> None:
    """Checkpoint WAL while no restore is touching the file, then remove it."""
    conn = _connect(target, readonly=False, timeout=2.0)
    try:
        conn.execute("PRAGMA busy_timeout=2000")
        row = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if row and int(row[0]) != 0:
            raise BackupError(
                "database_locked",
                "目标数据库仍有活动连接，无法安全合并 WAL；请关闭应用后重试。",
            )
    except sqlite3.Error as exc:
        raise BackupError(_sqlite_error_code(exc), "无法安全合并目标数据库的 WAL。") from exc
    finally:
        conn.close()
    wal, _ = _sidecar_paths(target)
    if wal.exists() and wal.stat().st_size > 0:
        raise BackupError(
            "database_locked",
            "目标数据库的 WAL 仍有未合并页面；请关闭应用后重试。",
        )
    _remove_sidecars(target)


def _create_safety_copy(target: Path, directory: Path) -> tuple[Path | None, bool]:
    """Snapshot the target; return (path, is_verified_snapshot).

    A corrupt original cannot be opened by SQLite.  In that recovery case a raw
    copy (plus any WAL/SHM sidecars) is kept for forensics, but it is explicitly
    not treated as a rollback source.
    """
    if not target.exists():
        return None, False
    try:
        inspect_database(target, require_app_schema=True)
        valid = True
    except BackupError:
        valid = False
    destination = _unique_path(directory, "pre-restore" if valid else "pre-restore-corrupt")
    if valid:
        try:
            _copy_database(target, destination)
            _fsync(destination)
            info = inspect_database(destination, require_app_schema=True)
            _write_manifest(destination, info)
        except Exception:
            # Keep the snapshot itself if the manifest could not be written:
            # it may be the only remaining copy of the user's data.
            _cleanup(_manifest_path(destination))
            raise
        return destination, True
    try:
        _copy_file(target, destination)
        _copy_sidecars(target, destination)
        _fsync(destination)
    except Exception:
        _cleanup(destination)
        raise
    return destination, False


def _restore_from_database(source: Path, target: Path) -> DatabaseInfo:
    stage = target.with_name(f".{target.name}.restore-{uuid.uuid4().hex}.tmp")
    try:
        _copy_database(source, stage)
        _fsync(stage)
        staged_info = inspect_database(stage, require_app_schema=True)
        _replace_file(stage, target)
        _fsync(target)
        return inspect_database(target, require_app_schema=True)
    finally:
        _cleanup(stage)


def _rollback(safety: Path, target: Path) -> None:
    _remove_sidecars(target)
    info = _restore_from_database(safety, target)
    if info.integrity != "ok":
        raise BackupError("rollback_failed", "回滚后的数据库完整性检查失败。")


def restore_backup(
    backup: str | Path,
    target: str | Path,
    *,
    safety_backup: bool = True,
    backup_dir: str | Path | None = None,
    guard: ContextManager[Any] | None = None,
) -> RestoreResult:
    """Restore *backup* into *target* under an exclusive cross-process lock.

    *guard*, when supplied, is entered before the file lock so the process-wide
    gate always precedes the cross-process lock.  The desktop API holds its
    write gate outside this call and passes no guard; the CLI has no in-process
    gate but still gets the cross-process lock.  Both orders are consistent, so
    a reader waiting on the file lock cannot deadlock a writer waiting on the
    gate.
    """
    target_path = Path(target).expanduser()
    guard_context = guard if guard is not None else nullcontext()
    try:
        with guard_context:
            with database_file_lock(target_path, exclusive=True):
                return _restore_backup_unlocked(
                    backup,
                    target_path,
                    safety_backup=safety_backup,
                    backup_dir=backup_dir,
                    guard=None,
                )
    except DatabaseLockTimeout as exc:
        raise BackupError("database_locked", str(exc)) from exc


def _restore_backup_unlocked(
    backup: str | Path,
    target: str | Path,
    *,
    safety_backup: bool = True,
    backup_dir: str | Path | None = None,
    guard: ContextManager[Any] | None = None,
) -> RestoreResult:
    backup_path = Path(backup).expanduser()
    if not backup_path.is_file():
        raise BackupError("database_missing", "备份文件不存在。")
    if backup_path.is_symlink():
        raise BackupError("unsafe_path", "拒绝恢复符号链接备份。")
    backup_path = backup_path.resolve()
    target_path = Path(target).expanduser()
    if target_path.is_symlink():
        raise BackupError("unsafe_path", "拒绝覆盖符号链接目标。")
    target_path = target_path.resolve()
    if target_path == backup_path:
        raise BackupError("unsafe_path", "备份文件不能作为恢复目标。")
    if target_path.exists() and not target_path.is_file():
        raise BackupError("unsafe_path", "恢复目标不是普通文件。")
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError(_os_error_code(exc), "无法创建目标目录。") from exc

    verify_backup(backup_path)  # preflight: manifest + hash + integrity + schema

    safety_path: Path | None = None
    safety_verified = False
    safety_directory = (
        Path(backup_dir).expanduser()
        if backup_dir is not None
        else default_backup_dir(target_path)
    )
    try:
        safety_directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError(_os_error_code(exc), "无法创建安全副本目录。") from exc
    stage = target_path.with_name(f".{target_path.name}.restore-{uuid.uuid4().hex}.tmp")
    replaced = False
    guard_context = guard if guard is not None else nullcontext()
    try:
        # Keep the caller's exclusive guard for the whole operation, including
        # rollback.  Releasing it between a failed post-check and rollback would
        # let another request open the half-restored file.
        with guard_context:
            try:
                _copy_database(backup_path, stage)
                _fsync(stage)
                inspect_database(stage, require_app_schema=True)
                if safety_backup and target_path.exists():
                    safety_path, safety_verified = _create_safety_copy(
                        target_path, safety_directory
                    )
                if target_path.exists():
                    if safety_verified or safety_path is None:
                        _checkpoint_target(target_path)
                    else:
                        # Original is corrupt: preserve sidecars in the safety
                        # copy, then remove them only after that copy exists.
                        _copy_sidecars(target_path, safety_path)
                        _remove_sidecars(target_path)
                else:
                    # A stale -wal/-shm must never attach itself to a new file.
                    _remove_sidecars(target_path)
                _replace_file(stage, target_path)
                replaced = True
                _fsync(target_path)
                final_info = inspect_database(target_path, require_app_schema=True)
                if final_info.integrity != "ok":
                    raise BackupError("corrupt_database", "恢复后完整性检查失败。")
                return RestoreResult(
                    source=str(backup_path),
                    destination=str(target_path),
                    manifest=str(_manifest_path(backup_path)),
                    safety_backup=str(safety_path) if safety_path else None,
                    safety_verified=safety_verified,
                    size=final_info.size,
                    sha256=final_info.sha256,
                    integrity=final_info.integrity,
                    mode=final_info.mode,
                    schema_version=final_info.schema_version,
                    rolled_back=False,
                )
            except RestoreError:
                raise
            except BackupError as exc:
                if replaced:
                    _handle_post_replace_failure(
                        exc, target_path, safety_path, safety_verified
                    )
                raise
            except OSError as exc:
                if replaced:
                    _handle_post_replace_failure(
                        BackupError(_os_error_code(exc), "恢复后校验失败。"),
                        target_path,
                        safety_path,
                        safety_verified,
                    )
                raise BackupError(_os_error_code(exc), "恢复失败；原数据库未被替换。") from exc
            except sqlite3.Error as exc:
                if replaced:
                    _handle_post_replace_failure(
                        BackupError(_sqlite_error_code(exc), "恢复后校验失败。"),
                        target_path,
                        safety_path,
                        safety_verified,
                    )
                raise BackupError(_sqlite_error_code(exc), "恢复失败；原数据库未被替换。") from exc
    finally:
        _cleanup(stage)

def _handle_post_replace_failure(
    original: BackupError,
    target: Path,
    safety: Path | None,
    safety_verified: bool,
) -> RestoreResult:
    if safety_verified and safety is not None:
        try:
            _rollback(safety, target)
        except Exception as rollback_exc:
            raise RestoreError(
                "restore_rollback_failed",
                "恢复后校验失败，自动回滚也失败；已保留安全副本，请关闭应用后手工处理。",
                rolled_back=False,
                safety_backup=str(safety),
            ) from rollback_exc
        raise RestoreError(
            "restore_verification_failed",
            "恢复后校验失败，已自动回滚到恢复前数据库。",
            rolled_back=True,
            safety_backup=str(safety),
        ) from original
    raise RestoreError(
        "restore_verification_failed",
        "恢复后校验失败，且没有可用的已验证安全副本；已保留故障文件，请手工处理。",
        rolled_back=False,
        safety_backup=str(safety) if safety else None,
    ) from original


def list_backups(backup_dir: str | Path) -> list[Path]:
    directory = Path(backup_dir)
    if not directory.is_dir():
        return []
    return sorted(
        (item for item in directory.glob("*.db") if item.is_file() and not item.is_symlink()),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )


def list_backup_entries(backup_dir: str | Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for path in list_backups(backup_dir):
        item: dict[str, Any] = {
            "name": path.name,
            "size": path.stat().st_size,
            "modified_at": datetime.fromtimestamp(
                path.stat().st_mtime, tz=timezone.utc
            ).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "valid": False,
            "error": None,
            "sha256": None,
            "created_at": None,
            "mode": None,
            "schema_version": None,
        }
        try:
            info = verify_backup(path)
            manifest = _manifest_path(path)
            with open(manifest, "r", encoding="utf-8") as handle:
                meta = json.load(handle)
            item.update(
                valid=True,
                sha256=info.sha256,
                created_at=meta.get("created_at"),
                mode=info.mode,
                schema_version=info.schema_version,
            )
        except BackupError as exc:
            item["error"] = exc.code
        except (OSError, ValueError):
            item["error"] = "manifest_invalid"
        entries.append(item)
    return entries


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Hephaestus SQLite backup and restore")
    sub = parser.add_subparsers(dest="command", required=True)
    backup = sub.add_parser("backup", help="create a verified backup")
    backup.add_argument("--db", required=True)
    backup.add_argument("--dir", default=None)
    verify = sub.add_parser("verify", help="verify a backup and manifest")
    verify.add_argument("path")
    restore = sub.add_parser("restore", help="restore a backup (close the app first)")
    restore.add_argument("--backup", required=True)
    restore.add_argument("--db", required=True)
    restore.add_argument("--dir", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "backup":
            result = create_backup(args.db, args.dir)
        elif args.command == "verify":
            result = verify_backup(args.path)
        else:
            result = restore_backup(args.backup, args.db, backup_dir=args.dir)
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
        return 0
    except RestoreError as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "code": exc.code,
                    "message": exc.message,
                    "rolled_back": exc.rolled_back,
                    "safety_backup": exc.safety_backup,
                },
                ensure_ascii=False,
            )
        )
        return 2
    except BackupError as exc:
        print(
            json.dumps(
                {"ok": False, "code": exc.code, "message": exc.message},
                ensure_ascii=False,
            )
        )
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
