"""Operational SQLite database and attachment backup/restore.

V2.0.2 hardens the original helper and adds attachment coverage:

* every backup is a SQLite online-backup snapshot plus the attachment files
  referenced by v2_attachments, with a sidecar manifest containing its size,
  SHA-256, schema and creation time;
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
from app.v2.attachment_store import (
    AttachmentPathError,
    attachment_path,
    default_attachment_root,
    ensure_attachment_root,
    normalize_stored_name,
)
from app.version import APP_VERSION

SQLITE_HEADER = b"SQLite format 3\x00"
DEFAULT_BACKUP_PREFIX = "hephaestus"
BACKUP_DIR_ENV = "HEPHAESTUS_BACKUP_DIR"
BACKUP_FORMAT = "hephaestus-sqlite-backup"
BACKUP_FORMAT_VERSION = 1
SUPPORTED_SCHEMA_VERSION = 1
MANIFEST_SUFFIX = ".manifest.json"
ATTACHMENTS_SUFFIX = ".attachments"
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
        attachment_safety: str | None = None,
    ) -> None:
        super().__init__(code, message)
        self.rolled_back = rolled_back
        self.safety_backup = safety_backup
        self.attachment_safety = attachment_safety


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
    attachments_included: bool = False
    attachment_count: int = 0
    attachment_size: int = 0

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
    attachments_included: bool = False
    attachment_count: int = 0
    attachment_size: int = 0
    attachment_safety: str | None = None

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
    while (
        candidate.exists()
        or candidate.with_name(candidate.name + ".partial").exists()
        or candidate.with_name(candidate.name + MANIFEST_SUFFIX).exists()
        or candidate.with_name(candidate.name + MANIFEST_SUFFIX + ".partial").exists()
        or candidate.with_name(candidate.name + ATTACHMENTS_SUFFIX).exists()
        or candidate.with_name(candidate.name + ATTACHMENTS_SUFFIX + ".partial").exists()
    ):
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


def _attachments_path(backup: Path) -> Path:
    return backup.with_name(backup.name + ATTACHMENTS_SUFFIX)


def _cleanup_dir(path: Path) -> None:
    try:
        if path.is_symlink() or path.is_file():
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path)
    except OSError:
        pass


def _is_nonnegative_int(value: object) -> bool:
    return type(value) is int and value >= 0


def _attachment_records(
    conn: sqlite3.Connection,
    tables: tuple[str, ...],
    attachment_root: Path,
    *,
    check_files: bool = True,
) -> list[dict[str, Any]]:
    """Read attachment metadata from a database snapshot and verify its files.

    The snapshot is authoritative: a concurrent write to the live database
    cannot add a row that is missing from the backup.  Any missing, unreadable,
    oversized or checksum-mismatched file aborts the backup rather than
    producing a backup that silently omits attachments.
    """
    if "v2_attachments" not in tables:
        return []
    try:
        rows = conn.execute(
            "SELECT id, original_name, mime, size, sha256, stored_name "
            "FROM v2_attachments ORDER BY id"
        ).fetchall()
    except sqlite3.Error as exc:
        raise BackupError(
            "attachment_metadata_invalid", "无法读取备份中的附件清单。"
        ) from exc
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        attachment_id = str(row[0] or "").strip()
        if not attachment_id:
            raise BackupError("attachment_metadata_invalid", "附件记录缺少 ID。")
        try:
            stored_name = normalize_stored_name(row[5])
        except AttachmentPathError as exc:
            raise BackupError(
                "attachment_path_invalid",
                f"附件 {attachment_id} 的存储路径不安全，已拒绝备份。",
            ) from exc
        size = row[3]
        sha256 = str(row[4] or "").lower()
        if not _is_nonnegative_int(size):
            raise BackupError(
                "attachment_metadata_invalid", f"附件 {attachment_id} 的大小无效。"
            )
        if not _SHA256_RE.match(sha256):
            raise BackupError(
                "attachment_metadata_invalid", f"附件 {attachment_id} 的 SHA256 无效。"
            )
        key = os.path.normcase(stored_name)
        if key in seen:
            raise BackupError(
                "attachment_metadata_invalid",
                f"附件 {attachment_id} 与其他记录使用了相同的存储路径。",
            )
        seen.add(key)
        try:
            path = attachment_path(attachment_root, stored_name)
        except AttachmentPathError as exc:
            raise BackupError(
                "attachment_path_invalid",
                f"附件 {attachment_id} 的路径越界，已拒绝备份。",
            ) from exc
        if check_files:
            if not path.is_file() or path.is_symlink():
                raise BackupError(
                    "attachment_missing",
                    f"附件文件缺失：{stored_name}。请先恢复该文件或从笔记中移除附件记录。",
                )
            try:
                actual_size = path.stat().st_size
                actual_sha = sha256_file(path)
            except OSError as exc:
                raise BackupError(
                    "attachment_unreadable", f"附件文件无法读取：{stored_name}。"
                ) from exc
            if actual_size != size:
                raise BackupError(
                    "attachment_size_mismatch",
                    f"附件大小与数据库记录不一致：{stored_name}。",
                )
            if actual_sha != sha256:
                raise BackupError(
                    "attachment_checksum_mismatch",
                    f"附件 SHA256 与数据库记录不一致：{stored_name}。",
                )
        records.append(
            {
                "id": attachment_id,
                "path": stored_name,
                "size": size,
                "sha256": sha256,
                "name": str(row[1] or ""),
                "mime": str(row[2] or ""),
            }
        )
    return records


def _copy_attachments(
    files: list[dict[str, Any]], source_root: Path, destination_root: Path
) -> int:
    """Copy the listed files into a new attachment root and re-verify them."""
    try:
        ensure_attachment_root(destination_root)
    except AttachmentPathError as exc:
        raise BackupError(
            "attachment_path_invalid", "无法创建安全的备份附件目录。"
        ) from exc
    total = 0
    for item in files:
        stored_name = str(item["path"])
        try:
            source = attachment_path(source_root, stored_name)
            destination = attachment_path(destination_root, stored_name)
        except AttachmentPathError as exc:
            raise BackupError(
                "attachment_path_invalid", f"附件路径不安全：{stored_name}。"
            ) from exc
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            _copy_file(source, destination)
            _fsync(destination)
            copied_size = destination.stat().st_size
            copied_sha = sha256_file(destination)
        except OSError as exc:
            raise BackupError(
                "attachment_unreadable", f"附件复制失败：{stored_name}。"
            ) from exc
        if copied_size != item["size"]:
            raise BackupError(
                "attachment_size_mismatch", f"附件复制后大小不符：{stored_name}。"
            )
        if copied_sha != item["sha256"]:
            raise BackupError(
                "attachment_checksum_mismatch", f"附件复制后 SHA256 不符：{stored_name}。"
            )
        total += copied_size
    return total


def _attachment_manifest(backup: Path, files: list[dict[str, Any]]) -> dict[str, Any]:
    sidecar = _attachments_path(backup)
    return {
        "included": True,
        "directory": sidecar.name,
        "count": len(files),
        "size": sum(int(item["size"]) for item in files),
        "files": files,
    }


def _empty_attachments() -> dict[str, Any]:
    return {"included": False, "directory": None, "count": 0, "size": 0, "files": []}


def _read_attachment_manifest(
    backup: Path, payload: dict[str, Any]
) -> dict[str, Any]:
    """Validate the manifest attachment section and every listed file."""
    section = payload.get("attachments")
    if section is None:
        # Only genuinely older DB-only backups have no sidecar. A missing
        # section must not silently discard an existing attachment bundle.
        sidecar = _attachments_path(backup)
        if sidecar.exists() or sidecar.is_symlink():
            raise BackupError("manifest_invalid", "备份 manifest 缺少附件清单，但附件目录仍然存在。")
        return _empty_attachments()
    if not isinstance(section, dict):
        raise BackupError("manifest_invalid", "备份 manifest 的附件清单格式不正确。")
    if section.get("included") is not True:
        raise BackupError(
            "manifest_invalid",
            "备份 manifest 的附件段未启用，且不是旧版缺少附件段的格式。",
        )
    sidecar = _attachments_path(backup)
    if section.get("directory") != sidecar.name:
        raise BackupError("manifest_invalid", "备份 manifest 的附件目录不一致。")
    if sidecar.is_symlink():
        raise BackupError("unsafe_path", "拒绝操作符号链接附件目录。")
    if not sidecar.is_dir():
        raise BackupError("attachment_missing", "备份缺少附件目录。")
    count = section.get("count")
    total_size = section.get("size")
    files = section.get("files")
    if not _is_nonnegative_int(count) or not _is_nonnegative_int(total_size):
        raise BackupError("manifest_invalid", "备份 manifest 的附件数量或大小无效。")
    if not isinstance(files, list) or len(files) != count:
        raise BackupError("manifest_invalid", "备份 manifest 的附件条目数量不一致。")
    normalized_files: list[dict[str, Any]] = []
    seen: set[str] = set()
    seen_ids: set[str] = set()
    actual_total = 0
    for raw in files:
        if not isinstance(raw, dict):
            raise BackupError("manifest_invalid", "备份 manifest 的附件条目格式不正确。")
        raw_id = raw.get("id")
        attachment_id = raw_id
        if (not isinstance(attachment_id, str) or not attachment_id
                or attachment_id.strip() != attachment_id or len(attachment_id) > 64):
            raise BackupError("manifest_invalid", "备份 manifest 的附件 ID 为空。")
        if attachment_id in seen_ids:
            raise BackupError("manifest_invalid", "备份 manifest 的附件 ID 重复。")
        seen_ids.add(attachment_id)
        try:
            raw_path = raw.get("path")
            stored_name = normalize_stored_name(raw_path)
        except AttachmentPathError as exc:
            raise BackupError(
                "attachment_path_invalid", f"备份中的附件路径不安全：{attachment_id}。"
            ) from exc
        if raw_path != stored_name:
            raise BackupError("attachment_path_invalid", "备份中的附件路径不是规范形式。")
        size = raw.get("size")
        raw_sha = raw.get("sha256")
        if not isinstance(raw_sha, str) or (
            "name" in raw and not isinstance(raw.get("name"), str)
        ) or ("mime" in raw and not isinstance(raw.get("mime"), str)):
            raise BackupError("manifest_invalid", f"备份中的附件元数据无效：{attachment_id}。")
        sha256 = raw_sha.lower()
        if not _is_nonnegative_int(size) or not _SHA256_RE.match(sha256):
            raise BackupError(
                "manifest_invalid", f"备份中的附件元数据无效：{attachment_id}。"
            )
        key = os.path.normcase(stored_name)
        if key in seen:
            raise BackupError(
                "manifest_invalid", f"备份中的附件路径重复：{stored_name}。"
            )
        seen.add(key)
        try:
            path = attachment_path(sidecar, stored_name)
        except AttachmentPathError as exc:
            raise BackupError(
                "attachment_path_invalid", f"备份中的附件路径越界：{stored_name}。"
            ) from exc
        if not path.is_file() or path.is_symlink():
            raise BackupError(
                "attachment_missing", f"备份中的附件文件缺失：{stored_name}。"
            )
        try:
            actual_size = path.stat().st_size
            actual_sha = sha256_file(path)
        except OSError as exc:
            raise BackupError(
                "attachment_unreadable", f"备份中的附件无法读取：{stored_name}。"
            ) from exc
        if actual_size != size:
            raise BackupError(
                "attachment_size_mismatch", f"备份中的附件大小不符：{stored_name}。"
            )
        if actual_sha != sha256:
            raise BackupError(
                "attachment_checksum_mismatch", f"备份中的附件 SHA256 不符：{stored_name}。"
            )
        normalized_files.append(
            {
                "id": attachment_id,
                "path": stored_name,
                "size": size,
                "sha256": sha256,
                "name": str(raw.get("name") or ""),
                "mime": str(raw.get("mime") or ""),
            }
        )
        actual_total += actual_size
    if actual_total != total_size:
        raise BackupError("manifest_invalid", "备份 manifest 的附件总大小不一致。")
    _verify_exact_attachment_tree(sidecar, normalized_files)
    return {
        "included": True,
        "directory": sidecar.name,
        "count": count,
        "size": total_size,
        "files": normalized_files,
    }


def _verify_exact_attachment_tree(sidecar: Path, files: list[dict[str, Any]]) -> None:
    """Require the payload directory to be exactly the declared file tree."""
    if sidecar.is_symlink() or sidecar.is_junction() or not sidecar.is_dir():
        raise BackupError("attachment_path_invalid", "备份附件目录不能是链接或普通文件。")
    expected_files = {os.path.normcase(item["path"]): item["path"] for item in files}
    expected_dirs: set[str] = set()
    for item in files:
        parts = item["path"].split("/")[:-1]
        for index in range(1, len(parts) + 1):
            expected_dirs.add(os.path.normcase("/".join(parts[:index])))
    observed: set[str] = set()
    def visit(directory: Path, prefix: str) -> None:
        try:
            with os.scandir(directory) as iterator:
                entries = list(iterator)
        except OSError as exc:
            raise BackupError("attachment_unreadable", "备份附件目录无法完整读取。") from exc
        for entry in entries:
            relative = f"{prefix}/{entry.name}" if prefix else entry.name
            key = os.path.normcase(relative)
            entry_path = Path(entry.path)
            try:
                is_link = entry.is_symlink() or entry_path.is_junction()
                is_dir = entry.is_dir(follow_symlinks=False)
                is_file = entry.is_file(follow_symlinks=False)
            except OSError as exc:
                raise BackupError("attachment_unreadable", "备份附件目录条目无法检查。") from exc
            if is_link:
                raise BackupError("attachment_path_invalid", f"备份附件目录包含符号链接：{relative}。")
            if is_dir:
                if key not in expected_dirs:
                    raise BackupError("attachment_manifest_mismatch", f"备份附件目录包含未声明的目录：{relative}。")
                visit(entry_path, relative)
            elif is_file:
                if key not in expected_files:
                    raise BackupError("attachment_manifest_mismatch", f"备份附件目录包含未声明的文件：{relative}。")
                if key in observed:
                    raise BackupError("attachment_manifest_mismatch", "备份附件目录包含重复条目。")
                observed.add(key)
            else:
                raise BackupError("attachment_path_invalid", f"备份附件目录包含非普通文件：{relative}。")
    visit(sidecar, "")
    if observed != set(expected_files):
        raise BackupError("attachment_manifest_mismatch", "备份附件清单与实际文件不一一对应。")


def _attachment_signature(
    files: list[dict[str, Any]],
) -> list[tuple[str, str, int, str, str, str]]:
    """Return a deterministic identity for comparing DB rows and manifest rows."""
    return sorted(
        (
            str(item["id"]),
            str(item["path"]),
            int(item["size"]),
            str(item["sha256"]),
            str(item.get("name", "")),
            str(item.get("mime", "")),
        )
        for item in files
    )


def _verify_attachment_files(root: Path, files: list[dict[str, Any]]) -> int:
    total = 0
    for item in files:
        stored_name = str(item["path"])
        try:
            path = attachment_path(root, stored_name)
        except AttachmentPathError as exc:
            raise BackupError(
                "attachment_restore_failed", f"恢复后的附件路径不安全：{stored_name}。"
            ) from exc
        if not path.is_file() or path.is_symlink():
            raise BackupError(
                "attachment_restore_failed", f"恢复后的附件文件缺失：{stored_name}。"
            )
        try:
            actual_size = path.stat().st_size
            actual_sha = sha256_file(path)
        except OSError as exc:
            raise BackupError(
                "attachment_restore_failed", f"恢复后的附件无法读取：{stored_name}。"
            ) from exc
        if actual_size != item["size"] or actual_sha != item["sha256"]:
            raise BackupError(
                "attachment_restore_failed", f"恢复后的附件校验失败：{stored_name}。"
            )
        total += actual_size
    return total


def _verify_attached_bundle(
    database: Path, info: DatabaseInfo, files: list[dict[str, Any]], root: Path
) -> None:
    """Validate the complete database + attachment bundle at its actual path."""
    if root.is_symlink() or root.is_junction() or not root.is_dir():
        raise BackupError("attachment_restore_failed", "恢复后的附件目录缺失或不是普通目录。")
    conn = _connect(database, readonly=True)
    try:
        records = _attachment_records(conn, info.tables, root, check_files=False)
    finally:
        conn.close()
    if _attachment_signature(records) != _attachment_signature(files):
        raise BackupError("attachment_restore_failed", "恢复后的数据库附件记录与清单不一致。")
    _verify_attachment_files(root, files)
    try:
        _verify_exact_attachment_tree(root, files)
    except BackupError as exc:
        raise BackupError("attachment_restore_failed", "恢复后的附件目录与清单不一致。") from exc


def _manifest_payload(info: DatabaseInfo, backup: Path, attachments: dict[str, Any] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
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
    if attachments is not None:
        payload["attachments"] = attachments
    return payload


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


def _write_manifest(
    path: Path, info: DatabaseInfo, attachments: dict[str, Any] | None = None
) -> None:
    _write_json_atomic(_manifest_path(path), _manifest_payload(info, path, attachments))


def _read_manifest(
    backup: Path,
) -> tuple[DatabaseInfo, dict[str, Any], dict[str, Any]]:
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
    attachments = _read_attachment_manifest(backup, payload)
    # The database is authoritative for references, including a legacy bundle
    # that omitted the attachment section. Never accept an old DB with live
    # attachment references as if it were an attachment-free backup.
    conn = _connect(backup, readonly=True)
    try:
        db_attachments = _attachment_records(
            conn,
            info.tables,
            _attachments_path(backup),
            check_files=False,
        )
    finally:
        conn.close()
    if _attachment_signature(db_attachments) != _attachment_signature(
        attachments["files"]
    ):
        raise BackupError(
            "attachment_manifest_mismatch",
            "备份数据库中的附件记录与 manifest 不一致。",
        )
    return info, payload, attachments


def verify_backup_details(
    path: str | Path,
) -> tuple[DatabaseInfo, dict[str, Any]]:
    """Verify a backup and return its database info and attachment summary."""
    backup = Path(path).expanduser()
    if not backup.is_file():
        raise BackupError("database_missing", "备份文件不存在。")
    backup = backup.resolve()
    info, _, attachments = _read_manifest(backup)
    return info, attachments


def verify_backup(path: str | Path) -> DatabaseInfo:
    """Verify a backup and its sidecar manifest without touching the target."""
    return verify_backup_details(path)[0]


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
    final_attachments = _attachments_path(final)
    partial_attachments = final_attachments.with_name(
        final_attachments.name + ".partial"
    )
    manifest_partial = manifest.with_name(manifest.name + ".partial")
    attachment_root = default_attachment_root(source_path)
    try:
        _copy_database(source_path, partial)
        _fsync(partial)
        info = inspect_database(partial, require_app_schema=True)
        conn = _connect(partial, readonly=True)
        try:
            attachment_records = _attachment_records(
                conn, info.tables, attachment_root
            )
        finally:
            conn.close()
        _copy_attachments(attachment_records, attachment_root, partial_attachments)
        attachment_payload = _attachment_manifest(final, attachment_records)
        manifest_payload = _manifest_payload(info, final, attachment_payload)
        _write_json_atomic(manifest_partial, manifest_payload)
        _replace_file(partial, final)
        _replace_file(partial_attachments, final_attachments)
        _write_json_atomic(manifest, manifest_payload)
        verified, attachment_summary = verify_backup_details(final)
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
            attachments_included=True,
            attachment_count=int(attachment_summary["count"]),
            attachment_size=int(attachment_summary["size"]),
        )
    except BackupError:
        _cleanup(final)
        _cleanup_dir(final_attachments)
        _cleanup(manifest)
        raise
    except OSError as exc:
        _cleanup(final)
        _cleanup_dir(final_attachments)
        _cleanup(manifest)
        raise BackupError(_os_error_code(exc), "备份失败。") from exc
    except sqlite3.Error as exc:
        _cleanup(final)
        _cleanup_dir(final_attachments)
        _cleanup(manifest)
        raise BackupError(_sqlite_error_code(exc), "备份失败。") from exc
    finally:
        _cleanup(partial)
        _cleanup_dir(partial_attachments)
        _cleanup(manifest_partial)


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
        saved_attachments = _attachments_path(destination)
        try:
            _copy_database(target, destination)
            _fsync(destination)
            info = inspect_database(destination, require_app_schema=True)
            # A rollback source needs both halves of the V2 state. Use the same
            # verified manifest contract as an ordinary backup so incomplete or
            # damaged safety snapshots can never be treated as rollback-ready.
            attachment_root = default_attachment_root(target)
            conn = _connect(destination, readonly=True)
            try:
                records = _attachment_records(conn, info.tables, attachment_root)
            finally:
                conn.close()
            _copy_attachments(records, attachment_root, saved_attachments)
            section = _attachment_manifest(destination, records)
            _write_manifest(destination, info, section)
            verify_backup_details(destination)
        except Exception:
            # Keep the database snapshot if the manifest could not be written:
            # it may be the only remaining copy of the user's data. It is not
            # reported as verified unless its complete sidecar passed above.
            _cleanup(_manifest_path(destination))
            _cleanup_dir(saved_attachments)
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


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except (OSError, ValueError):
        return False


def _remove_strict_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _restore_attachment_root(
    target_root: Path, safety: Path | None, installed: bool
) -> bool:
    """Undo attachment changes without ever deleting the only remaining copy."""
    if safety is not None:
        displaced: Path | None = None
        if target_root.exists() or target_root.is_symlink():
            # Never delete the newly installed root before the old root has
            # actually been moved back.  Park it beside the target and only
            # remove it after the safety directory is in place.
            displaced = target_root.with_name(
                f".{target_root.name}.rollback-{uuid.uuid4().hex}"
            )
            os.replace(target_root, displaced)
        try:
            os.replace(safety, target_root)
        except Exception:
            if displaced is not None:
                try:
                    if target_root.exists() or target_root.is_symlink():
                        _remove_strict_path(target_root)
                    os.replace(displaced, target_root)
                except Exception:  # noqa: BLE001 - keep both copies for recovery
                    pass
            raise
        if displaced is not None:
            try:
                _remove_strict_path(displaced)
            except OSError:
                pass
        return True
    if installed and (target_root.exists() or target_root.is_symlink()):
        _remove_strict_path(target_root)
        return True
    return False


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

    _, _, attachment_section = _read_manifest(backup_path)
    attachments_included = bool(attachment_section["included"])
    attachment_files = list(attachment_section["files"])
    attachment_count = int(attachment_section["count"])
    attachment_size = int(attachment_section["size"])
    target_attachment_root = default_attachment_root(target_path)
    # A safety copy is mandatory whenever restoring would replace attachment
    # data: a non-empty attachment set, or an existing attachment root (even
    # for a zero-attachment backup, because an empty root would erase it).
    if attachments_included and not safety_backup and (
        attachment_count > 0 or target_attachment_root.exists()
    ):
        raise BackupError(
            "attachment_safety_required",
            "备份包含附件或目标已有附件目录，恢复前必须创建安全副本；请保留安全副本选项后重试。",
        )
    backup_attachment_root = _attachments_path(backup_path)
    if attachments_included:
        if target_attachment_root.is_symlink() or target_attachment_root.is_junction():
            raise BackupError("unsafe_path", "拒绝覆盖符号链接或目录联接附件目录。")
        if target_attachment_root.exists() and not target_attachment_root.is_dir():
            raise BackupError("unsafe_path", "附件存储路径不是目录。")
        if _is_within(target_attachment_root, backup_attachment_root) or _is_within(
            backup_attachment_root, target_attachment_root
        ):
            raise BackupError(
                "unsafe_path", "附件存储目录不能位于备份附件目录内部或包含该目录。"
            )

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
    if attachments_included:
        try:
            target_attachment_root.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise BackupError(_os_error_code(exc), "无法创建附件目录。") from exc
    stage = target_path.with_name(f".{target_path.name}.restore-{uuid.uuid4().hex}.tmp")
    stage_attachments = target_path.with_name(
        f".{target_path.name}.restore-{uuid.uuid4().hex}.attachments"
    )
    attachment_safety: Path | None = None
    attachment_installed = False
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
                staged_info = inspect_database(stage, require_app_schema=True)
                if attachments_included:
                    _copy_attachments(
                        attachment_files, backup_attachment_root, stage_attachments
                    )
                    _verify_attached_bundle(
                        stage, staged_info, attachment_files, stage_attachments
                    )
                if safety_backup and target_path.exists():
                    safety_path, safety_verified = _create_safety_copy(
                        target_path, safety_directory
                    )
                if attachments_included and target_attachment_root.exists():
                    safety_candidate = target_attachment_root.with_name(
                        f".{target_attachment_root.name}.pre-restore-{uuid.uuid4().hex}"
                    )
                    os.replace(target_attachment_root, safety_candidate)
                    # Publish the safety path only after the rename succeeded.
                    # If os.replace raised, the original directory is still in
                    # place and the rollback path must not try to delete it.
                    attachment_safety = safety_candidate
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
                if attachments_included:
                    _replace_file(stage_attachments, target_attachment_root)
                    attachment_installed = True
                    _verify_attachment_files(
                        target_attachment_root, attachment_files
                    )
                final_info = inspect_database(target_path, require_app_schema=True)
                if final_info.integrity != "ok":
                    raise BackupError("corrupt_database", "恢复后完整性检查失败。")
                if attachments_included:
                    _verify_attached_bundle(
                        target_path, final_info, attachment_files, target_attachment_root
                    )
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
                    attachments_included=attachments_included,
                    attachment_count=attachment_count,
                    attachment_size=attachment_size,
                    attachment_safety=(
                        str(attachment_safety) if attachment_safety else None
                    ),
                )
            except RestoreError:
                raise
            except BackupError as exc:
                if replaced or attachment_safety is not None or attachment_installed:
                    _handle_post_replace_failure(
                        exc,
                        target_path,
                        safety_path,
                        safety_verified,
                        replaced=replaced,
                        attachment_target=target_attachment_root,
                        attachment_safety=attachment_safety,
                        attachment_installed=attachment_installed,
                    )
                raise
            except OSError as exc:
                if replaced or attachment_safety is not None or attachment_installed:
                    _handle_post_replace_failure(
                        BackupError(_os_error_code(exc), "恢复后校验失败。"),
                        target_path,
                        safety_path,
                        safety_verified,
                        replaced=replaced,
                        attachment_target=target_attachment_root,
                        attachment_safety=attachment_safety,
                        attachment_installed=attachment_installed,
                    )
                raise BackupError(
                    _os_error_code(exc), "恢复失败；原数据库未被替换。"
                ) from exc
            except sqlite3.Error as exc:
                if replaced or attachment_safety is not None or attachment_installed:
                    _handle_post_replace_failure(
                        BackupError(_sqlite_error_code(exc), "恢复后校验失败。"),
                        target_path,
                        safety_path,
                        safety_verified,
                        replaced=replaced,
                        attachment_target=target_attachment_root,
                        attachment_safety=attachment_safety,
                        attachment_installed=attachment_installed,
                    )
                raise BackupError(
                    _sqlite_error_code(exc), "恢复失败；原数据库未被替换。"
                ) from exc
    finally:
        _cleanup(stage)
        _cleanup_dir(stage_attachments)

def _handle_post_replace_failure(
    original: BackupError,
    target: Path,
    safety: Path | None,
    safety_verified: bool,
    *,
    replaced: bool,
    attachment_target: Path | None = None,
    attachment_safety: Path | None = None,
    attachment_installed: bool = False,
) -> RestoreResult:
    attachment_error: Exception | None = None
    attachment_restored = False

    def restore_attachments() -> None:
        nonlocal attachment_error, attachment_restored
        if attachment_target is None:
            return
        if attachment_safety is None and not attachment_installed:
            return
        try:
            attachment_restored = _restore_attachment_root(
                attachment_target, attachment_safety, attachment_installed
            )
        except Exception as exc:  # noqa: BLE001 - reported as a stable code
            attachment_error = exc

    if not replaced:
        # The database was never replaced, so the attachment root must go
        # back to exactly what it was before staging.
        restore_attachments()
        reported = None if attachment_restored else attachment_safety
        if attachment_error is not None:
            raise RestoreError(
                "restore_rollback_failed",
                "恢复准备失败，附件目录也未能恢复；已保留安全副本，请关闭应用后手工处理。",
                rolled_back=False,
                safety_backup=str(safety) if safety else None,
                attachment_safety=str(reported) if reported else None,
            ) from attachment_error
        raise original

    # Restore the database first.  If that fails, keep the newly installed
    # attachment root next to the new database and leave the old root in the
    # safety directory, rather than pairing a new database with old files.
    rolled_back = False
    rollback_error: Exception | None = None
    if safety_verified and safety is not None:
        try:
            _rollback(safety, target)
            rolled_back = True
        except Exception as exc:  # noqa: BLE001 - reported as a stable code
            rollback_error = exc
    if rolled_back:
        restore_attachments()

    reported = None if attachment_restored else attachment_safety
    if attachment_error is not None or rollback_error is not None:
        raise RestoreError(
            "restore_rollback_failed",
            "恢复失败，自动回滚未能全部完成；已保留安全副本，请关闭应用后手工处理。",
            rolled_back=rolled_back,
            safety_backup=str(safety) if safety else None,
            attachment_safety=str(reported) if reported else None,
        ) from (attachment_error or rollback_error)
    if not rolled_back:
        raise RestoreError(
            "restore_verification_failed",
            "恢复后校验失败，且没有可用的已验证安全副本；已保留故障文件和安全副本，请手工处理。",
            rolled_back=False,
            safety_backup=str(safety) if safety else None,
            attachment_safety=str(reported) if reported else None,
        ) from original
    raise RestoreError(
        "restore_verification_failed",
        "恢复后校验失败，已自动回滚数据库和附件到恢复前状态。",
        rolled_back=True,
        safety_backup=str(safety),
        attachment_safety=str(reported) if reported else None,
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
            "attachments_included": False,
            "attachment_count": 0,
            "attachment_size": 0,
            "attachments_complete": False,
        }
        try:
            info, attachment_summary = verify_backup_details(path)
            manifest = _manifest_path(path)
            with open(manifest, "r", encoding="utf-8") as handle:
                meta = json.load(handle)
            item.update(
                valid=True,
                sha256=info.sha256,
                created_at=meta.get("created_at"),
                mode=info.mode,
                schema_version=info.schema_version,
                attachments_included=bool(attachment_summary["included"]),
                attachment_count=int(attachment_summary["count"]),
                attachment_size=int(attachment_summary["size"]),
                attachments_complete=True,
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
                    "attachment_safety": exc.attachment_safety,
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
