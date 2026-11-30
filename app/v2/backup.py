"""Operational SQLite backup and restore for the user database.

The migration helpers in :mod:`app.v2.migrate` protect a migration run.  This
module is the user-facing counterpart: timestamped backups, integrity
preflight, a safety copy of the current database, and an atomic restore.

Safety rules:
* the source database is opened read-only;
* a backup is written to `.partial`, verified with `PRAGMA integrity_check`,
  and only then renamed into place;
* restore verifies the backup before touching the target;
* the current target is copied to `backups/pre-restore-*.db` first;
* restore is staged in the target directory and swapped with
  `os.replace`, so a failure leaves the original target untouched.
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SQLITE_HEADER = b"SQLite format 3\x00"
DEFAULT_BACKUP_PREFIX = "hephaestus"
BACKUP_DIR_ENV = "HEPHAESTUS_BACKUP_DIR"


class BackupError(RuntimeError):
    """A backup/restore failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class DatabaseInfo:
    path: str
    size: int
    sha256: str
    integrity: str
    tables: tuple[str, ...]
    note_count: int | None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BackupResult:
    source: str
    destination: str
    safety_backup: str | None
    size: int
    sha256: str
    integrity: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _connect(path: str | Path, *, readonly: bool = True, timeout: float = 5.0) -> sqlite3.Connection:
    resolved = Path(path).resolve().as_posix()
    if readonly:
        return sqlite3.connect(f"file:{resolved}?mode=ro", uri=True, timeout=timeout)
    return sqlite3.connect(resolved, timeout=timeout)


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
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    return tuple(str(row[0]) for row in rows)


def _count_notes(conn: sqlite3.Connection, tables: tuple[str, ...]) -> int | None:
    for table in ("notes", "v2_notes"):
        if table in tables:
            try:
                row = conn.execute(f"SELECT count(*) FROM {table}").fetchone()
                return int(row[0]) if row else 0
            except sqlite3.DatabaseError:
                return None
    return None


def inspect_database(path: str | Path) -> DatabaseInfo:
    """Verify that *path* is a readable SQLite database and return metadata."""
    target = Path(path)
    if not target.is_file():
        raise BackupError("database_missing", f"数据库不存在: {target}")
    if not _is_sqlite_header(target):
        raise BackupError("corrupt_database", f"不是有效的 SQLite 数据库: {target}")
    try:
        conn = _connect(target, readonly=True)
    except sqlite3.Error as exc:
        raise BackupError("database_unreadable", f"无法只读打开数据库: {exc}") from exc
    try:
        integrity = _integrity(conn)
        if integrity != "ok":
            raise BackupError(
                "corrupt_database", f"数据库完整性检查失败: {integrity}"
            )
        tables = _table_names(conn)
        return DatabaseInfo(
            path=str(target),
            size=target.stat().st_size,
            sha256=sha256_file(target),
            integrity=integrity,
            tables=tables,
            note_count=_count_notes(conn, tables),
        )
    except BackupError:
        raise
    except sqlite3.Error as exc:
        raise BackupError("corrupt_database", f"数据库读取失败: {exc}") from exc
    finally:
        conn.close()


def default_backup_dir(database_path: str | Path) -> Path:
    override = os.environ.get(BACKUP_DIR_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    return Path(database_path).expanduser().resolve().parent / "backups"


def _unique_path(directory: Path, prefix: str, *, suffix: str = ".db") -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    candidate = directory / f"{prefix}-{stamp}{suffix}"
    index = 1
    while candidate.exists() or candidate.with_name(candidate.name + ".partial").exists():
        candidate = directory / f"{prefix}-{stamp}-{index}{suffix}"
        index += 1
    return candidate


def _copy_database(source: Path, destination: Path) -> None:
    source_conn = _connect(source, readonly=True)
    dest_conn = sqlite3.connect(destination.as_posix(), timeout=5.0)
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


def create_backup(
    source: str | Path,
    backup_dir: str | Path | None = None,
    *,
    prefix: str = DEFAULT_BACKUP_PREFIX,
) -> BackupResult:
    """Create a verified timestamped backup of *source*.

    The final backup name is only created after the temporary copy passed the
    integrity check.  A failure leaves the source and any existing backups
    untouched, and removes the partial file.
    """
    source_path = Path(source)
    inspect_database(source_path)  # fail before creating directories/files
    directory = Path(backup_dir) if backup_dir is not None else default_backup_dir(source_path)
    directory.mkdir(parents=True, exist_ok=True)
    final = _unique_path(directory, prefix)
    partial = final.with_name(final.name + ".partial")
    try:
        _copy_database(source_path, partial)
        _fsync(partial)
        info = inspect_database(partial)
        _replace_file(partial, final)
        info = inspect_database(final)
        return BackupResult(
            source=str(source_path),
            destination=str(final),
            safety_backup=None,
            size=info.size,
            sha256=info.sha256,
            integrity=info.integrity,
        )
    except BackupError:
        raise
    except OSError as exc:
        raise BackupError(_os_error_code(exc), f"备份失败: {exc}") from exc
    except sqlite3.Error as exc:
        raise BackupError(_sqlite_error_code(exc), f"备份失败: {exc}") from exc
    finally:
        _cleanup(partial)


def restore_backup(
    backup: str | Path,
    target: str | Path,
    *,
    safety_backup: bool = True,
    backup_dir: str | Path | None = None,
) -> BackupResult:
    """Restore *backup* into *target* through a verified temporary copy.

    The target is first copied to a timestamped `pre-restore-*.db` file.  The
    restore copy is verified before `os.replace`; any error before that point
    leaves the original target untouched.
    """
    backup_path = Path(backup)
    target_path = Path(target)
    inspect_database(backup_path)  # preflight: reject missing/corrupt backups
    target_path.parent.mkdir(parents=True, exist_ok=True)

    safety_path: Path | None = None
    if safety_backup and target_path.exists():
        directory = (
            Path(backup_dir) if backup_dir is not None else default_backup_dir(target_path)
        )
        directory.mkdir(parents=True, exist_ok=True)
        safety_path = _unique_path(directory, "pre-restore")
        try:
            _copy_file(target_path, safety_path)
            _fsync(safety_path)
        except OSError as exc:
            _cleanup(safety_path)
            raise BackupError(_os_error_code(exc), f"原数据库备份失败: {exc}") from exc

    temp = target_path.with_name(f".{target_path.name}.restore-{uuid.uuid4().hex}.tmp")
    try:
        _copy_database(backup_path, temp)
        _fsync(temp)
        inspect_database(temp)
        _replace_file(temp, target_path)
        info = inspect_database(target_path)
        return BackupResult(
            source=str(backup_path),
            destination=str(target_path),
            safety_backup=str(safety_path) if safety_path else None,
            size=info.size,
            sha256=info.sha256,
            integrity=info.integrity,
        )
    except BackupError:
        raise
    except OSError as exc:
        raise BackupError(_os_error_code(exc), f"恢复失败: {exc}") from exc
    except sqlite3.Error as exc:
        raise BackupError(_sqlite_error_code(exc), f"恢复失败: {exc}") from exc
    finally:
        _cleanup(temp)


def list_backups(backup_dir: str | Path) -> list[Path]:
    directory = Path(backup_dir)
    if not directory.is_dir():
        return []
    return sorted(
        (item for item in directory.glob("*.db") if item.is_file()),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Hephaestus SQLite backup and restore")
    sub = parser.add_subparsers(dest="command", required=True)
    backup = sub.add_parser("backup", help="create a verified backup")
    backup.add_argument("--db", required=True)
    backup.add_argument("--dir", default=None)
    verify = sub.add_parser("verify", help="verify a database file")
    verify.add_argument("path")
    restore = sub.add_parser("restore", help="restore a backup")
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
            result = inspect_database(args.path)
        else:
            result = restore_backup(args.backup, args.db, backup_dir=args.dir)
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
        return 0
    except BackupError as exc:
        print(json.dumps({"ok": False, "code": exc.code, "message": exc.message}, ensure_ascii=False))
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
