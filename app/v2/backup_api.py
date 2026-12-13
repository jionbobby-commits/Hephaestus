"""Minimal user-facing backup endpoints for the V2 API.

The endpoints do not create a backup centre.  They expose the existing,
verified core so a desktop user can create, inspect and (in the single-instance
desktop process) restore a snapshot.  Restore is deliberately unavailable in
web mode: another browser or process could still be writing the same file.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.engine import make_url

from app import database
from app.db_gate import DatabaseGateTimeout, database_gate
from app.v2 import backup as backup_core
from app.v2.backup import BackupError, RestoreError

router = APIRouter(prefix="/backup", tags=["V2 备份"])

DESKTOP_ENV = "HEPHAESTUS_DESKTOP"
_CONFIRM_WORD = "RESTORE"


class BackupNameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)


class RestoreRequest(BackupNameRequest):
    confirm: str = Field(min_length=1, max_length=16)


def database_path() -> Path:
    """Return the SQLite file used by the running application."""
    url = make_url(database.DATABASE_URL)
    if url.get_backend_name() != "sqlite" or not url.database:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="当前数据源不是本地 SQLite，无法使用文件备份。",
        )
    if url.database == ":memory:":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="内存数据库没有可备份的文件。",
        )
    return Path(url.database).expanduser().resolve()


def backup_directory() -> Path:
    return backup_core.default_backup_dir(database_path())


def _resolve_backup(name: str) -> tuple[Path, Path]:
    """Resolve only a plain .db basename inside the managed backup directory.

    The manifest is never accepted as a user-supplied path, and no directory
    component from the request is trusted.
    """
    stripped = name.strip()
    if (
        not stripped
        or stripped != name
        or "/" in stripped
        or "\\" in stripped
        or stripped.startswith(".")
        or not stripped.endswith(".db")
        or len(stripped) > 160
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="备份名称无效；只能使用备份目录内的 .db 文件名。",
        )
    directory = backup_directory()
    candidate = directory / stripped
    try:
        if candidate.parent.resolve() != directory.resolve():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="备份路径越界，已拒绝。",
            )
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="备份目录不可访问。",
        ) from exc
    if candidate.is_symlink():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="拒绝操作符号链接备份。",
        )
    if not candidate.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="备份不存在。",
        )
    return candidate, directory


def _http_error(exc: BackupError) -> HTTPException:
    if exc.code == "database_locked":
        code = status.HTTP_409_CONFLICT
    elif exc.code == "disk_full":
        code = status.HTTP_507_INSUFFICIENT_STORAGE
    elif exc.code in {
        "unsafe_path",
        "unsupported_backup",
        "unsupported_schema",
        "manifest_invalid",
        "attachment_path_invalid",
        "attachment_metadata_invalid",
        "attachment_size_mismatch",
        "attachment_checksum_mismatch",
        "attachment_manifest_mismatch",
        "attachment_safety_required",
    }:
        code = status.HTTP_422_UNPROCESSABLE_CONTENT
    elif exc.code in {"database_missing", "manifest_missing"}:
        code = status.HTTP_404_NOT_FOUND
    elif exc.code in {"attachment_missing", "attachment_unreadable"}:
        code = status.HTTP_409_CONFLICT
    else:
        code = status.HTTP_400_BAD_REQUEST
    return HTTPException(
        status_code=code,
        detail={"ok": False, "code": exc.code, "message": exc.message},
    )


def _dispose_engines() -> None:
    """Close pooled connections before replacing the database file."""
    database.engine.dispose()
    from app.v2 import db as v2db

    engine = v2db._engine if hasattr(v2db, "_engine") else None
    if engine is not None:
        engine.dispose()


@router.get("/list")
def list_backup_files():
    directory = backup_directory()
    return {
        "ok": True,
        "directory": str(directory),
        "items": backup_core.list_backup_entries(directory),
    }


@router.post("/create", status_code=status.HTTP_201_CREATED)
def create_backup_file():
    target = database_path()
    directory = backup_core.default_backup_dir(target)
    try:
        with database_gate.read():
            result = backup_core.create_backup(target, directory)
    except BackupError as exc:
        raise _http_error(exc) from exc
    return {"ok": True, "backup": result.as_dict()}


@router.post("/verify")
def verify_backup_file(payload: BackupNameRequest):
    path, _ = _resolve_backup(payload.name)
    try:
        info, attachments = backup_core.verify_backup_details(path)
    except BackupError as exc:
        raise _http_error(exc) from exc
    return {
        "ok": True,
        "backup": info.as_dict(),
        "attachments": {
            "included": bool(attachments["included"]),
            "count": int(attachments["count"]),
            "size": int(attachments["size"]),
            "complete": True,
        },
    }


@router.post("/restore")
def restore_backup_file(payload: RestoreRequest):
    if os.environ.get(DESKTOP_ENV) != "1":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "ok": False,
                "code": "restore_requires_offline",
                "message": (
                    "当前是 Web 模式，无法保证没有其他进程写入数据库。"
                    "请关闭应用后使用 python -m app.v2.backup restore 进行恢复，"
                    "或从 Windows 桌面版内执行恢复。"
                ),
            },
        )
    if payload.confirm != _CONFIRM_WORD:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "ok": False,
                "code": "confirmation_required",
                "message": "恢复需要明确二次确认。",
            },
        )
    path, _ = _resolve_backup(payload.name)
    target = database_path()
    try:
        with database_gate.write(timeout=30.0):
            _dispose_engines()
            try:
                result = backup_core.restore_backup(path, target)
            finally:
                _dispose_engines()
    except DatabaseGateTimeout as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "ok": False,
                "code": "database_locked",
                "message": str(exc),
            },
        ) from exc
    except RestoreError as exc:
        detail: dict[str, Any] = {
            "ok": False,
            "code": exc.code,
            "message": exc.message,
            "rolled_back": exc.rolled_back,
            "safety_backup": Path(exc.safety_backup).name if exc.safety_backup else None,
            "attachment_safety": (
                Path(exc.attachment_safety).name
                if exc.attachment_safety
                else None
            ),
        }
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail) from exc
    except BackupError as exc:
        raise _http_error(exc) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"ok": False, "code": "database_unavailable", "message": "恢复失败，原数据库未被替换。"},
        ) from exc
    return {
        "ok": True,
        "restored": path.name,
        "safety_backup": (
            Path(result.safety_backup).name if result.safety_backup else None
        ),
        "safety_verified": result.safety_verified,
        "rolled_back": result.rolled_back,
        "integrity": result.integrity,
        "sha256": result.sha256,
        "size": result.size,
        "mode": result.mode,
        "schema_version": result.schema_version,
        "attachments_included": result.attachments_included,
        "attachment_count": result.attachment_count,
        "attachment_size": result.attachment_size,
        "attachment_safety": (
            Path(result.attachment_safety).name
            if result.attachment_safety
            else None
        ),
    }
