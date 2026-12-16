"""Read-only attachment consistency scanning, quarantine cleanup and recovery.

This module never runs automatically at application startup.  `scan` performs
only read-only database/file reads and creates no directories or lock files.
`clean`, `recover`, `restore` and `purge` require explicit confirmation and
take an in-process database gate write lock followed by the exclusive database
file lock before changing files or journals.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import hmac
import json
import logging
import os
import re
import sqlite3
import stat
import sys
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Sequence

from app.db_gate import DatabaseGateTimeout, database_gate
from app.db_lock import DatabaseLockTimeout, database_file_lock, sqlite_database_path
from app.v2.attachment_store import (
    AttachmentPathError,
    attachment_path,
    default_attachment_root,
    ensure_attachment_root,
    normalize_stored_name,
    resolve_attachment_root,
)

LOGGER = logging.getLogger("hephaestus.attachments.maintenance")

MAINTENANCE_DIR_NAME = "attachment-maintenance"
MAINTENANCE_DIR_ENV = "HEPHAESTUS_ATTACHMENT_MAINTENANCE_DIR"
TEMP_GRACE_ENV = "HEPHAESTUS_ATTACHMENT_TEMP_GRACE_SECONDS"
QUARANTINE_DAYS_ENV = "HEPHAESTUS_ATTACHMENT_QUARANTINE_DAYS"
DEFAULT_TEMP_GRACE_SECONDS = 24 * 60 * 60
DEFAULT_QUARANTINE_DAYS = 30
MAX_TEMP_GRACE_SECONDS = 365 * 24 * 60 * 60
MAX_QUARANTINE_DAYS = 3650

TEMP_FILE_RE = re.compile(r"^\.upload-[0-9a-f]{32}\.tmp$")
OPERATION_ID_RE = re.compile(r"^[0-9A-Za-z_-]{1,80}$")
_HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_MAX_OPERATION_FILE_BYTES = 8 * 1024 * 1024
_HASH_CHUNK = 1024 * 1024

SCAN_FORMAT_VERSION = 1
OPERATION_FORMAT = "hephaestus-attachment-maintenance"
OPERATION_VERSION = 1

CATEGORY_KEYS = (
    "normal",
    "unreferenced",
    "missing",
    "temporary",
    "path_invalid",
    "inaccessible",
    "anomalous",
)
PENDING_STATES = frozenset({"in_progress", "restoring", "recovery_incomplete"})
TERMINAL_STATES = frozenset({"completed", "completed_with_failures", "rolled_back", "restored"})
ALL_STATES = PENDING_STATES | TERMINAL_STATES
TARGET_STATUSES = frozenset({"pending", "quarantined", "failed"})
RESTORE_STATUSES = frozenset({"restoring", "restored", "unchanged", "failed"})


class AttachmentMaintenanceError(RuntimeError):
    """A safe, user-presentable maintenance failure with a stable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class MaintenanceConfig:
    database: Path
    attachment_root: Path
    maintenance_dir: Path
    quarantine_dir: Path
    operations_dir: Path
    history_file: Path
    temp_grace_seconds: int
    quarantine_retention_days: int


@dataclass(frozen=True)
class AttachmentIssue:
    category: str
    relative_path: str | None
    reason_code: str
    reason: str
    size: int | None = None
    expected_size: int | None = None
    attachment_ids: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "relative_path": self.relative_path,
            "reason_code": self.reason_code,
            "reason": self.reason,
            "size": self.size,
            "expected_size": self.expected_size,
            "attachment_ids": list(self.attachment_ids),
        }


@dataclass(frozen=True)
class PendingOperationSummary:
    operation_id: str
    state: str
    created_at: str | None = None
    updated_at: str | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AttachmentScanResult:
    scanned_at: str
    database: str
    attachment_root: str
    maintenance_dir: str
    summary: dict[str, Any]
    issues: tuple[AttachmentIssue, ...]
    cleanup_preview: dict[str, Any]
    pending_operations: tuple[PendingOperationSummary, ...]
    pending_recovery: bool
    quarantine: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "scanned_at": self.scanned_at,
            "database": self.database,
            "attachment_root": self.attachment_root,
            "maintenance_dir": self.maintenance_dir,
            "summary": self.summary,
            "issues": [issue.as_dict() for issue in self.issues],
            "cleanup_preview": self.cleanup_preview,
            "pending_operations": [item.as_dict() for item in self.pending_operations],
            "pending_recovery": self.pending_recovery,
            "quarantine": self.quarantine,
            "temp_grace_seconds": self.summary.get("temp_grace_seconds"),
            "quarantine_retention_days": self.summary.get("quarantine_retention_days"),
        }


@dataclass(frozen=True)
class _Candidate:
    relative_path: str
    size: int
    mtime_ns: int
    reason_code: str
    reason: str


@dataclass(frozen=True)
class _DiskEntry:
    relative: str
    path: Path
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class _Reference:
    attachment_id: str
    stored_name: object
    size: int
    sha256: str
    note_links: int


@dataclass(frozen=True)
class _ScanOutcome:
    result: AttachmentScanResult
    candidates: tuple[_Candidate, ...]


@dataclass(frozen=True)
class _OperationRecord:
    operation_id: str
    path: Path
    data: dict[str, Any]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _now_iso() -> str:
    return _iso(_utc_now())


def _parse_iso(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _file_key(value: str) -> str:
    return os.path.normcase(value)


def _is_within(child: Path, parent: Path) -> bool:
    child_text = os.path.normcase(str(child.resolve()))
    parent_text = os.path.normcase(str(parent.resolve()))
    try:
        return os.path.commonpath([child_text, parent_text]) == parent_text
    except ValueError:
        return False


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise AttachmentMaintenanceError(
            "invalid_configuration",
            f"环境变量 {name} 必须是整数。",
        ) from exc
    if value < minimum or value > maximum:
        raise AttachmentMaintenanceError(
            "invalid_configuration",
            f"环境变量 {name} 超出允许范围。",
        )
    return value


def _resolve_database_path(database: str | Path | None) -> Path:
    if database is None:
        database = os.environ.get("HEPHAESTUS_DATABASE_URL") or "data/hephaestus.db"
    if isinstance(database, Path):
        return database.expanduser().resolve()
    text = str(database).strip()
    if not text:
        raise AttachmentMaintenanceError("unsupported_database", "未指定附件数据库。")
    if "://" in text or text.startswith("sqlite:"):
        resolved = sqlite_database_path(text)
        if resolved is None:
            raise AttachmentMaintenanceError(
                "unsupported_database",
                "附件维护只支持本地 SQLite 数据库。",
            )
        return Path(resolved).resolve()
    return Path(text).expanduser().resolve()


def resolve_maintenance_config(
    database: str | Path | None = None,
    *,
    attachment_root: str | Path | None = None,
    maintenance_dir: str | Path | None = None,
    temp_grace_seconds: int | None = None,
    retention_days: int | None = None,
) -> MaintenanceConfig:
    db_path = _resolve_database_path(database)
    raw_root = Path(attachment_root).expanduser() if attachment_root is not None else default_attachment_root(db_path)
    try:
        root = resolve_attachment_root(raw_root)
    except AttachmentPathError as exc:
        raise AttachmentMaintenanceError("attachment_root_invalid", str(exc)) from exc

    if temp_grace_seconds is None:
        temp_grace = _env_int(
            TEMP_GRACE_ENV,
            DEFAULT_TEMP_GRACE_SECONDS,
            0,
            MAX_TEMP_GRACE_SECONDS,
        )
    else:
        temp_grace = int(temp_grace_seconds)
        if temp_grace < 0 or temp_grace > MAX_TEMP_GRACE_SECONDS:
            raise AttachmentMaintenanceError("invalid_configuration", "临时文件保留等待时间超出允许范围。")

    if retention_days is None:
        retention = _env_int(
            QUARANTINE_DAYS_ENV,
            DEFAULT_QUARANTINE_DAYS,
            1,
            MAX_QUARANTINE_DAYS,
        )
    else:
        retention = int(retention_days)
        if retention < 1 or retention > MAX_QUARANTINE_DAYS:
            raise AttachmentMaintenanceError("invalid_configuration", "隔离保留天数超出允许范围。")

    if maintenance_dir is not None:
        raw_maint = Path(maintenance_dir).expanduser()
    else:
        env_maint = os.environ.get(MAINTENANCE_DIR_ENV, "").strip()
        raw_maint = Path(env_maint).expanduser() if env_maint else (root.parent / MAINTENANCE_DIR_NAME)

    if raw_maint.is_symlink():
        raise AttachmentMaintenanceError("maintenance_dir_invalid", "附件维护目录不能是符号链接。")
    if raw_maint.exists() and not raw_maint.is_dir():
        raise AttachmentMaintenanceError("maintenance_dir_invalid", "附件维护目录路径已被非目录文件占用。")
    maint = raw_maint.resolve()
    if _is_within(maint, root):
        raise AttachmentMaintenanceError(
            "maintenance_inside_root",
            "附件维护目录不能位于附件根目录内，请使用独立目录。",
        )
    quarantine_dir = maint / "quarantine"
    operations_dir = maint / "operations"
    for reserved in (quarantine_dir, operations_dir):
        if _is_within(reserved, root) or _is_within(root, reserved):
            raise AttachmentMaintenanceError(
                "maintenance_inside_root",
                "附件维护目录与附件根目录相互包含，无法保证扫描和隔离安全。",
            )
    return MaintenanceConfig(
        database=db_path,
        attachment_root=root,
        maintenance_dir=maint,
        quarantine_dir=quarantine_dir,
        operations_dir=operations_dir,
        history_file=maint / "history.jsonl",
        temp_grace_seconds=temp_grace,
        quarantine_retention_days=retention,
    )


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(_HASH_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _probe_readable(path: Path) -> None:
    with open(path, "rb") as handle:
        handle.read(1)


def _is_regular_stat(st: os.stat_result) -> bool:
    return stat.S_ISREG(st.st_mode)


def _lstat_optional(path: Path) -> tuple[os.stat_result | None, bool]:
    """Return (stat, error).  Errors are deliberately not turned into absence."""
    try:
        return os.lstat(path), False
    except FileNotFoundError:
        return None, False
    except OSError:
        return None, True


def _path_present_no_follow(path: Path) -> bool:
    try:
        os.lstat(path)
        return True
    except FileNotFoundError:
        return False


def _fsync_directory(path: Path) -> None:
    if os.name == "nt":
        return
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _ensure_real_directory(path: Path) -> Path:
    try:
        if path.is_symlink():
            raise AttachmentMaintenanceError("maintenance_path_invalid", "附件维护目录或其子目录是符号链接，已拒绝操作。")
        if path.exists() and not path.is_dir():
            raise AttachmentMaintenanceError("maintenance_path_invalid", "附件维护目录路径已被非目录文件占用。")
        path.mkdir(parents=True, exist_ok=True)
        if path.is_symlink() or not path.is_dir():
            raise AttachmentMaintenanceError("maintenance_path_invalid", "附件维护目录不是安全的真实目录。")
    except AttachmentMaintenanceError:
        raise
    except OSError as exc:
        raise AttachmentMaintenanceError("maintenance_storage_unavailable", "无法创建或访问附件维护目录。") from exc
    return path


def _write_operation(path: Path, data: dict[str, Any]) -> None:
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        payload = json.dumps(data, ensure_ascii=False, indent=2)
        with open(temp, "x", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
        _fsync_directory(path.parent)
    except OSError as exc:
        try:
            temp.unlink()
        except OSError:
            pass
        raise AttachmentMaintenanceError(
            "journal_write_failed",
            "无法写入附件维护操作记录，已停止继续移动文件；可使用恢复命令处理未完成操作。",
        ) from exc


def _append_history(config: MaintenanceConfig, record: dict[str, Any]) -> None:
    _ensure_real_directory(config.maintenance_dir)
    if config.history_file.is_symlink():
        raise AttachmentMaintenanceError("history_write_failed", "附件维护历史记录路径是符号链接，已拒绝写入。")
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
    try:
        with open(config.history_file, "a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError as exc:
        raise AttachmentMaintenanceError("history_write_failed", "无法写入附件维护历史记录。") from exc


def _append_history_safe(config: MaintenanceConfig, record: dict[str, Any]) -> bool:
    try:
        _append_history(config, record)
        return True
    except AttachmentMaintenanceError as exc:
        LOGGER.warning("附件维护历史记录写入失败 operation_id=%s reason=%s", record.get("operation_id"), exc.code)
        return False


class _ScanAccumulator:
    def __init__(self) -> None:
        self.categories: dict[str, dict[str, int]] = {key: {"count": 0, "bytes": 0} for key in CATEGORY_KEYS}
        self.issues: list[AttachmentIssue] = []
        self.candidates: list[_Candidate] = []
        self.files = 0
        self.bytes = 0
        self.unlinked_records = 0

    def add_issue(
        self,
        category: str,
        relative_path: str | None,
        reason_code: str,
        reason: str,
        *,
        size: int | None = None,
        expected_size: int | None = None,
        attachment_ids: Sequence[str] = (),
    ) -> None:
        if category not in self.categories:
            raise ValueError(f"unknown category: {category}")
        ids = tuple(str(item) for item in attachment_ids)
        self.issues.append(
            AttachmentIssue(
                category=category,
                relative_path=relative_path,
                reason_code=reason_code,
                reason=reason,
                size=size,
                expected_size=expected_size,
                attachment_ids=ids,
            )
        )
        self.categories[category]["count"] += 1
        if size is not None:
            self.categories[category]["bytes"] += size

    def add_normal(self, size: int) -> None:
        self.categories["normal"]["count"] += 1
        self.categories["normal"]["bytes"] += size

    def add_candidate(self, candidate: _Candidate) -> None:
        self.candidates.append(candidate)


def _load_references(database: Path) -> list[_Reference]:
    if not database.exists():
        raise AttachmentMaintenanceError("database_missing", "附件数据库文件不存在。")
    if database.is_dir():
        raise AttachmentMaintenanceError("database_unreadable", "附件数据库路径是目录，无法读取。")
    try:
        uri = database.resolve().as_uri() + "?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=5.0)
    except sqlite3.Error as exc:
        raise AttachmentMaintenanceError("database_unreadable", "无法以只读方式打开附件数据库。") from exc
    try:
        try:
            connection.execute("PRAGMA query_only=ON")
            connection.execute("PRAGMA busy_timeout=5000")
            rows = connection.execute(
                "SELECT a.id, a.stored_name, a.size, a.sha256, COUNT(l.note_id) "
                "FROM v2_attachments AS a "
                "LEFT JOIN v2_note_attachments AS l ON l.attachment_id = a.id "
                "GROUP BY a.id, a.stored_name, a.size, a.sha256 "
                "ORDER BY a.id"
            ).fetchall()
        except sqlite3.OperationalError as exc:
            message = str(exc).lower()
            if "no such table" in message or "no such column" in message:
                raise AttachmentMaintenanceError(
                    "database_schema_missing",
                    "附件数据库缺少附件记录表或关联表，已停止检查。",
                ) from exc
            if "locked" in message or "busy" in message:
                raise AttachmentMaintenanceError(
                    "database_locked",
                    "附件数据库正被其他进程占用，只读检查未能完成。",
                ) from exc
            raise AttachmentMaintenanceError("database_unreadable", "附件数据库无法读取或文件格式不正确。") from exc
        except sqlite3.DatabaseError as exc:
            raise AttachmentMaintenanceError("database_unreadable", "附件数据库无法读取或文件格式不正确。") from exc
    finally:
        connection.close()

    references: list[_Reference] = []
    for row in rows:
        attachment_id = str(row[0])
        stored_name = row[1]
        try:
            size = int(row[2])
        except (TypeError, ValueError):
            size = -1
        sha256 = row[3] if isinstance(row[3], str) else ""
        try:
            note_links = int(row[4])
        except (TypeError, ValueError):
            note_links = 0
        references.append(
            _Reference(
                attachment_id=attachment_id,
                stored_name=stored_name,
                size=size,
                sha256=sha256,
                note_links=note_links,
            )
        )
    return references


def _walk_attachment_root(
    root: Path,
    accumulator: _ScanAccumulator,
) -> tuple[dict[str, _DiskEntry], set[str], tuple[str, ...]]:
    files: dict[str, _DiskEntry] = {}
    issue_keys: set[str] = set()
    inaccessible_prefixes: list[str] = []
    stack: list[tuple[Path, str]] = [(root, "")]

    while stack:
        directory, prefix = stack.pop()
        try:
            with os.scandir(directory) as iterator:
                entries = sorted(iterator, key=lambda item: (item.name.casefold(), item.name))
        except FileNotFoundError as exc:
            if not prefix:
                raise AttachmentMaintenanceError("attachment_root_missing", "附件根目录不存在，未创建任何目录。") from exc
            continue
        except PermissionError as exc:
            if not prefix:
                raise AttachmentMaintenanceError("attachment_root_inaccessible", "无法读取附件根目录。") from exc
            accumulator.add_issue(
                "inaccessible",
                prefix,
                "directory_unreadable",
                "无法读取附件子目录；其中的附件记录按无法访问处理，不会判定为缺失或清理。",
            )
            inaccessible_prefixes.append(prefix)
            continue
        except OSError as exc:
            if not prefix:
                raise AttachmentMaintenanceError("attachment_root_inaccessible", "无法读取附件根目录。") from exc
            accumulator.add_issue(
                "inaccessible",
                prefix,
                "directory_unreadable",
                "无法读取附件子目录；其中的附件记录按无法访问处理，不会判定为缺失或清理。",
            )
            inaccessible_prefixes.append(prefix)
            continue

        subdirectories: list[tuple[Path, str]] = []
        for entry in entries:
            name = entry.name
            relative = f"{prefix}/{name}" if prefix else name
            try:
                is_link = entry.is_symlink()
            except OSError:
                accumulator.add_issue("inaccessible", relative, "entry_unreadable", "无法读取目录项属性，已跳过。")
                issue_keys.add(_file_key(relative))
                continue
            if is_link:
                accumulator.add_issue(
                    "path_invalid",
                    relative,
                    "symlink_not_allowed",
                    "附件目录内存在符号链接，已跳过且不会跟随。",
                )
                issue_keys.add(_file_key(relative))
                continue
            entry_path = Path(entry.path)
            try:
                is_junction = bool(getattr(entry_path, "is_junction", lambda: False)())
            except OSError:
                is_junction = False
            if is_junction:
                accumulator.add_issue(
                    "path_invalid",
                    relative,
                    "junction_not_allowed",
                    "附件目录内存在目录联接，已跳过且不会跟随。",
                )
                issue_keys.add(_file_key(relative))
                continue
            try:
                file_stat = entry.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            except OSError:
                accumulator.add_issue(
                    "inaccessible",
                    relative,
                    "entry_stat_failed",
                    "无法读取文件或目录属性，已跳过且不会清理。",
                )
                issue_keys.add(_file_key(relative))
                continue

            mode = file_stat.st_mode
            if stat.S_ISDIR(mode):
                subdirectories.append((entry_path, relative))
                continue
            if not stat.S_ISREG(mode):
                accumulator.add_issue(
                    "anomalous",
                    relative,
                    "not_regular_file",
                    "不是普通文件（可能是链接、设备或特殊文件），已跳过且不会清理。",
                )
                issue_keys.add(_file_key(relative))
                continue

            accumulator.files += 1
            accumulator.bytes += file_stat.st_size
            try:
                normalized = normalize_stored_name(relative)
            except AttachmentPathError as exc:
                accumulator.add_issue(
                    "path_invalid",
                    relative,
                    "invalid_stored_name",
                    f"文件路径不符合附件存储规则：{exc}",
                    size=file_stat.st_size,
                )
                issue_keys.add(_file_key(relative))
                continue
            key = _file_key(normalized)
            if key in files:
                accumulator.add_issue(
                    "anomalous",
                    normalized,
                    "duplicate_disk_entry",
                    "扫描发现重复的附件相对路径条目，不会纳入清理。",
                    size=file_stat.st_size,
                )
                issue_keys.add(key)
                files.pop(key, None)
                continue
            files[key] = _DiskEntry(
                relative=normalized,
                path=entry_path,
                size=file_stat.st_size,
                mtime_ns=file_stat.st_mtime_ns,
            )
        for subdirectory, sub_relative in reversed(subdirectories):
            stack.append((subdirectory, sub_relative))
    return files, issue_keys, tuple(inaccessible_prefixes)


def _under_inaccessible_prefix(key: str, prefixes: Sequence[str]) -> bool:
    for prefix in prefixes:
        prefix_key = _file_key(prefix)
        if prefix_key and key.startswith(prefix_key + os.sep):
            return True
    return False


def _classify_references(
    root: Path,
    references: Sequence[_Reference],
    disk_files: dict[str, _DiskEntry],
    disk_issue_keys: set[str],
    inaccessible_prefixes: Sequence[str],
    accumulator: _ScanAccumulator,
) -> set[str]:
    consumed: set[str] = set()
    groups: dict[str, list[tuple[_Reference, str]]] = {}
    for reference in references:
        if reference.note_links <= 0:
            accumulator.unlinked_records += 1
        try:
            normalized = normalize_stored_name(reference.stored_name)
        except AttachmentPathError:
            accumulator.add_issue(
                "path_invalid",
                None,
                "invalid_record_stored_name",
                "数据库附件记录的 stored_name 不是安全相对路径，已拒绝处理。",
                attachment_ids=(reference.attachment_id,),
            )
            continue
        key = _file_key(normalized)
        groups.setdefault(key, []).append((reference, normalized))

    for key, members in groups.items():
        normalized = members[0][1]
        ids = tuple(item[0].attachment_id for item in members)
        disk_entry = disk_files.get(key)

        if len(members) > 1:
            consumed.add(key)
            accumulator.add_issue(
                "anomalous",
                normalized,
                "duplicate_stored_name",
                f"{len(members)} 条附件记录引用同一个存储路径，存在引用歧义，不会自动处理。",
                size=disk_entry.size if disk_entry is not None else None,
                expected_size=max(item[0].size for item in members),
                attachment_ids=ids,
            )
            if disk_entry is None and key not in disk_issue_keys and not _under_inaccessible_prefix(key, inaccessible_prefixes):
                try:
                    candidate_path = attachment_path(root, normalized)
                    candidate_stat, inspect_error = _lstat_optional(candidate_path)
                except (AttachmentPathError, RuntimeError, OSError):
                    candidate_stat, inspect_error = None, True
                if candidate_stat is None and not inspect_error:
                    accumulator.add_issue(
                        "missing",
                        normalized,
                        "file_missing",
                        "数据库存在该附件的重复记录，但附件文件不存在。",
                        expected_size=max(item[0].size for item in members),
                        attachment_ids=ids,
                    )
            continue

        reference, normalized = members[0]
        if disk_entry is None:
            if key in disk_issue_keys:
                continue
            if _under_inaccessible_prefix(key, inaccessible_prefixes):
                accumulator.add_issue(
                    "inaccessible",
                    normalized,
                    "parent_directory_unreadable",
                    "附件所在目录无法读取，不能判定为缺失，也不会清理。",
                    attachment_ids=(reference.attachment_id,),
                )
                continue
            try:
                candidate_path = attachment_path(root, normalized)
            except (AttachmentPathError, RuntimeError) as exc:
                accumulator.add_issue(
                    "path_invalid",
                    normalized,
                    "unsafe_record_path",
                    "附件记录路径无法安全解析，已跳过且不会清理。",
                    attachment_ids=(reference.attachment_id,),
                )
                continue
            except OSError:
                accumulator.add_issue(
                    "inaccessible",
                    normalized,
                    "path_unresolvable",
                    "附件路径暂时无法解析，无法判断是否存在，已保留现场。",
                    attachment_ids=(reference.attachment_id,),
                )
                continue
            try:
                candidate_stat = os.lstat(candidate_path)
            except FileNotFoundError:
                accumulator.add_issue(
                    "missing",
                    normalized,
                    "file_missing",
                    "数据库记录了该附件，但附件文件不存在。",
                    expected_size=reference.size,
                    attachment_ids=(reference.attachment_id,),
                )
                continue
            except OSError:
                accumulator.add_issue(
                    "inaccessible",
                    normalized,
                    "metadata_unreadable",
                    "无法读取附件文件属性，不能判定为缺失，也不会清理。",
                    attachment_ids=(reference.attachment_id,),
                )
                continue
            if not _is_regular_stat(candidate_stat):
                accumulator.add_issue(
                    "anomalous",
                    normalized,
                    "not_regular_file",
                    "附件记录对应的路径不是普通文件，不会自动处理。",
                    attachment_ids=(reference.attachment_id,),
                )
            else:
                accumulator.add_issue(
                    "inaccessible",
                    normalized,
                    "file_not_enumerated",
                    "文件存在但未能在目录扫描中读取，已保留现场且不会清理。",
                    size=candidate_stat.st_size,
                    attachment_ids=(reference.attachment_id,),
                )
            continue

        consumed.add(key)
        try:
            current_stat = os.lstat(disk_entry.path)
        except FileNotFoundError:
            accumulator.add_issue(
                "missing",
                normalized,
                "file_missing",
                "附件文件在扫描过程中消失，未判定为可清理对象。",
                expected_size=reference.size,
                attachment_ids=(reference.attachment_id,),
            )
            continue
        except OSError:
            accumulator.add_issue(
                "inaccessible",
                normalized,
                "metadata_unreadable",
                "无法读取附件文件属性，已保留现场。",
                size=disk_entry.size,
                attachment_ids=(reference.attachment_id,),
            )
            continue
        if not _is_regular_stat(current_stat):
            accumulator.add_issue(
                "anomalous",
                normalized,
                "not_regular_file",
                "附件记录对应的路径在扫描中不再是普通文件，不会自动处理。",
                attachment_ids=(reference.attachment_id,),
            )
            continue
        if current_stat.st_size != disk_entry.size or current_stat.st_mtime_ns != disk_entry.mtime_ns:
            accumulator.add_issue(
                "anomalous",
                normalized,
                "file_changed_during_scan",
                "附件文件在扫描过程中发生变化，本次不判定为正常或可清理对象，请重新扫描。",
                size=current_stat.st_size,
                expected_size=reference.size,
                attachment_ids=(reference.attachment_id,),
            )
            continue
        if reference.size != disk_entry.size:
            accumulator.add_issue(
                "anomalous",
                normalized,
                "size_mismatch",
                f"数据库记录大小 {reference.size} 与文件实际大小 {disk_entry.size} 不一致。",
                size=disk_entry.size,
                expected_size=reference.size,
                attachment_ids=(reference.attachment_id,),
            )
            continue
        try:
            digest = _hash_file(disk_entry.path)
            after_stat = os.lstat(disk_entry.path)
        except FileNotFoundError:
            accumulator.add_issue(
                "missing",
                normalized,
                "file_missing",
                "附件文件在读取校验过程中消失。",
                expected_size=reference.size,
                attachment_ids=(reference.attachment_id,),
            )
            continue
        except OSError:
            accumulator.add_issue(
                "inaccessible",
                normalized,
                "file_unreadable",
                "无法读取附件文件内容进行完整性校验，已保留现场。",
                size=disk_entry.size,
                attachment_ids=(reference.attachment_id,),
            )
            continue
        if after_stat.st_size != disk_entry.size or after_stat.st_mtime_ns != disk_entry.mtime_ns:
            accumulator.add_issue(
                "anomalous",
                normalized,
                "file_changed_during_scan",
                "附件文件在读取校验过程中发生变化，本次不判定为正常或可清理对象，请重新扫描。",
                size=after_stat.st_size,
                expected_size=reference.size,
                attachment_ids=(reference.attachment_id,),
            )
            continue
        stored_sha = str(reference.sha256 or "")
        if not _HEX64_RE.fullmatch(stored_sha) or not hmac.compare_digest(digest.lower(), stored_sha.lower()):
            accumulator.add_issue(
                "anomalous",
                normalized,
                "sha256_mismatch",
                "附件内容 SHA256 与数据库记录不一致。",
                size=disk_entry.size,
                expected_size=reference.size,
                attachment_ids=(reference.attachment_id,),
            )
            continue
        accumulator.add_normal(disk_entry.size)
    return consumed


def _classify_remaining_files(
    disk_files: dict[str, _DiskEntry],
    consumed: set[str],
    accumulator: _ScanAccumulator,
    *,
    scan_timestamp: float,
    temp_grace_seconds: int,
) -> None:
    for key in sorted(disk_files):
        if key in consumed:
            continue
        disk_entry = disk_files[key]
        try:
            current_stat = os.lstat(disk_entry.path)
        except FileNotFoundError:
            continue
        except OSError:
            accumulator.add_issue(
                "inaccessible",
                disk_entry.relative,
                "metadata_unreadable",
                "无法读取文件属性，已保留现场且不会清理。",
                size=disk_entry.size,
            )
            continue
        if not _is_regular_stat(current_stat):
            accumulator.add_issue(
                "anomalous",
                disk_entry.relative,
                "not_regular_file",
                "文件在扫描过程中不再是普通文件，不会纳入清理。",
            )
            continue
        if current_stat.st_size != disk_entry.size or current_stat.st_mtime_ns != disk_entry.mtime_ns:
            accumulator.add_issue(
                "anomalous",
                disk_entry.relative,
                "file_changed_during_scan",
                "文件在扫描过程中发生变化，请重新扫描后再确认清理。",
                size=current_stat.st_size,
            )
            continue
        try:
            _probe_readable(disk_entry.path)
        except FileNotFoundError:
            continue
        except OSError:
            accumulator.add_issue(
                "inaccessible",
                disk_entry.relative,
                "file_unreadable",
                "无法读取该文件，不能确认其状态；已保留现场且不会清理。",
                size=disk_entry.size,
            )
            continue

        if "/" not in disk_entry.relative and TEMP_FILE_RE.match(disk_entry.relative):
            age_seconds = scan_timestamp - (disk_entry.mtime_ns / 1_000_000_000)
            if age_seconds >= temp_grace_seconds:
                reason = "遗留上传临时文件，超过等待时间，可在明确确认后隔离清理。"
                accumulator.add_issue(
                    "temporary",
                    disk_entry.relative,
                    "stale_upload_temp",
                    reason,
                    size=disk_entry.size,
                )
                accumulator.add_candidate(
                    _Candidate(
                        relative_path=disk_entry.relative,
                        size=disk_entry.size,
                        mtime_ns=disk_entry.mtime_ns,
                        reason_code="stale_upload_temp",
                        reason=reason,
                    )
                )
            else:
                accumulator.add_issue(
                    "temporary",
                    disk_entry.relative,
                    "recent_upload_temp",
                    "上传临时文件仍在保留等待时间内，可能仍在使用，不进入清理预览。",
                    size=disk_entry.size,
                )
            continue

        reason = "数据库中不存在引用该文件的附件记录。"
        accumulator.add_issue(
            "unreferenced",
            disk_entry.relative,
            "no_database_record",
            reason,
            size=disk_entry.size,
        )
        accumulator.add_candidate(
            _Candidate(
                relative_path=disk_entry.relative,
                size=disk_entry.size,
                mtime_ns=disk_entry.mtime_ns,
                reason_code="no_database_record",
                reason=reason,
            )
        )


def _build_preview(
    candidates: Sequence[_Candidate],
    *,
    temp_grace_seconds: int,
) -> tuple[dict[str, Any], tuple[_Candidate, ...]]:
    ordered = tuple(sorted(candidates, key=lambda item: item.relative_path))
    eligible = [
        {
            "relative_path": item.relative_path,
            "size": item.size,
            "reason_code": item.reason_code,
            "reason": item.reason,
        }
        for item in ordered
    ]
    token_payload = {
        "version": SCAN_FORMAT_VERSION,
        "temp_grace_seconds": temp_grace_seconds,
        "files": [
            [item.relative_path, item.size, item.mtime_ns, item.reason_code]
            for item in ordered
        ],
    }
    encoded = json.dumps(token_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    preview = {
        "eligible": eligible,
        "eligible_count": len(ordered),
        "eligible_bytes": sum(item.size for item in ordered),
        "confirmation_token": hashlib.sha256(encoded).hexdigest(),
    }
    return preview, ordered


def _validate_operation_data(data: object, stem: str) -> str | None:
    if not isinstance(data, dict):
        return "附件维护记录不是 JSON 对象。"
    if data.get("format") != OPERATION_FORMAT or data.get("version") != OPERATION_VERSION:
        return "附件维护记录格式或版本不受支持。"
    if data.get("id") != stem:
        return "附件维护记录编号与文件名不一致。"
    state = data.get("state")
    if not isinstance(state, str) or state not in ALL_STATES:
        return "附件维护记录状态无效。"
    if state in {"restoring", "recovery_incomplete"}:
        if data.get("restore_target_state") not in {"rolled_back", "restored"}:
            return "附件维护恢复目标状态无效。"
    targets = data.get("targets")
    if not isinstance(targets, list):
        return "附件维护记录 targets 不是列表。"
    for target in targets:
        if not isinstance(target, dict):
            return "附件维护记录目标项不是对象。"
        relative = target.get("relative_path")
        try:
            normalized = normalize_stored_name(relative)
        except AttachmentPathError:
            return "附件维护记录中的相对路径不安全。"
        if normalized != relative:
            return "附件维护记录中的相对路径不是规范形式。"
        status = target.get("status")
        if status not in TARGET_STATUSES:
            return "附件维护记录目标状态无效。"
        restore_status = target.get("restore_status")
        if restore_status is not None and restore_status not in RESTORE_STATUSES:
            return "附件维护记录恢复状态无效。"
        size = target.get("size")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            return "附件维护记录目标大小无效。"
        mtime_ns = target.get("mtime_ns")
        if not isinstance(mtime_ns, int) or isinstance(mtime_ns, bool):
            return "附件维护记录目标修改时间无效。"
        sha256 = target.get("sha256")
        if sha256 is not None and (not isinstance(sha256, str) or not _HEX64_RE.fullmatch(sha256)):
            return "附件维护记录目标校验值无效。"
    return None


def _load_operation_records(operations_dir: Path) -> tuple[list[_OperationRecord], list[PendingOperationSummary]]:
    records: list[_OperationRecord] = []
    unreadable: list[PendingOperationSummary] = []
    try:
        if operations_dir.is_symlink():
            unreadable.append(
                PendingOperationSummary(
                    operation_id="operations",
                    state="unreadable",
                    error="操作记录目录是符号链接，已拒绝读取。",
                )
            )
            return records, unreadable
        if not operations_dir.exists():
            return records, unreadable
        if not operations_dir.is_dir():
            unreadable.append(
                PendingOperationSummary(
                    operation_id="operations",
                    state="unreadable",
                    error="操作记录路径不是目录，无法读取。",
                )
            )
            return records, unreadable
        try:
            paths = sorted(operations_dir.iterdir(), key=lambda item: item.name)
        except OSError:
            unreadable.append(
                PendingOperationSummary(
                    operation_id="operations",
                    state="unreadable",
                    error="操作记录目录无法读取。",
                )
            )
            return records, unreadable
    except OSError:
        unreadable.append(
            PendingOperationSummary(
                operation_id="operations",
                state="unreadable",
                error="操作记录目录无法访问。",
            )
        )
        return records, unreadable

    for path in paths:
        if path.suffix != ".json":
            continue
        stem = path.stem
        try:
            if not OPERATION_ID_RE.fullmatch(stem):
                raise ValueError("invalid operation id")
            if path.is_symlink():
                raise ValueError("symlink")
            file_stat = path.stat()
            if not stat.S_ISREG(file_stat.st_mode) or file_stat.st_size > _MAX_OPERATION_FILE_BYTES:
                raise ValueError("invalid operation file")
            data = json.loads(path.read_text(encoding="utf-8"))
            validation_error = _validate_operation_data(data, stem)
            if validation_error is not None:
                raise ValueError(validation_error)
        except (OSError, ValueError, json.JSONDecodeError):
            unreadable.append(
                PendingOperationSummary(
                    operation_id=stem or "unknown",
                    state="unreadable",
                    error="附件维护记录无法读取或结构无效，未修改相关内容。",
                )
            )
            continue
        records.append(_OperationRecord(operation_id=stem, path=path, data=data))
    return records, unreadable


def _pending_summaries(
    records: Sequence[_OperationRecord],
    unreadable: Sequence[PendingOperationSummary],
) -> list[PendingOperationSummary]:
    pending = list(unreadable)
    for operation in records:
        data = operation.data
        state = data["state"]
        if state in PENDING_STATES:
            created_at = data.get("created_at")
            updated_at = data.get("updated_at")
            pending.append(
                PendingOperationSummary(
                    operation_id=operation.operation_id,
                    state=state,
                    created_at=created_at if isinstance(created_at, str) else None,
                    updated_at=updated_at if isinstance(updated_at, str) else None,
                )
            )
    pending.sort(key=lambda item: (item.operation_id, item.state))
    return pending


def _summarize_quarantine(
    config: MaintenanceConfig,
    records: Sequence[_OperationRecord],
    now: datetime,
) -> dict[str, Any]:
    totals = {"files": 0, "bytes": 0}
    by_operation: dict[str, list[int]] = {}
    quarantine_root = config.quarantine_dir
    if quarantine_root.exists() and not quarantine_root.is_symlink() and quarantine_root.is_dir():
        try:
            for dirpath, dirnames, filenames in os.walk(
                quarantine_root,
                topdown=True,
                followlinks=False,
                onerror=lambda _error: None,
            ):
                current = Path(dirpath)
                dirnames[:] = [name for name in dirnames if not (current / name).is_symlink()]
                for filename in filenames:
                    candidate = current / filename
                    try:
                        file_stat = os.lstat(candidate)
                    except OSError:
                        continue
                    if not stat.S_ISREG(file_stat.st_mode):
                        continue
                    totals["files"] += 1
                    totals["bytes"] += file_stat.st_size
                    try:
                        relative = candidate.relative_to(quarantine_root)
                    except ValueError:
                        continue
                    if len(relative.parts) >= 2:
                        counts = by_operation.setdefault(relative.parts[0], [0, 0])
                        counts[0] += 1
                        counts[1] += file_stat.st_size
        except OSError:
            pass

    expired_ids: list[str] = []
    expired_files = 0
    expired_bytes = 0
    for operation in records:
        data = operation.data
        if data["state"] not in TERMINAL_STATES:
            continue
        deadline = _parse_iso(data.get("quarantine_until"))
        if deadline is None or deadline > now:
            continue
        counts = by_operation.get(operation.operation_id)
        if not counts or counts[0] <= 0:
            continue
        expired_ids.append(operation.operation_id)
        expired_files += counts[0]
        expired_bytes += counts[1]

    return {
        "retention_days": config.quarantine_retention_days,
        "total_files": totals["files"],
        "total_bytes": totals["bytes"],
        "expired_files": expired_files,
        "expired_bytes": expired_bytes,
        "expired_operations": sorted(expired_ids),
    }


def _scan_attachment_storage(config: MaintenanceConfig) -> _ScanOutcome:
    root = config.attachment_root
    try:
        root_stat = os.lstat(root)
    except FileNotFoundError as exc:
        raise AttachmentMaintenanceError("attachment_root_missing", "附件根目录不存在，未创建任何目录。") from exc
    except OSError as exc:
        raise AttachmentMaintenanceError("attachment_root_inaccessible", "无法访问附件根目录。") from exc
    if stat.S_ISLNK(root_stat.st_mode) or not stat.S_ISDIR(root_stat.st_mode):
        raise AttachmentMaintenanceError("attachment_root_invalid", "附件根目录不是安全的真实目录。")

    references = _load_references(config.database)
    now = _utc_now()
    now_timestamp = time.time()
    accumulator = _ScanAccumulator()

    disk_files, disk_issue_keys, inaccessible_prefixes = _walk_attachment_root(root, accumulator)
    consumed = _classify_references(
        root,
        references,
        disk_files,
        disk_issue_keys,
        inaccessible_prefixes,
        accumulator,
    )
    _classify_remaining_files(
        disk_files,
        consumed,
        accumulator,
        scan_timestamp=now_timestamp,
        temp_grace_seconds=config.temp_grace_seconds,
    )

    issues = tuple(
        sorted(
            accumulator.issues,
            key=lambda item: (
                item.category,
                item.relative_path or "",
                item.reason_code,
                item.attachment_ids,
            ),
        )
    )
    preview, ordered_candidates = _build_preview(
        accumulator.candidates,
        temp_grace_seconds=config.temp_grace_seconds,
    )
    records, unreadable = _load_operation_records(config.operations_dir)
    pending = _pending_summaries(records, unreadable)
    quarantine_summary = _summarize_quarantine(config, records, now)
    summary = {
        "records": len(references),
        "unlinked_records": accumulator.unlinked_records,
        "files": accumulator.files,
        "bytes": accumulator.bytes,
        "categories": accumulator.categories,
        "temp_grace_seconds": config.temp_grace_seconds,
        "quarantine_retention_days": config.quarantine_retention_days,
    }
    result = AttachmentScanResult(
        scanned_at=_iso(now),
        database=str(config.database),
        attachment_root=str(root),
        maintenance_dir=str(config.maintenance_dir),
        summary=summary,
        issues=issues,
        cleanup_preview=preview,
        pending_operations=tuple(pending),
        pending_recovery=bool(pending),
        quarantine=quarantine_summary,
    )
    return _ScanOutcome(result=result, candidates=ordered_candidates)


def scan_attachment_storage(
    database: str | Path | None = None,
    *,
    attachment_root: str | Path | None = None,
    maintenance_dir: str | Path | None = None,
    temp_grace_seconds: int | None = None,
    retention_days: int | None = None,
) -> AttachmentScanResult:
    """Scan database records and disk files without modifying either."""
    config = resolve_maintenance_config(
        database,
        attachment_root=attachment_root,
        maintenance_dir=maintenance_dir,
        temp_grace_seconds=temp_grace_seconds,
        retention_days=retention_days,
    )
    return _scan_attachment_storage(config).result


@contextmanager
def _exclusive_operation_lock(config: MaintenanceConfig, lock_timeout: float | None) -> Iterator[None]:
    timeout = 30.0 if lock_timeout is None else float(lock_timeout)
    if timeout <= 0:
        raise AttachmentMaintenanceError("invalid_configuration", "锁等待时间必须大于 0。")
    try:
        with database_gate.write(timeout=timeout):
            with database_file_lock(config.database, exclusive=True, timeout=timeout):
                yield
    except DatabaseGateTimeout as exc:
        raise AttachmentMaintenanceError("database_busy", "数据库正被其他操作占用，未能执行附件维护。") from exc
    except DatabaseLockTimeout as exc:
        raise AttachmentMaintenanceError("database_locked", "附件数据库正被其他进程占用，未能执行附件维护。") from exc


def _target_record(target: dict[str, Any], *, include_restore: bool = False) -> dict[str, Any]:
    record = {
        "relative_path": target.get("relative_path"),
        "size": target.get("size"),
        "result": target.get("status"),
        "reason_code": target.get("reason_code"),
        "failure_code": target.get("failure_code"),
        "failure_reason": target.get("failure_reason"),
    }
    if include_restore:
        record["restore_status"] = target.get("restore_status")
        record["restore_failure_code"] = target.get("restore_failure_code")
        record["restore_failure_reason"] = target.get("restore_failure_reason")
    return record


def _cleanup_failures(targets: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    failures = []
    for target in targets:
        if target.get("status") == "failed":
            failures.append(
                {
                    "relative_path": target.get("relative_path"),
                    "reason_code": target.get("failure_code"),
                    "reason": target.get("failure_reason"),
                }
            )
    return failures


def _restore_failures(targets: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    failures = []
    for target in targets:
        if target.get("restore_status") == "failed":
            failures.append(
                {
                    "relative_path": target.get("relative_path"),
                    "reason_code": target.get("restore_failure_code"),
                    "reason": target.get("restore_failure_reason"),
                }
            )
    return failures


def _move_failure(exc: OSError) -> tuple[str, str]:
    error_number = getattr(exc, "errno", None)
    if error_number == errno.EXDEV:
        return "cross_device", "源文件与隔离目录不在同一磁盘卷，已保留现场。"
    if error_number in (errno.EACCES, errno.EPERM):
        return "access_denied", "没有移动文件的权限，已保留现场。"
    if error_number in (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)):
        return "storage_full", "磁盘空间不足，已保留现场。"
    if error_number == errno.ENOENT:
        return "source_missing", "源文件不存在，已保留现场。"
    if error_number == errno.EEXIST:
        return "quarantine_conflict", "隔离目标已存在，已保留现场。"
    return "move_failed", "移动文件失败，已保留现场。"


def _delete_failure(exc: OSError) -> tuple[str, str]:
    error_number = getattr(exc, "errno", None)
    if error_number in (errno.EACCES, errno.EPERM):
        return "access_denied", "没有删除权限，未删除该文件。"
    if error_number in (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)):
        return "storage_full", "磁盘或文件系统状态异常，未删除该文件。"
    if error_number == errno.EISDIR:
        return "not_regular_file", "目标是目录，未删除。"
    return "delete_failed", "删除隔离文件失败，未继续删除该文件。"


def _prepare_quarantine_destination(
    config: MaintenanceConfig,
    operation_id: str,
    relative_path: str,
) -> Path:
    combined = normalize_stored_name(f"{operation_id}/{relative_path}")
    root = _ensure_real_directory(config.quarantine_dir)
    destination = attachment_path(root, combined)
    destination.parent.mkdir(parents=True, exist_ok=True)
    return attachment_path(root, combined)


def cleanup_attachment_storage(
    database: str | Path | None = None,
    *,
    confirm_token: str,
    attachment_root: str | Path | None = None,
    maintenance_dir: str | Path | None = None,
    temp_grace_seconds: int | None = None,
    retention_days: int | None = None,
    lock_timeout: float | None = None,
) -> dict[str, Any]:
    """Quarantine unreferenced files after exact preview-token confirmation."""
    if not isinstance(confirm_token, str) or not confirm_token.strip():
        raise AttachmentMaintenanceError(
            "confirmation_required",
            "清理需要先执行只读扫描，并把清理预览中的 confirmation_token 作为 confirm_token 传入。",
        )
    config = resolve_maintenance_config(
        database,
        attachment_root=attachment_root,
        maintenance_dir=maintenance_dir,
        temp_grace_seconds=temp_grace_seconds,
        retention_days=retention_days,
    )
    token = confirm_token.strip().lower()

    with _exclusive_operation_lock(config, lock_timeout):
        outcome = _scan_attachment_storage(config)
        if outcome.result.pending_operations:
            raise AttachmentMaintenanceError(
                "pending_recovery",
                "存在未完成或无法读取的附件维护记录，请先恢复或排查后再清理。",
            )
        expected_token = outcome.result.cleanup_preview["confirmation_token"]
        if not hmac.compare_digest(token.encode("utf-8"), expected_token.encode("utf-8")):
            raise AttachmentMaintenanceError(
                "confirmation_mismatch",
                "清理确认令牌与当前扫描结果不一致；文件或数据库可能已经变化，请重新扫描。",
            )
        candidates = outcome.candidates
        if not candidates:
            LOGGER.info("附件清理检查完成：没有可清理对象")
            return {
                "status": "nothing_to_clean",
                "operation_id": None,
                "created_at": None,
                "completed_at": _now_iso(),
                "scan": outcome.result.summary,
                "targets": [],
                "quarantined_count": 0,
                "quarantined_bytes": 0,
                "failures": [],
                "pending_recovery": False,
                "history_recorded": False,
            }

        _ensure_real_directory(config.quarantine_dir)
        operations_dir = _ensure_real_directory(config.operations_dir)
        now = _utc_now()
        operation_id = now.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12]
        while (operations_dir / f"{operation_id}.json").exists():
            operation_id = now.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12]
        quarantine_until = _iso(now + timedelta(days=config.quarantine_retention_days))
        targets: list[dict[str, Any]] = [
            {
                "relative_path": candidate.relative_path,
                "size": candidate.size,
                "mtime_ns": candidate.mtime_ns,
                "sha256": None,
                "reason_code": candidate.reason_code,
                "reason": candidate.reason,
                "status": "pending",
                "failure_code": None,
                "failure_reason": None,
                "restore_status": None,
                "restore_failure_code": None,
                "restore_failure_reason": None,
                "purge_status": None,
                "purged_at": None,
                "purge_failure": None,
            }
            for candidate in candidates
        ]
        operation: dict[str, Any] = {
            "format": OPERATION_FORMAT,
            "version": OPERATION_VERSION,
            "id": operation_id,
            "created_at": _iso(now),
            "updated_at": _iso(now),
            "state": "in_progress",
            "database": str(config.database),
            "attachment_root": str(config.attachment_root),
            "scan": {"summary": outcome.result.summary},
            "targets": targets,
            "quarantine_until": quarantine_until,
            "pending_recovery": True,
        }
        journal_path = operations_dir / f"{operation_id}.json"
        _write_operation(journal_path, operation)
        LOGGER.info("附件隔离清理开始 operation_id=%s candidates=%d", operation_id, len(targets))

        moved_count = 0
        moved_bytes = 0
        for target in targets:
            relative = target["relative_path"]
            candidate_size = int(target["size"])
            candidate_mtime = int(target["mtime_ns"])
            failure: tuple[str, str] | None = None
            digest: str | None = None
            source: Path | None = None
            try:
                source = attachment_path(config.attachment_root, relative)
                current_stat = os.lstat(source)
            except (AttachmentPathError, RuntimeError):
                failure = ("unsafe_path", "待清理文件路径无法安全解析，已保留现场。")
            except FileNotFoundError:
                failure = ("source_missing", "待清理文件在清理前已不存在，已保留现场并记录。")
            except OSError:
                failure = ("metadata_unreadable", "无法读取待清理文件属性，已保留现场。")
            else:
                if not _is_regular_stat(current_stat):
                    failure = ("file_changed", "待清理路径不再是普通文件，已保留现场。")
                elif current_stat.st_size != candidate_size or current_stat.st_mtime_ns != candidate_mtime:
                    failure = ("file_changed", "待清理文件在扫描后发生变化，请重新扫描确认。")
                else:
                    try:
                        digest = _hash_file(source)
                        after_stat = os.lstat(source)
                    except FileNotFoundError:
                        failure = ("source_missing", "待清理文件在读取校验时消失，已保留现场。")
                    except OSError:
                        failure = ("file_unreadable", "无法读取待清理文件，已保留现场且不会清理。")
                    else:
                        if after_stat.st_size != candidate_size or after_stat.st_mtime_ns != candidate_mtime:
                            failure = ("file_changed", "待清理文件在读取校验时发生变化，请重新扫描确认。")

            if failure is None and digest is not None and source is not None:
                target["sha256"] = digest
                operation["updated_at"] = _now_iso()
                _write_operation(journal_path, operation)
                try:
                    destination = _prepare_quarantine_destination(config, operation_id, relative)
                    if _path_present_no_follow(destination):
                        raise FileExistsError(errno.EEXIST, "destination exists")
                    os.rename(source, destination)
                except AttachmentMaintenanceError as exc:
                    failure = (exc.code, exc.message)
                except (AttachmentPathError, RuntimeError):
                    failure = ("unsafe_path", "隔离路径无法安全创建，已保留现场。")
                except OSError as exc:
                    failure = _move_failure(exc)
                else:
                    target["status"] = "quarantined"
                    target["failure_code"] = None
                    target["failure_reason"] = None
                    moved_count += 1
                    moved_bytes += candidate_size

            if failure is not None:
                target["status"] = "failed"
                target["failure_code"] = failure[0]
                target["failure_reason"] = failure[1]
                LOGGER.warning(
                    "附件清理单项失败 operation_id=%s relative_path=%s reason=%s",
                    operation_id,
                    relative,
                    failure[0],
                )
            operation["updated_at"] = _now_iso()
            _write_operation(journal_path, operation)

        failed_count = len(targets) - moved_count
        final_state = "completed_with_failures" if failed_count else "completed"
        operation["state"] = final_state
        operation["pending_recovery"] = False
        operation["updated_at"] = _now_iso()
        _write_operation(journal_path, operation)

        failures = _cleanup_failures(targets)
        completed_at = _now_iso()
        history_record = {
            "timestamp": completed_at,
            "action": "cleanup",
            "operation_id": operation_id,
            "result": final_state,
            "scan": outcome.result.summary,
            "targets": [_target_record(target) for target in targets],
            "failures": failures,
            "pending_recovery": False,
        }
        history_recorded = _append_history_safe(config, history_record)
        LOGGER.info(
            "附件隔离清理完成 operation_id=%s state=%s quarantined=%d failed=%d",
            operation_id,
            final_state,
            moved_count,
            failed_count,
        )
        return {
            "status": final_state,
            "operation_id": operation_id,
            "created_at": operation["created_at"],
            "completed_at": completed_at,
            "scan": outcome.result.summary,
            "targets": [_target_record(target) for target in targets],
            "quarantined_count": moved_count,
            "quarantined_bytes": moved_bytes,
            "quarantine_directory": str(config.quarantine_dir / operation_id),
            "quarantine_until": quarantine_until,
            "failures": failures,
            "pending_recovery": False,
            "history_recorded": history_recorded,
        }


def _verify_file(path: Path, target: dict[str, Any]) -> tuple[bool, str | None]:
    sha256 = target.get("sha256")
    size = target.get("size")
    if not isinstance(sha256, str) or not _HEX64_RE.fullmatch(sha256):
        return False, "checksum_missing"
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        return False, "record_invalid"
    file_stat = os.lstat(path)
    if not _is_regular_stat(file_stat):
        return False, "not_regular_file"
    if file_stat.st_size != size:
        return False, "size_mismatch"
    digest = _hash_file(path)
    if not hmac.compare_digest(digest.lower(), sha256.lower()):
        return False, "sha256_mismatch"
    return True, None


def _describe_verify_failure(reason_code: str | None) -> str:
    messages = {
        "checksum_missing": "清理记录缺少文件校验值，无法验证内容，已保留现场。",
        "record_invalid": "清理记录中的文件大小无效，无法验证内容，已保留现场。",
        "not_regular_file": "目标路径不是普通文件，已保留现场。",
        "size_mismatch": "文件大小与清理记录不一致，已保留现场。",
        "sha256_mismatch": "文件内容 SHA256 与清理记录不一致，已保留现场。",
    }
    return messages.get(reason_code or "", "文件校验失败，已保留现场。")


def _set_restore_result(
    target: dict[str, Any],
    status: str,
    *,
    failure_code: str | None = None,
    failure_reason: str | None = None,
) -> None:
    target["restore_status"] = status
    target["restore_failure_code"] = failure_code
    target["restore_failure_reason"] = failure_reason


def _prune_empty_quarantine_dirs(config: MaintenanceConfig, operation_id: str) -> None:
    if not OPERATION_ID_RE.fullmatch(operation_id):
        return
    base = config.quarantine_dir / operation_id
    if base.is_symlink() or not base.is_dir():
        return
    try:
        for dirpath, _dirnames, _filenames in os.walk(base, topdown=False, followlinks=False):
            directory = Path(dirpath)
            try:
                if directory.is_symlink():
                    continue
                directory.rmdir()
            except OSError:
                pass
    except OSError:
        return


def _restore_operation(
    config: MaintenanceConfig,
    operation: _OperationRecord,
    *,
    target_state: str | None = None,
) -> dict[str, Any]:
    data = operation.data
    previous_state = data["state"]
    if previous_state in {"rolled_back", "restored"}:
        raise AttachmentMaintenanceError("already_restored", "该附件维护操作已经恢复，无需重复执行。")
    if target_state is None:
        if previous_state == "in_progress":
            target_state = "rolled_back"
        elif previous_state in {"restoring", "recovery_incomplete"}:
            stored_target = data.get("restore_target_state")
            target_state = stored_target if stored_target in {"rolled_back", "restored"} else "rolled_back"
        else:
            target_state = "restored"
    if target_state not in {"rolled_back", "restored"}:
        raise AttachmentMaintenanceError("invalid_configuration", "附件维护恢复目标状态无效。")

    now = _utc_now()
    data["restore_target_state"] = target_state
    data["state"] = "restoring"
    if not data.get("restore_started_at"):
        data["restore_started_at"] = _iso(now)
    data["pending_recovery"] = True
    data["updated_at"] = _iso(now)
    _write_operation(operation.path, data)
    LOGGER.info(
        "附件维护恢复开始 operation_id=%s mode=%s",
        operation.operation_id,
        target_state,
    )

    targets = data["targets"]
    for target in targets:
        relative = target["relative_path"]
        try:
            source = attachment_path(config.attachment_root, relative)
            quarantine_path = attachment_path(
                config.quarantine_dir,
                f"{operation.operation_id}/{relative}",
            )
        except (AttachmentPathError, RuntimeError, OSError):
            _set_restore_result(
                target,
                "failed",
                failure_code="unsafe_path",
                failure_reason="附件恢复路径无法安全解析，已保留现场。",
            )
            data["updated_at"] = _now_iso()
            _write_operation(operation.path, data)
            continue

        source_stat, source_error = _lstat_optional(source)
        quarantine_stat, quarantine_error = _lstat_optional(quarantine_path)
        if source_error or quarantine_error:
            _set_restore_result(
                target,
                "failed",
                failure_code="inspect_failed",
                failure_reason="无法检查源文件或隔离文件状态，已保留现场。",
            )
            data["updated_at"] = _now_iso()
            _write_operation(operation.path, data)
            continue

        source_exists = source_stat is not None
        quarantine_exists = quarantine_stat is not None

        if source_exists and quarantine_exists:
            _set_restore_result(
                target,
                "failed",
                failure_code="both_exist",
                failure_reason="源文件与隔离文件同时存在，未覆盖任何文件，已保留现场。",
            )
        elif source_exists:
            status_before = target.get("status")
            restore_before = target.get("restore_status")
            if status_before not in {"quarantined"} and restore_before not in {"restoring", "restored"}:
                _set_restore_result(target, "unchanged")
            else:
                if not _is_regular_stat(source_stat):
                    _set_restore_result(
                        target,
                        "failed",
                        failure_code="not_regular_file",
                        failure_reason="源位置不是普通文件，无法验证恢复结果，已保留现场。",
                    )
                else:
                    try:
                        matched, reason = _verify_file(source, target)
                    except OSError:
                        _set_restore_result(
                            target,
                            "failed",
                            failure_code="file_unreadable",
                            failure_reason="无法读取源位置文件进行恢复校验，已保留现场。",
                        )
                    else:
                        if matched:
                            _set_restore_result(target, "restored")
                        else:
                            _set_restore_result(
                                target,
                                "failed",
                                failure_code=reason or "source_mismatch",
                                failure_reason=_describe_verify_failure(reason),
                            )
        elif quarantine_exists:
            if not _is_regular_stat(quarantine_stat):
                _set_restore_result(
                    target,
                    "failed",
                    failure_code="quarantine_not_regular",
                    failure_reason="隔离路径不是普通文件，未移动任何文件。",
                )
            else:
                try:
                    matched, reason = _verify_file(quarantine_path, target)
                except OSError:
                    _set_restore_result(
                        target,
                        "failed",
                        failure_code="quarantine_unreadable",
                        failure_reason="无法读取隔离文件进行恢复校验，已保留现场。",
                    )
                else:
                    if not matched:
                        _set_restore_result(
                            target,
                            "failed",
                            failure_code=reason or "quarantine_mismatch",
                            failure_reason=_describe_verify_failure(reason),
                        )
                    else:
                        destination_error: tuple[str, str] | None = None
                        try:
                            restored_root = ensure_attachment_root(config.attachment_root)
                            source = attachment_path(restored_root, relative)
                            source.parent.mkdir(parents=True, exist_ok=True)
                            source = attachment_path(restored_root, relative)
                        except (AttachmentPathError, RuntimeError, OSError):
                            destination_error = (
                                "restore_destination_unusable",
                                "附件恢复目标目录不可用，已保留隔离文件。",
                            )
                        if destination_error is None:
                            existing_stat, existing_error = _lstat_optional(source)
                            if existing_error:
                                destination_error = (
                                    "inspect_failed",
                                    "无法检查恢复目标位置，已保留隔离文件。",
                                )
                            elif existing_stat is not None:
                                destination_error = (
                                    "both_exist",
                                    "恢复目标位置已有文件，未覆盖，已保留隔离文件。",
                                )
                        if destination_error is None:
                            _set_restore_result(target, "restoring")
                            data["updated_at"] = _now_iso()
                            _write_operation(operation.path, data)
                            try:
                                os.rename(quarantine_path, source)
                            except OSError as exc:
                                code, message = _move_failure(exc)
                                _set_restore_result(
                                    target,
                                    "failed",
                                    failure_code=code,
                                    failure_reason=message,
                                )
                            else:
                                _set_restore_result(target, "restored")
                        else:
                            _set_restore_result(
                                target,
                                "failed",
                                failure_code=destination_error[0],
                                failure_reason=destination_error[1],
                            )
        else:
            _set_restore_result(
                target,
                "failed",
                failure_code="source_and_quarantine_missing",
                failure_reason="源文件与隔离文件均不存在，状态不明确，已保留记录。",
            )

        data["updated_at"] = _now_iso()
        _write_operation(operation.path, data)

    failures = _restore_failures(targets)
    if failures:
        final_state = "recovery_incomplete"
        pending_recovery = True
    else:
        final_state = target_state
        pending_recovery = False
    data["state"] = final_state
    data["pending_recovery"] = pending_recovery
    data["updated_at"] = _now_iso()
    _write_operation(operation.path, data)
    if not pending_recovery:
        _prune_empty_quarantine_dirs(config, operation.operation_id)

    completed_at = _now_iso()
    action = "recover" if target_state == "rolled_back" else "restore"
    scan_summary = data.get("scan", {}).get("summary", {}) if isinstance(data.get("scan"), dict) else {}
    history_record = {
        "timestamp": completed_at,
        "action": action,
        "operation_id": operation.operation_id,
        "result": final_state,
        "scan": scan_summary,
        "targets": [_target_record(target, include_restore=True) for target in targets],
        "failures": failures,
        "pending_recovery": pending_recovery,
    }
    history_recorded = _append_history_safe(config, history_record)
    LOGGER.info(
        "附件维护恢复结束 operation_id=%s state=%s pending_recovery=%s failures=%d",
        operation.operation_id,
        final_state,
        pending_recovery,
        len(failures),
    )
    return {
        "status": final_state,
        "operation_id": operation.operation_id,
        "mode": target_state,
        "completed_at": completed_at,
        "targets": [_target_record(target, include_restore=True) for target in targets],
        "failures": failures,
        "pending_recovery": pending_recovery,
        "history_recorded": history_recorded,
    }


def recover_attachment_operations(
    database: str | Path | None = None,
    *,
    confirm: bool = False,
    attachment_root: str | Path | None = None,
    maintenance_dir: str | Path | None = None,
    lock_timeout: float | None = None,
) -> dict[str, Any]:
    """Restore incomplete maintenance operations after explicit confirmation."""
    if confirm is not True:
        raise AttachmentMaintenanceError(
            "confirmation_required",
            "恢复未完成的附件维护操作需要明确确认（confirm=True 或 --confirm RECOVER）。",
        )
    config = resolve_maintenance_config(
        database,
        attachment_root=attachment_root,
        maintenance_dir=maintenance_dir,
    )
    with _exclusive_operation_lock(config, lock_timeout):
        records, unreadable = _load_operation_records(config.operations_dir)
        pending = [operation for operation in records if operation.data["state"] in PENDING_STATES]
        errors: list[dict[str, Any]] = []
        for item in unreadable:
            errors.append(
                {
                    "operation_id": item.operation_id,
                    "reason_code": "journal_unreadable",
                    "reason": item.error or "附件维护记录无法读取或结构无效。",
                }
            )
        if not pending and not unreadable:
            return {
                "status": "nothing_to_recover",
                "operations": [],
                "errors": [],
                "pending_recovery": False,
            }
        results: list[dict[str, Any]] = []
        for operation in pending:
            try:
                result = _restore_operation(config, operation)
            except (AttachmentMaintenanceError, OSError):
                errors.append(
                    {
                        "operation_id": operation.operation_id,
                        "reason_code": "recovery_failed",
                        "reason": "恢复过程未能完成，操作记录保持待恢复状态。",
                    }
                )
                continue
            results.append(result)
            for failure in result["failures"]:
                errors.append({"operation_id": operation.operation_id, **failure})
        records_after, unreadable_after = _load_operation_records(config.operations_dir)
        pending_after = _pending_summaries(records_after, unreadable_after)
        pending_recovery = bool(pending_after)
        if not pending_recovery and not errors:
            status = "completed"
        elif results:
            status = "partial_failure"
        else:
            status = "failed"
        return {
            "status": status,
            "operations": results,
            "errors": errors,
            "pending_operations": [item.as_dict() for item in pending_after],
            "pending_recovery": pending_recovery,
        }


def restore_attachment_operation(
    database: str | Path | None = None,
    operation_id: str = "",
    *,
    confirm: bool = False,
    attachment_root: str | Path | None = None,
    maintenance_dir: str | Path | None = None,
    lock_timeout: float | None = None,
) -> dict[str, Any]:
    """Restore quarantined files for one completed or interrupted operation."""
    if confirm is not True:
        raise AttachmentMaintenanceError(
            "confirmation_required",
            "恢复隔离文件需要明确确认（confirm=True 或 --confirm RESTORE）。",
        )
    if not isinstance(operation_id, str) or not OPERATION_ID_RE.fullmatch(operation_id):
        raise AttachmentMaintenanceError("invalid_operation_id", "附件维护操作编号无效。")
    config = resolve_maintenance_config(
        database,
        attachment_root=attachment_root,
        maintenance_dir=maintenance_dir,
    )
    with _exclusive_operation_lock(config, lock_timeout):
        records, unreadable = _load_operation_records(config.operations_dir)
        operation = next((item for item in records if item.operation_id == operation_id), None)
        if operation is None:
            if any(item.operation_id == operation_id for item in unreadable):
                raise AttachmentMaintenanceError(
                    "operation_unreadable",
                    "该附件维护记录无法读取或结构无效，未修改任何文件。",
                )
            raise AttachmentMaintenanceError("operation_not_found", "未找到指定的附件维护操作记录。")
        if operation.data["state"] in {"rolled_back", "restored"}:
            raise AttachmentMaintenanceError("already_restored", "该附件维护操作已经恢复，无需重复执行。")
        return _restore_operation(config, operation)


def purge_expired_quarantine(
    database: str | Path | None = None,
    *,
    confirm: bool = False,
    attachment_root: str | Path | None = None,
    maintenance_dir: str | Path | None = None,
    lock_timeout: float | None = None,
) -> dict[str, Any]:
    """Permanently remove verified quarantine files past their retention deadline."""
    if confirm is not True:
        raise AttachmentMaintenanceError(
            "confirmation_required",
            "永久删除已过期的隔离文件需要明确确认（confirm=True 或 --confirm PURGE-EXPIRED）。",
        )
    config = resolve_maintenance_config(
        database,
        attachment_root=attachment_root,
        maintenance_dir=maintenance_dir,
    )
    with _exclusive_operation_lock(config, lock_timeout):
        records, unreadable = _load_operation_records(config.operations_dir)
        if unreadable:
            raise AttachmentMaintenanceError(
                "journal_unreadable",
                "存在无法读取的附件维护记录，已停止清理隔离文件。",
            )
        if any(operation.data["state"] in PENDING_STATES for operation in records):
            raise AttachmentMaintenanceError(
                "pending_recovery",
                "存在待恢复的附件维护操作，请先执行恢复或排查，再清理已过期隔离文件。",
            )
        now = _utc_now()
        operation_results: list[dict[str, Any]] = []
        all_failures: list[dict[str, Any]] = []
        history_targets: list[dict[str, Any]] = []
        deleted_count = 0
        deleted_bytes = 0

        for operation in records:
            data = operation.data
            if data["state"] not in {"completed", "completed_with_failures"}:
                continue
            deadline = _parse_iso(data.get("quarantine_until"))
            if deadline is None or deadline > now:
                continue
            operation_deleted: list[dict[str, Any]] = []
            operation_failures: list[dict[str, Any]] = []
            changed = False
            for target in data["targets"]:
                if target.get("status") != "quarantined":
                    continue
                if target.get("purge_status") in {"deleted", "missing"}:
                    continue
                relative = target["relative_path"]
                failure: tuple[str, str] | None = None
                try:
                    quarantine_path = attachment_path(
                        config.quarantine_dir,
                        f"{operation.operation_id}/{relative}",
                    )
                except (AttachmentPathError, RuntimeError, OSError):
                    failure = ("unsafe_path", "隔离路径无法安全解析，未删除任何文件。")
                else:
                    quarantine_stat, inspect_error = _lstat_optional(quarantine_path)
                    if inspect_error:
                        failure = ("inspect_failed", "无法检查隔离文件，未删除该文件。")
                    elif quarantine_stat is None:
                        target["purge_status"] = "missing"
                        target["purged_at"] = _now_iso()
                        target["purge_failure"] = "隔离目录中未找到该文件。"
                        changed = True
                        operation_failures.append(
                            {
                                "relative_path": relative,
                                "reason_code": "quarantine_missing",
                                "reason": target["purge_failure"],
                            }
                        )
                        continue
                    elif not _is_regular_stat(quarantine_stat):
                        failure = ("not_regular_file", "隔离路径不是普通文件，未删除该文件。")
                    else:
                        try:
                            matched, reason = _verify_file(quarantine_path, target)
                        except OSError:
                            failure = ("file_unreadable", "无法读取隔离文件进行校验，未删除该文件。")
                        else:
                            if not matched:
                                failure = (
                                    reason or "checksum_mismatch",
                                    _describe_verify_failure(reason),
                                )
                            else:
                                try:
                                    os.unlink(quarantine_path)
                                except OSError as exc:
                                    failure = _delete_failure(exc)
                                else:
                                    target["purge_status"] = "deleted"
                                    target["purged_at"] = _now_iso()
                                    target["purge_failure"] = None
                                    changed = True
                                    deleted_bytes += int(target["size"])
                                    deleted_count += 1
                                    deleted_record = {
                                        "operation_id": operation.operation_id,
                                        "relative_path": relative,
                                        "size": target["size"],
                                        "result": "deleted",
                                        "failure_reason": None,
                                    }
                                    operation_deleted.append(deleted_record)
                                    history_targets.append(deleted_record)
                if failure is not None:
                    target["purge_status"] = "failed"
                    target["purge_failure"] = failure[1]
                    changed = True
                    failure_record = {
                        "relative_path": relative,
                        "reason_code": failure[0],
                        "reason": failure[1],
                    }
                    operation_failures.append(failure_record)
                    history_targets.append(
                        {
                            "operation_id": operation.operation_id,
                            "relative_path": relative,
                            "size": target.get("size"),
                            "result": "failed",
                            "failure_reason": failure[1],
                        }
                    )
                data["updated_at"] = _now_iso()
                _write_operation(operation.path, data)

            if changed:
                _prune_empty_quarantine_dirs(config, operation.operation_id)
                if operation_deleted or operation_failures:
                    operation_results.append(
                        {
                            "operation_id": operation.operation_id,
                            "deleted": operation_deleted,
                            "failures": operation_failures,
                        }
                    )
                    all_failures.extend(
                        {"operation_id": operation.operation_id, **item}
                        for item in operation_failures
                    )

        if not operation_results:
            return {
                "status": "nothing_to_purge",
                "operations": [],
                "deleted_count": 0,
                "deleted_bytes": 0,
                "failures": [],
                "pending_recovery": False,
                "history_recorded": False,
            }
        status = "completed" if not all_failures else "partial_failure"
        history_record = {
            "timestamp": _now_iso(),
            "action": "purge",
            "operation_ids": [item["operation_id"] for item in operation_results],
            "result": status,
            "targets": history_targets,
            "failures": all_failures,
            "pending_recovery": False,
        }
        history_recorded = _append_history_safe(config, history_record)
        LOGGER.info(
            "附件隔离文件到期清理结束 status=%s deleted=%d failed=%d",
            status,
            deleted_count,
            len(all_failures),
        )
        return {
            "status": status,
            "operations": operation_results,
            "deleted_count": deleted_count,
            "deleted_bytes": deleted_bytes,
            "failures": all_failures,
            "pending_recovery": False,
            "history_recorded": history_recorded,
        }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.v2.attachment_maintenance",
        description="附件存储一致性扫描、隔离清理、异常恢复与到期隔离文件清理（默认不会自动删除任何用户文件）。",
    )
    parser.add_argument(
        "--database",
        default=None,
        help="SQLite 数据库路径或 sqlite URL；默认读取 HEPHAESTUS_DATABASE_URL，再退回 data/hephaestus.db。",
    )
    parser.add_argument("--attachment-dir", default=None, help="附件根目录；默认使用环境变量或数据库旁边的 attachments。")
    parser.add_argument("--maintenance-dir", default=None, help="维护目录，必须位于附件根目录之外。")
    parser.add_argument("--lock-timeout", type=float, default=None, help="写操作等待数据库锁的秒数，默认 30。")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("scan", help="只读扫描附件记录与磁盘文件，不创建目录、不移动或删除文件。")

    clean_parser = subparsers.add_parser("clean", help="凭扫描预览中的确认令牌把可清理文件移入隔离区。")
    clean_parser.add_argument("--confirm", required=True, metavar="TOKEN", help="scan 输出的 cleanup_preview.confirmation_token。")

    recover_parser = subparsers.add_parser("recover", help="恢复被中断的清理操作（移回隔离文件）。")
    recover_parser.add_argument("--confirm", required=True, metavar="RECOVER", help="必须为 RECOVER。")

    restore_parser = subparsers.add_parser("restore", help="恢复指定操作中仍在隔离区的文件。")
    restore_parser.add_argument("--operation-id", required=True, metavar="ID", help="附件维护操作编号。")
    restore_parser.add_argument("--confirm", required=True, metavar="RESTORE", help="必须为 RESTORE。")

    purge_parser = subparsers.add_parser("purge", help="永久删除已超过隔离保留期的已校验隔离文件。")
    purge_parser.add_argument("--confirm", required=True, metavar="PURGE-EXPIRED", help="必须为 PURGE-EXPIRED。")
    return parser


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    database = args.database if args.database is not None else os.environ.get("HEPHAESTUS_DATABASE_URL") or "data/hephaestus.db"
    common = {
        "attachment_root": args.attachment_dir,
        "maintenance_dir": args.maintenance_dir,
    }
    try:
        if args.command == "scan":
            result = scan_attachment_storage(database, **common)
            _print_json({"ok": True, "command": "scan", "result": result.as_dict()})
            return 0
        if args.command == "clean":
            result = cleanup_attachment_storage(
                database,
                confirm_token=args.confirm,
                lock_timeout=args.lock_timeout,
                **common,
            )
            ok = result.get("status") in {"completed", "nothing_to_clean"}
            _print_json({"ok": ok, "command": "clean", "result": result})
            return 0 if ok else 1
        if args.command == "recover":
            if args.confirm != "RECOVER":
                raise AttachmentMaintenanceError(
                    "confirmation_mismatch",
                    "恢复需要提供 --confirm RECOVER。",
                )
            result = recover_attachment_operations(
                database,
                confirm=True,
                lock_timeout=args.lock_timeout,
                **common,
            )
            ok = result.get("status") in {"completed", "nothing_to_recover"}
            _print_json({"ok": ok, "command": "recover", "result": result})
            return 0 if ok else 1
        if args.command == "restore":
            if args.confirm != "RESTORE":
                raise AttachmentMaintenanceError(
                    "confirmation_mismatch",
                    "恢复隔离文件需要提供 --confirm RESTORE。",
                )
            result = restore_attachment_operation(
                database,
                args.operation_id,
                confirm=True,
                lock_timeout=args.lock_timeout,
                **common,
            )
            ok = result.get("pending_recovery") is False
            _print_json({"ok": ok, "command": "restore", "result": result})
            return 0 if ok else 1
        if args.command == "purge":
            if args.confirm != "PURGE-EXPIRED":
                raise AttachmentMaintenanceError(
                    "confirmation_mismatch",
                    "永久删除已过期隔离文件需要提供 --confirm PURGE-EXPIRED。",
                )
            result = purge_expired_quarantine(
                database,
                confirm=True,
                lock_timeout=args.lock_timeout,
                **common,
            )
            ok = result.get("status") in {"completed", "nothing_to_purge"}
            _print_json({"ok": ok, "command": "purge", "result": result})
            return 0 if ok else 1
        raise AttachmentMaintenanceError("invalid_command", "不支持的附件维护命令。")
    except AttachmentMaintenanceError as exc:
        _print_json(
            {
                "ok": False,
                "command": args.command,
                "error": {"code": exc.code, "message": exc.message},
            }
        )
        return 1
    except (OSError, sqlite3.Error):
        _print_json(
            {
                "ok": False,
                "command": args.command,
                "error": {
                    "code": "maintenance_failed",
                    "message": "附件维护操作未能完成，请检查数据目录权限和磁盘状态，未继续执行。",
                },
            }
        )
        return 1
    except Exception as exc:  # noqa: BLE001 - CLI converts unexpected failures to JSON without leaking details
        _print_json(
            {
                "ok": False,
                "command": args.command,
                "error": {
                    "code": "unexpected_error",
                    "message": f"附件维护操作发生未预期错误（{type(exc).__name__}），未继续执行。",
                },
            }
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
