"""Native desktop bridge for attachment storage maintenance.

The existing command-line maintenance module remains the single implementation of
scanning, quarantine cleanup, recovery and expiry purging.  This module only exposes
fixed, no-path operations to the trusted local page through pywebview's js_api; it
never adds HTTP endpoints and never accepts filesystem paths or arbitrary commands
from the frontend.
"""

from __future__ import annotations

import json
import logging
import os
import stat
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

from app.v2 import attachment_maintenance as maintenance
from app.v2.attachment_maintenance import AttachmentMaintenanceError

LOGGER = logging.getLogger("hephaestus.desktop.maintenance")

CONFIRM_CLEAN = "CLEAN"
CONFIRM_RECOVER = "RECOVER"
CONFIRM_RESTORE = "RESTORE"
CONFIRM_PURGE = "PURGE-EXPIRED"

_OPERATION_LIMIT = 50
_HISTORY_LIMIT = 30
_HISTORY_TAIL_BYTES = 2 * 1024 * 1024
_HISTORY_LINE_BYTES = 256 * 1024
_MAX_FAILURE_SUMMARIES = 5
_MAX_TEXT_CHARS = 300
_QUARANTINE_ACTIVE_STATES = frozenset({"in_progress", "restoring", "recovery_incomplete"})

_HISTORY_ACTION_LABELS = frozenset({"cleanup", "recover", "restore", "purge"})


class _ShuttingDown(Exception):
    """The window is closing; no new maintenance work may start."""


def _error_response(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


def _text(value: object, limit: int = _MAX_TEXT_CHARS) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.split())
    return cleaned[:limit]


def _is_real_directory(path: object) -> bool:
    try:
        info = os.lstat(path)  # type: ignore[arg-type]
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)


def _failure_summary(item: object) -> dict[str, str] | None:
    if isinstance(item, dict):
        reason = _text(
            item.get("reason")
            or item.get("failure_reason")
            or item.get("failure_reason")
            or item.get("message")
        )
        code = _text(item.get("reason_code") or item.get("failure_code") or item.get("code"), 80)
        operation_id = _text(item.get("operation_id"), 80)
        if not reason and not code:
            return None
        result: dict[str, str] = {}
        if operation_id:
            result["operation_id"] = operation_id
        if code:
            result["reason_code"] = code
        result["reason"] = reason or code
        return result
    text = _text(item)
    return {"reason": text} if text else None


def _summarize_failures(failures: object) -> list[dict[str, str]]:
    if not isinstance(failures, list):
        return []
    summaries: list[dict[str, str]] = []
    for item in failures:
        summary = _failure_summary(item)
        if summary is not None:
            summaries.append(summary)
        if len(summaries) >= _MAX_FAILURE_SUMMARIES:
            break
    return summaries


def _history_summary(record: dict[str, Any]) -> dict[str, Any]:
    raw_action = record.get("action")
    action = raw_action if isinstance(raw_action, str) and raw_action in _HISTORY_ACTION_LABELS else "unknown"
    raw_ids = record.get("operation_ids")
    if not isinstance(raw_ids, list):
        raw_ids = [record.get("operation_id")]
    operation_ids: list[str] = []
    for item in raw_ids[:20]:
        if isinstance(item, str) and maintenance.OPERATION_ID_RE.fullmatch(item):
            operation_ids.append(item)
    targets = record.get("targets")
    failures = record.get("failures")
    failure_list = failures if isinstance(failures, list) else []
    return {
        "timestamp": _text(record.get("timestamp"), 40),
        "action": action,
        "result": _text(record.get("result"), 60),
        "operation_ids": operation_ids,
        "target_count": len(targets) if isinstance(targets, list) else 0,
        "failure_count": len(failure_list),
        "failures": _summarize_failures(failure_list),
        "pending_recovery": bool(record.get("pending_recovery")),
    }


def _read_history_tail(
    history_file: object,
    limit: int,
) -> tuple[list[dict[str, Any]], list[str], bool]:
    """Read a bounded suffix of history.jsonl without modifying it."""
    path = history_file
    try:
        info = os.lstat(path)  # type: ignore[arg-type]
    except FileNotFoundError:
        return [], [], False
    except OSError:
        return [], ["附件维护历史无法读取。"], False
    if stat.S_ISLNK(info.st_mode):
        return [], ["附件维护历史路径是符号链接，已拒绝读取。"], False
    if not stat.S_ISREG(info.st_mode):
        return [], ["附件维护历史路径不是普通文件，已拒绝读取。"], False
    try:
        with open(path, "rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            offset = max(0, size - _HISTORY_TAIL_BYTES)
            handle.seek(offset)
            raw = handle.read(_HISTORY_TAIL_BYTES)
    except OSError:
        return [], ["附件维护历史无法读取。"], False
    truncated = offset > 0
    if offset > 0:
        newline = raw.find(b"\n")
        raw = raw[newline + 1:] if newline != -1 else b""
    if not raw:
        return [], [], truncated
    issues: list[str] = []
    summaries: list[dict[str, Any]] = []
    for line in reversed(raw.splitlines()):
        if not line.strip():
            continue
        if len(line) > _HISTORY_LINE_BYTES:
            message = "存在过长的历史记录，已跳过。"
            if message not in issues:
                issues.append(message)
            continue
        try:
            record = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            message = "部分历史记录无法解析，已跳过。"
            if message not in issues:
                issues.append(message)
            continue
        if not isinstance(record, dict):
            message = "部分历史记录格式无效，已跳过。"
            if message not in issues:
                issues.append(message)
            continue
        summaries.append(_history_summary(record))
        if len(summaries) >= limit:
            break
    return summaries, issues[:_MAX_FAILURE_SUMMARIES], truncated


def _operation_sort_key(item: dict[str, Any]) -> tuple[datetime, str]:
    parsed = maintenance._parse_iso(item.get("created_at"))
    return (
        parsed if parsed is not None else datetime.min.replace(tzinfo=timezone.utc),
        str(item.get("operation_id", "")),
    )


def _operation_summary(record: object) -> dict[str, Any]:
    data: dict[str, Any] = record.data  # type: ignore[attr-defined]
    operation_id = str(record.operation_id)  # type: ignore[attr-defined]
    targets = [item for item in data.get("targets", []) if isinstance(item, dict)]
    state = str(data.get("state", "unknown"))
    quarantined = 0
    restored = 0
    deleted = 0
    failed = 0
    reasons: list[str] = []
    for target in targets:
        if (
            target.get("status") == "quarantined"
            and target.get("restore_status") not in {"restored", "unchanged"}
            and target.get("purge_status") not in {"deleted", "missing"}
        ):
            quarantined += 1
        if target.get("restore_status") == "restored":
            restored += 1
        if target.get("purge_status") == "deleted":
            deleted += 1
        if (
            target.get("status") == "failed"
            or target.get("restore_status") == "failed"
            or target.get("purge_status") == "failed"
        ):
            failed += 1
        for key in ("failure_reason", "restore_failure_reason", "purge_failure"):
            reason = _text(target.get(key))
            if reason and reason not in reasons:
                reasons.append(reason)
            if len(reasons) >= _MAX_FAILURE_SUMMARIES:
                break
    return {
        "operation_id": operation_id,
        "state": state,
        "created_at": _text(data.get("created_at"), 40) or None,
        "updated_at": _text(data.get("updated_at"), 40) or None,
        "quarantine_until": _text(data.get("quarantine_until"), 40) or None,
        "target_count": len(targets),
        "quarantined_count": quarantined,
        "restored_count": restored,
        "deleted_count": deleted,
        "failed_count": failed,
        "failure_reasons": reasons[:_MAX_FAILURE_SUMMARIES],
        "can_restore": (
            state in {"completed", "completed_with_failures"} and quarantined > 0
        ),
        "pending_recovery": state in _QUARANTINE_ACTIVE_STATES,
    }


def _build_overview() -> dict[str, Any]:
    config = maintenance.resolve_maintenance_config()
    records, unreadable = maintenance._load_operation_records(config.operations_dir)
    operations = sorted(
        (_operation_summary(record) for record in records),
        key=_operation_sort_key,
        reverse=True,
    )
    pending = [
        item.as_dict()
        for item in maintenance._pending_summaries(records, unreadable)
    ]
    quarantine = maintenance._summarize_quarantine(
        config,
        records,
        maintenance._utc_now(),
    )
    history, history_issues, history_truncated = _read_history_tail(
        config.history_file,
        _HISTORY_LIMIT,
    )
    return {
        "database": str(config.database),
        "attachment_root": str(config.attachment_root),
        "maintenance_dir": str(config.maintenance_dir),
        "quarantine_dir": str(config.quarantine_dir),
        "attachment_root_exists": _is_real_directory(config.attachment_root),
        "temp_grace_seconds": config.temp_grace_seconds,
        "quarantine_retention_days": config.quarantine_retention_days,
        "operations": operations[:_OPERATION_LIMIT],
        "operations_total": len(operations),
        "operations_truncated": len(operations) > _OPERATION_LIMIT,
        "pending_operations": pending,
        "pending_recovery": bool(pending),
        "unreadable_operations": [item.as_dict() for item in unreadable],
        "quarantine": quarantine,
        "history": history,
        "history_issues": history_issues,
        "history_truncated": history_truncated,
    }


class AttachmentMaintenanceService:
    """Thread-safe, serialized maintenance facade for the desktop webview.

    The service counts in-flight calls and rejects new calls once begin_shutdown()
    is called.  The desktop close sequence calls wait_until_idle() before destroying
    the window and stopping the local backend, so closing or navigating the page does
    not cut an active maintenance operation in half.
    """

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._closing = False
        self._active = 0
        self._action_lock = threading.Lock()

    def begin_shutdown(self) -> None:
        with self._condition:
            self._closing = True
            self._condition.notify_all()

    def wait_until_idle(self, timeout: float | None = None) -> bool:
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        with self._condition:
            while self._active > 0:
                if deadline is None:
                    self._condition.wait()
                    continue
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._condition.wait(remaining)
            return True

    def _run(
        self,
        action: str,
        operation: Callable[[], Any],
        payload_key: str,
    ) -> dict[str, Any]:
        with self._condition:
            if self._closing:
                return _error_response("shutting_down", "应用正在关闭，未开始新的附件维护操作。")
            self._active += 1
        try:
            with self._action_lock:
                payload = operation()
            LOGGER.info("附件维护操作完成 action=%s", action)
            return {"ok": True, payload_key: payload}
        except AttachmentMaintenanceError as exc:
            LOGGER.warning("附件维护操作被拒绝 action=%s code=%s", action, exc.code)
            return _error_response(exc.code, exc.message)
        except Exception:  # noqa: BLE001 - never leak paths or tracebacks to the page
            LOGGER.exception("附件维护操作异常 action=%s", action)
            return _error_response(
                "maintenance_failed",
                "附件维护操作未能完成，详情已写入应用日志；请重新扫描查看当前状态并保留现场。",
            )
        finally:
            with self._condition:
                self._active -= 1
                if self._active == 0:
                    self._condition.notify_all()

    def overview(self) -> dict[str, Any]:
        return self._run("overview", _build_overview, "overview")

    def scan(self) -> dict[str, Any]:
        return self._run(
            "scan",
            lambda: maintenance.scan_attachment_storage().as_dict(),
            "scan",
        )

    def clean(self, confirm_token: str, confirm_word: str) -> dict[str, Any]:
        def operation() -> dict[str, Any]:
            if not isinstance(confirm_word, str) or confirm_word.strip() != CONFIRM_CLEAN:
                raise AttachmentMaintenanceError(
                    "confirmation_required",
                    "隔离清理需要输入 CLEAN 并完成确认。",
                )
            if not isinstance(confirm_token, str):
                raise AttachmentMaintenanceError(
                    "confirmation_required",
                    "请先执行只读扫描并获取清理确认令牌。",
                )
            token = confirm_token.strip()
            if not token or len(token) > 512:
                raise AttachmentMaintenanceError(
                    "confirmation_required",
                    "请先执行只读扫描并获取清理确认令牌。",
                )
            return maintenance.cleanup_attachment_storage(confirm_token=token)

        return self._run("clean", operation, "result")

    def recover(self, confirm_word: str) -> dict[str, Any]:
        def operation() -> dict[str, Any]:
            if not isinstance(confirm_word, str) or confirm_word.strip() != CONFIRM_RECOVER:
                raise AttachmentMaintenanceError(
                    "confirmation_required",
                    "恢复未完成操作需要输入 RECOVER 并完成确认。",
                )
            return maintenance.recover_attachment_operations(confirm=True)

        return self._run("recover", operation, "result")

    def restore(self, operation_id: str, confirm_word: str) -> dict[str, Any]:
        def operation() -> dict[str, Any]:
            if not isinstance(confirm_word, str) or confirm_word.strip() != CONFIRM_RESTORE:
                raise AttachmentMaintenanceError(
                    "confirmation_required",
                    "恢复指定操作需要输入 RESTORE 并完成确认。",
                )
            if not isinstance(operation_id, str) or not maintenance.OPERATION_ID_RE.fullmatch(operation_id):
                raise AttachmentMaintenanceError("invalid_operation_id", "附件维护操作编号无效。")
            return maintenance.restore_attachment_operation(operation_id, confirm=True)

        return self._run("restore", operation, "result")

    def purge(self, confirm_word: str) -> dict[str, Any]:
        def operation() -> dict[str, Any]:
            if not isinstance(confirm_word, str) or confirm_word.strip() != CONFIRM_PURGE:
                raise AttachmentMaintenanceError(
                    "confirmation_required",
                    "清理到期隔离文件需要输入 PURGE-EXPIRED 并完成确认。",
                )
            return maintenance.purge_expired_quarantine(confirm=True)

        return self._run("purge", operation, "result")
