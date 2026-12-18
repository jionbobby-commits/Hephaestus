"""Native desktop bridge for attachment storage maintenance.

The existing command-line maintenance module remains the single implementation of
scanning, quarantine cleanup, recovery and expiry purging.  This module only exposes
fixed, no-path operations to the trusted local page through pywebview's js_api; it
never adds HTTP endpoints and never accepts filesystem paths or arbitrary commands
from the frontend.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import stat
import threading
import time
import uuid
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

_ACTIVE_JOB_STATES = frozenset({"queued", "running"})
_TERMINAL_JOB_STATES = frozenset({"succeeded", "partial_failure", "failed", "waiting_recovery"})
_ACTION_LABELS = {
    "scan": "只读扫描",
    "clean": "隔离清理",
    "recover": "恢复待恢复操作",
    "restore": "恢复指定操作",
    "purge": "清理到期隔离文件",
}


class _ShuttingDown(Exception):
    """The window is closing; no new maintenance work may start."""


def _error_response(
    code: str,
    message: str,
    *,
    job: dict[str, Any] | None = None,
) -> dict[str, Any]:
    response: dict[str, Any] = {"ok": False, "error": {"code": code, "message": message}}
    if job is not None:
        response["job"] = job
    return response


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


def _job_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _nonnegative_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _job_snapshot(job: dict[str, Any]) -> dict[str, Any]:
    state = job.get("state")
    terminal = state in _TERMINAL_JOB_STATES
    error = job.get("error")
    failures = job.get("failures")
    result = job.get("result")
    return {
        "job_id": job["job_id"],
        "action": job["action"],
        "state": state,
        "stage": job.get("stage"),
        "message": job.get("message", ""),
        "created_at": job.get("created_at"),
        "started_at": job.get("started_at"),
        "finished_at": job.get("finished_at"),
        "total_count": job.get("total_count"),
        "processed_count": job.get("processed_count"),
        "succeeded_count": job.get("succeeded_count"),
        "skipped_count": job.get("skipped_count"),
        "failed_count": job.get("failed_count"),
        "failures": copy.deepcopy(failures) if isinstance(failures, list) else [],
        "pending_recovery": bool(job.get("pending_recovery")),
        "operation_id": job.get("operation_id"),
        "error": dict(error) if isinstance(error, dict) else None,
        "result": copy.deepcopy(result) if terminal and result is not None else None,
        "active": state in _ACTIVE_JOB_STATES,
    }


def _job_failure_items(action: str, result: dict[str, Any]) -> list[Any]:
    if action == "recover":
        errors = result.get("errors")
        if isinstance(errors, list) and errors:
            return errors
        items: list[Any] = []
        operations = result.get("operations")
        if isinstance(operations, list):
            for operation in operations:
                if isinstance(operation, dict) and isinstance(operation.get("failures"), list):
                    items.extend(operation["failures"])
        return items
    failures = result.get("failures")
    return failures if isinstance(failures, list) else []


def _job_result_shape(
    *,
    state: str,
    result_status: object,
    total_count: int | None,
    succeeded_count: int | None,
    skipped_count: int | None,
    failed_count: int | None,
    failures: list[Any],
    pending_recovery: bool,
    operation_id: str | None,
    unknown: bool = False,
) -> dict[str, Any]:
    return {
        "state": state,
        "result_status": str(result_status) if result_status is not None else "",
        "total_count": total_count,
        "processed_count": None if unknown else total_count,
        "succeeded_count": succeeded_count,
        "skipped_count": skipped_count,
        "failed_count": failed_count,
        "failures": failures,
        "pending_recovery": bool(pending_recovery),
        "operation_id": operation_id,
        "unknown": unknown,
    }


def _unknown_job_result(
    status: object,
    pending_recovery: bool,
    operation_id: str | None,
) -> dict[str, Any]:
    message = "后端返回了无法确认成功的结果，请重新扫描附件存储以确认当前状态。"
    return _job_result_shape(
        state="waiting_recovery" if pending_recovery else "failed",
        result_status=status,
        total_count=None,
        succeeded_count=None,
        skipped_count=None,
        failed_count=None,
        failures=[{"reason_code": "unexpected_result", "reason": message}],
        pending_recovery=pending_recovery,
        operation_id=operation_id,
        unknown=True,
    )


def _job_outcome(
    status: object,
    pending_recovery: bool,
    succeeded: int,
    skipped: int,
    failed: int,
    success_statuses: set[str],
) -> str:
    if pending_recovery:
        return "waiting_recovery"
    if failed > 0:
        return "partial_failure" if (succeeded > 0 or skipped > 0) else "failed"
    if status in success_statuses:
        return "succeeded"
    return "failed"


def _derive_job_result(action: str, result: object) -> dict[str, Any]:
    if not isinstance(result, dict):
        return _unknown_job_result(None, False, None)
    status = result.get("status")
    pending = bool(result.get("pending_recovery"))
    raw_operation_id = result.get("operation_id")
    operation_id = raw_operation_id if isinstance(raw_operation_id, str) and raw_operation_id else None

    if action == "scan":
        summary = result.get("summary")
        files = _nonnegative_int(summary.get("files")) if isinstance(summary, dict) else None
        if files is None:
            return _unknown_job_result(None, False, None)
        return _job_result_shape(
            state="succeeded",
            result_status="scan",
            total_count=files,
            succeeded_count=files,
            skipped_count=0,
            failed_count=0,
            failures=[],
            pending_recovery=False,
            operation_id=None,
        )

    if action == "clean":
        if status not in {"nothing_to_clean", "completed", "completed_with_failures"}:
            return _unknown_job_result(status, pending, operation_id)
        targets = result.get("targets")
        target_list = targets if isinstance(targets, list) else []
        failures_raw = _job_failure_items(action, result)
        succeeded = _nonnegative_int(result.get("quarantined_count"))
        if succeeded is None:
            succeeded = sum(
                1
                for item in target_list
                if isinstance(item, dict) and item.get("status") == "quarantined"
            )
        failed = len(failures_raw)
        total = max(len(target_list), succeeded + failed)
        skipped = max(0, total - succeeded - failed)
        state = _job_outcome(
            status,
            pending,
            succeeded,
            skipped,
            failed,
            {"nothing_to_clean", "completed"},
        )
        return _job_result_shape(
            state=state,
            result_status=status,
            total_count=total,
            succeeded_count=succeeded,
            skipped_count=skipped,
            failed_count=failed,
            failures=failures_raw,
            pending_recovery=pending,
            operation_id=operation_id,
        )

    if action == "recover":
        if status not in {"nothing_to_recover", "completed", "partial_failure", "failed"}:
            return _unknown_job_result(status, pending, operation_id)
        operations = result.get("operations")
        operation_list = operations if isinstance(operations, list) else []
        errors = result.get("errors")
        error_list = errors if isinstance(errors, list) else []
        succeeded = 0
        skipped = 0
        failed = 0
        for operation in operation_list:
            targets = operation.get("targets") if isinstance(operation, dict) else None
            if not isinstance(targets, list):
                continue
            for target in targets:
                if not isinstance(target, dict):
                    failed += 1
                    continue
                restore_status = target.get("restore_status")
                if restore_status == "restored":
                    succeeded += 1
                elif restore_status == "unchanged":
                    skipped += 1
                else:
                    failed += 1
        for item in error_list:
            if isinstance(item, dict) and isinstance(item.get("relative_path"), str) and item.get("relative_path"):
                continue
            failed += 1
        total = succeeded + skipped + failed
        failures_raw = _job_failure_items(action, result)
        state = _job_outcome(
            status,
            pending,
            succeeded,
            skipped,
            failed,
            {"nothing_to_recover", "completed"},
        )
        return _job_result_shape(
            state=state,
            result_status=status,
            total_count=total,
            succeeded_count=succeeded,
            skipped_count=skipped,
            failed_count=failed,
            failures=failures_raw,
            pending_recovery=pending,
            operation_id=operation_id,
        )

    if action == "restore":
        if status not in {"restored", "rolled_back", "recovery_incomplete"}:
            return _unknown_job_result(status, pending, operation_id)
        targets = result.get("targets")
        target_list = targets if isinstance(targets, list) else []
        succeeded = 0
        skipped = 0
        failed = 0
        for target in target_list:
            if not isinstance(target, dict):
                failed += 1
                continue
            restore_status = target.get("restore_status")
            if restore_status == "restored":
                succeeded += 1
            elif restore_status == "unchanged":
                skipped += 1
            else:
                failed += 1
        failures_raw = _job_failure_items(action, result)
        failed = max(failed, len(failures_raw))
        total = max(len(target_list), succeeded + skipped + failed)
        state = _job_outcome(
            status,
            pending,
            succeeded,
            skipped,
            failed,
            {"restored", "rolled_back"},
        )
        return _job_result_shape(
            state=state,
            result_status=status,
            total_count=total,
            succeeded_count=succeeded,
            skipped_count=skipped,
            failed_count=failed,
            failures=failures_raw,
            pending_recovery=pending,
            operation_id=operation_id,
        )

    if action == "purge":
        if status not in {"nothing_to_purge", "completed", "partial_failure"}:
            return _unknown_job_result(status, pending, operation_id)
        succeeded = _nonnegative_int(result.get("deleted_count"))
        if succeeded is None:
            return _unknown_job_result(status, pending, operation_id)
        failures_raw = _job_failure_items(action, result)
        failed = len(failures_raw)
        total = succeeded + failed
        state = _job_outcome(
            status,
            pending,
            succeeded,
            0,
            failed,
            {"nothing_to_purge", "completed"},
        )
        return _job_result_shape(
            state=state,
            result_status=status,
            total_count=total,
            succeeded_count=succeeded,
            skipped_count=0,
            failed_count=failed,
            failures=failures_raw,
            pending_recovery=pending,
            operation_id=operation_id,
        )

    return _unknown_job_result(status, pending, operation_id)


def _count_text(value: int | None) -> str:
    return "未知" if value is None else str(value)


def _job_terminal_message(action: str, derived: dict[str, Any]) -> str:
    state = derived["state"]
    status = derived["result_status"]
    succeeded = derived["succeeded_count"]
    skipped = derived["skipped_count"]
    failed = derived["failed_count"]
    label = _ACTION_LABELS.get(action, "附件维护")
    if derived.get("unknown"):
        if state == "waiting_recovery":
            return "附件维护任务未能确认结果，且仍有待恢复操作，请先处理恢复并重新扫描附件存储。"
        return "附件维护任务未能确认结果，请查看失败原因并重新扫描附件存储。"
    if state == "succeeded":
        if action == "scan":
            return f"只读扫描完成：共检查 {_count_text(succeeded)} 个文件，未修改任何文件。"
        if status == "nothing_to_clean":
            return "隔离清理完成：没有符合条件的孤儿文件，未做任何更改。"
        if status == "nothing_to_recover":
            return "恢复完成：没有待恢复操作。"
        if status == "nothing_to_purge":
            return "到期隔离清理完成：没有到期隔离文件需要删除。"
        if action == "clean":
            return f"隔离清理完成：成功隔离 {_count_text(succeeded)} 个文件。"
        if action == "recover":
            return f"待恢复操作处理完成：恢复 {_count_text(succeeded)} 项，跳过 {_count_text(skipped)} 项，失败 0 项。"
        if action == "restore":
            return f"指定操作恢复完成：恢复 {_count_text(succeeded)} 项，跳过 {_count_text(skipped)} 项，失败 0 项。"
        if action == "purge":
            return f"到期隔离清理完成：已永久删除 {_count_text(succeeded)} 个文件。"
        return f"{label}完成。"
    counts = (
        f"成功 {_count_text(succeeded)} 项，跳过 {_count_text(skipped)} 项，"
        f"失败 {_count_text(failed)} 项。"
    )
    if state == "partial_failure":
        return f"{label}部分完成：{counts}请查看失败原因。"
    if state == "waiting_recovery":
        return f"{label}未完全恢复：{counts}请先处理待恢复操作。"
    return f"{label}失败：{counts}请查看失败原因。"


def _initial_stage(action: str) -> tuple[str, str]:
    if action == "scan":
        return "scanning", "正在只读扫描附件存储，未修改任何文件。"
    return "verifying", "正在校验维护操作的前置条件。"


class AttachmentMaintenanceService:
    """Thread-safe background maintenance jobs exposed to the desktop webview.

    Only one job runs at a time.  The page receives a job snapshot immediately and
    polls status; closing the modal or refreshing the page stops only the UI
    polling, while the backend job keeps running.  The close path calls
    begin_shutdown and wait_until_idle, so an in-flight maintenance operation is
    never cancelled or interrupted and the backend remains alive until the job has
    finished.  Job state is in memory for the desktop process lifetime; durable
    operation journals are still owned by app.v2.attachment_maintenance.
    """

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._closing = False
        self._action_lock = threading.Lock()
        self._job: dict[str, Any] | None = None

    def begin_shutdown(self) -> None:
        with self._condition:
            self._closing = True
            self._condition.notify_all()

    def wait_until_idle(self, timeout: float | None = None) -> bool:
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        with self._condition:
            while self._job is not None and self._job.get("state") in _ACTIVE_JOB_STATES:
                if deadline is None:
                    self._condition.wait()
                    continue
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._condition.wait(remaining)
            return True

    def _update_job(self, job: dict[str, Any], **fields: Any) -> None:
        with self._condition:
            if self._job is not job:
                return
            job.update(fields)
            self._condition.notify_all()

    def _pending_recovery_exists(self) -> bool:
        try:
            return bool(_build_overview().get("pending_recovery"))
        except Exception:  # noqa: BLE001 - this is only a status flag after a failure
            LOGGER.debug("附件维护任务无法检查待恢复标记", exc_info=True)
            return False

    def _preflight_count(self, action: str, operation_id: str | None = None) -> int | None:
        """Best-effort exact item total read without changing any data."""
        try:
            if action == "purge":
                overview = _build_overview()
                quarantine = overview.get("quarantine")
                if isinstance(quarantine, dict):
                    return _nonnegative_int(quarantine.get("expired_files"))
                return None
            config = maintenance.resolve_maintenance_config()
            records, unreadable = maintenance._load_operation_records(config.operations_dir)
            if action == "restore":
                for record in records:
                    if record.operation_id == operation_id:
                        targets = record.data.get("targets")
                        return len(targets) if isinstance(targets, list) else 0
                return None
            if action == "recover":
                pending_ids = {
                    item.operation_id
                    for item in maintenance._pending_summaries(records, unreadable)
                    if item.state != "unreadable"
                }
                total = len(unreadable)
                for record in records:
                    if record.operation_id in pending_ids:
                        targets = record.data.get("targets")
                        if isinstance(targets, list):
                            total += len(targets)
                return total
        except Exception:  # noqa: BLE001 - preflight must not replace the core error path
            LOGGER.debug("附件维护预检未能统计数量 action=%s", action, exc_info=True)
        return None

    def _start_job(
        self,
        action: str,
        request_key: tuple[str, ...],
        operation: Callable[[dict[str, Any]], Any],
    ) -> dict[str, Any]:
        with self._condition:
            if self._closing:
                return _error_response("shutting_down", "应用正在关闭，未开始新的附件维护操作。")
            current = self._job
            if current is not None and current.get("state") in _ACTIVE_JOB_STATES:
                snapshot = _job_snapshot(current)
                if current.get("action") == action and current.get("request_key") == request_key:
                    return {"ok": True, "job": snapshot, "deduplicated": True}
                return _error_response(
                    "maintenance_busy",
                    "已有附件维护任务正在执行，请等待当前任务结束。",
                    job=snapshot,
                )
            job: dict[str, Any] = {
                "job_id": uuid.uuid4().hex,
                "action": action,
                "state": "queued",
                "stage": "queued",
                "message": "等待执行附件维护任务。",
                "created_at": _job_now(),
                "started_at": None,
                "finished_at": None,
                "total_count": None,
                "processed_count": None,
                "succeeded_count": None,
                "skipped_count": None,
                "failed_count": None,
                "failures": [],
                "pending_recovery": False,
                "operation_id": None,
                "error": None,
                "result": None,
                "request_key": request_key,
            }
            self._job = job
            thread = threading.Thread(
                target=self._job_worker,
                args=(job, operation),
                name=f"hephaestus-maintenance-{action}",
                daemon=True,
            )
            try:
                thread.start()
            except RuntimeError:
                message = "无法启动后台附件维护任务，请稍后重试。"
                job.update(
                    state="failed",
                    stage="failed",
                    message=message,
                    finished_at=_job_now(),
                    error={"code": "maintenance_failed", "message": message},
                    failures=[{"reason_code": "maintenance_failed", "reason": message}],
                )
                self._condition.notify_all()
                return _error_response(
                    "maintenance_failed",
                    message,
                    job=_job_snapshot(job),
                )
            return {"ok": True, "job": _job_snapshot(job), "deduplicated": False}

    def _job_worker(
        self,
        job: dict[str, Any],
        operation: Callable[[dict[str, Any]], Any],
    ) -> None:
        with self._action_lock:
            with self._condition:
                if self._job is not job or job.get("state") not in _ACTIVE_JOB_STATES:
                    return
                stage, message = _initial_stage(job["action"])
                job["state"] = "running"
                job["started_at"] = _job_now()
                job["stage"] = stage
                job["message"] = message
                self._condition.notify_all()
            try:
                result = operation(job)
            except AttachmentMaintenanceError as exc:
                pending = exc.code == "pending_recovery" or (
                    job["action"] != "scan" and self._pending_recovery_exists()
                )
                waiting = job["action"] != "scan" and (
                    exc.code == "pending_recovery" or pending
                )
                LOGGER.warning(
                    "附件维护任务被拒绝 job_id=%s action=%s code=%s",
                    job["job_id"],
                    job["action"],
                    exc.code,
                )
                self._finish_job_error(
                    job,
                    exc.code,
                    exc.message,
                    pending=pending,
                    waiting=waiting,
                )
            except Exception:  # noqa: BLE001 - never leak paths or tracebacks to the page
                LOGGER.exception(
                    "附件维护任务异常 job_id=%s action=%s",
                    job["job_id"],
                    job["action"],
                )
                pending = self._pending_recovery_exists()
                waiting = job["action"] != "scan" and pending
                if waiting:
                    message = (
                        "附件维护操作未能完成，且检测到待恢复操作；详情已写入应用日志。"
                        "请先处理待恢复操作并重新扫描。"
                    )
                else:
                    message = (
                        "附件维护操作未能完成，详情已写入应用日志；"
                        "请保留现场并重新扫描查看当前状态。"
                    )
                self._finish_job_error(
                    job,
                    "maintenance_failed",
                    message,
                    pending=pending,
                    waiting=waiting,
                )
            else:
                self._finish_job_result(job, result)
            finally:
                with self._condition:
                    if self._job is job and job.get("state") in _ACTIVE_JOB_STATES:
                        message = "附件维护任务未能正常结束，请重新扫描并查看当前状态。"
                        job.update(
                            state="failed",
                            stage="failed",
                            message=message,
                            finished_at=_job_now(),
                            processed_count=None,
                            succeeded_count=None,
                            skipped_count=None,
                            failed_count=None,
                            failures=[{"reason_code": "maintenance_failed", "reason": message}],
                            pending_recovery=bool(job.get("pending_recovery")),
                            error={"code": "maintenance_failed", "message": message},
                            result=None,
                        )
                    self._condition.notify_all()

    def _finish_job_result(self, job: dict[str, Any], result: object) -> None:
        derived = _derive_job_result(job["action"], result)
        state = derived["state"]
        message = _job_terminal_message(job["action"], derived)
        if state == "succeeded":
            error = None
        elif state == "partial_failure":
            error = {
                "code": "partial_failure",
                "message": "附件维护任务部分完成，存在失败项，请查看失败原因。",
            }
        elif state == "waiting_recovery":
            error = {
                "code": "pending_recovery",
                "message": "附件维护任务未完全完成，仍有待恢复操作，请先执行恢复。",
            }
        else:
            error = {
                "code": "operation_failed",
                "message": (
                    message
                    if derived.get("unknown")
                    else "附件维护操作未能完成，请查看失败原因并重新扫描。"
                ),
            }
        with self._condition:
            if self._job is not job:
                return
            job.update(
                state=state,
                stage=state,
                message=message,
                finished_at=_job_now(),
                total_count=derived["total_count"],
                processed_count=derived["processed_count"],
                succeeded_count=derived["succeeded_count"],
                skipped_count=derived["skipped_count"],
                failed_count=derived["failed_count"],
                failures=_summarize_failures(derived["failures"]),
                pending_recovery=bool(derived["pending_recovery"]),
                operation_id=derived["operation_id"],
                error=error,
                result=result,
            )
            self._condition.notify_all()
        LOGGER.info(
            "附件维护任务完成 job_id=%s action=%s state=%s succeeded=%s skipped=%s failed=%s pending=%s",
            job["job_id"],
            job["action"],
            state,
            derived["succeeded_count"],
            derived["skipped_count"],
            derived["failed_count"],
            derived["pending_recovery"],
        )

    def _finish_job_error(
        self,
        job: dict[str, Any],
        code: str,
        message: str,
        *,
        pending: bool,
        waiting: bool,
    ) -> None:
        state = "waiting_recovery" if waiting else "failed"
        failure = _failure_summary({"reason_code": code, "reason": message}) or {
            "reason": message
        }
        with self._condition:
            if self._job is not job:
                return
            job.update(
                state=state,
                stage=state,
                message=message,
                finished_at=_job_now(),
                processed_count=None,
                succeeded_count=None,
                skipped_count=None,
                failed_count=None,
                failures=[failure],
                pending_recovery=bool(pending or waiting),
                error={"code": code, "message": message},
                result=None,
            )
            self._condition.notify_all()
        LOGGER.info(
            "附件维护任务结束 job_id=%s action=%s state=%s code=%s",
            job["job_id"],
            job["action"],
            state,
            code,
        )

    def _scan_operation(self, job: dict[str, Any]) -> dict[str, Any]:
        self._update_job(
            job,
            stage="scanning",
            message="正在只读扫描附件存储，未修改任何文件。",
        )
        return maintenance.scan_attachment_storage().as_dict()

    def _clean_operation(self, job: dict[str, Any], token: str) -> dict[str, Any]:
        self._update_job(
            job,
            stage="quarantining",
            message="正在校验并隔离孤儿文件；后端在独占锁内重新扫描附件存储并核对确认令牌。",
        )
        return maintenance.cleanup_attachment_storage(confirm_token=token)

    def _recover_operation(self, job: dict[str, Any]) -> dict[str, Any]:
        self._update_job(
            job,
            stage="verifying",
            message="正在校验待恢复操作和数据库状态。",
        )
        total = self._preflight_count("recover")
        if total is not None:
            self._update_job(job, total_count=total)
        self._update_job(
            job,
            stage="restoring",
            message="正在恢复待处理的附件维护操作；每个目标都会重新校验文件。",
        )
        return maintenance.recover_attachment_operations(confirm=True)

    def _restore_operation(
        self,
        job: dict[str, Any],
        operation_id: str,
    ) -> dict[str, Any]:
        self._update_job(
            job,
            stage="verifying",
            message="正在校验指定操作和待恢复目标。",
        )
        total = self._preflight_count("restore", operation_id)
        if total is not None:
            self._update_job(job, total_count=total)
        self._update_job(
            job,
            stage="restoring",
            message="正在恢复指定操作的目标文件；每个目标都会重新校验文件。",
        )
        return maintenance.restore_attachment_operation(operation_id, confirm=True)

    def _purge_operation(self, job: dict[str, Any]) -> dict[str, Any]:
        self._update_job(
            job,
            stage="verifying",
            message="正在校验到期隔离文件和数据库状态。",
        )
        total = self._preflight_count("purge")
        if total is not None:
            self._update_job(job, total_count=total)
        self._update_job(
            job,
            stage="purging",
            message="正在清理到期隔离文件；删除前会重新校验文件大小和 SHA256。",
        )
        return maintenance.purge_expired_quarantine(confirm=True)

    def status(self, job_id: str | None = None) -> dict[str, Any]:
        with self._condition:
            job = self._job
            snapshot = _job_snapshot(job) if job is not None else None
        if job_id is not None:
            if (
                not isinstance(job_id, str)
                or not job_id
                or job is None
                or job.get("job_id") != job_id
            ):
                return _error_response(
                    "job_not_found",
                    "附件维护任务不存在或已过期，请刷新维护信息。",
                    job=snapshot,
                )
        return {"ok": True, "job": snapshot}

    def overview(self) -> dict[str, Any]:
        with self._condition:
            if self._closing:
                return _error_response("shutting_down", "应用正在关闭，未开始新的附件维护操作。")
            job = self._job
            if job is not None and job.get("state") in _ACTIVE_JOB_STATES:
                return _error_response(
                    "maintenance_busy",
                    "已有附件维护任务正在执行，请等待当前任务结束。",
                    job=_job_snapshot(job),
                )
        if not self._action_lock.acquire(blocking=False):
            with self._condition:
                job = self._job
                snapshot = _job_snapshot(job) if job is not None else None
                job_active = job is not None and job.get("state") in _ACTIVE_JOB_STATES
            if job is None or job_active:
                return _error_response(
                    "maintenance_busy",
                    "附件维护操作正在进行，请稍后重试。",
                    job=snapshot,
                )
            # The worker just published a terminal state but may still be
            # releasing the action lock.  Wait briefly so the UI can refresh
            # the overview immediately after completion instead of reporting
            # a spurious busy error.
            if not self._action_lock.acquire(timeout=1.0):
                return _error_response(
                    "maintenance_busy",
                    "附件维护操作正在进行，请稍后重试。",
                    job=snapshot,
                )
        try:
            with self._condition:
                if self._closing:
                    return _error_response("shutting_down", "应用正在关闭，未开始新的附件维护操作。")
                job = self._job
                if job is not None and job.get("state") in _ACTIVE_JOB_STATES:
                    return _error_response(
                        "maintenance_busy",
                        "已有附件维护任务正在执行，请等待当前任务结束。",
                        job=_job_snapshot(job),
                    )
            return {"ok": True, "overview": _build_overview()}
        except AttachmentMaintenanceError as exc:
            LOGGER.warning("读取附件维护信息被拒绝 code=%s", exc.code)
            return _error_response(exc.code, exc.message)
        except Exception:  # noqa: BLE001 - never leak paths or tracebacks to the page
            LOGGER.exception("读取附件维护信息异常")
            return _error_response(
                "overview_failed",
                "无法读取附件维护信息，详情已写入应用日志；请稍后重试。",
            )
        finally:
            self._action_lock.release()

    def scan(self) -> dict[str, Any]:
        return self._start_job("scan", ("scan",), self._scan_operation)

    def clean(self, confirm_token: str, confirm_word: str) -> dict[str, Any]:
        if not isinstance(confirm_word, str) or confirm_word.strip() != CONFIRM_CLEAN:
            return _error_response(
                "confirmation_required",
                "隔离清理需要输入 CLEAN 并完成确认。",
            )
        if not isinstance(confirm_token, str):
            return _error_response(
                "confirmation_required",
                "请先执行只读扫描并获取清理确认令牌。",
            )
        token = confirm_token.strip()
        if not token or len(token) > 512:
            return _error_response(
                "confirmation_required",
                "请先执行只读扫描并获取清理确认令牌。",
            )
        return self._start_job(
            "clean",
            ("clean", token),
            lambda job: self._clean_operation(job, token),
        )

    def recover(self, confirm_word: str) -> dict[str, Any]:
        if not isinstance(confirm_word, str) or confirm_word.strip() != CONFIRM_RECOVER:
            return _error_response(
                "confirmation_required",
                "恢复未完成操作需要输入 RECOVER 并完成确认。",
            )
        return self._start_job("recover", ("recover",), self._recover_operation)

    def restore(self, operation_id: str, confirm_word: str) -> dict[str, Any]:
        if not isinstance(confirm_word, str) or confirm_word.strip() != CONFIRM_RESTORE:
            return _error_response(
                "confirmation_required",
                "恢复指定操作需要输入 RESTORE 并完成确认。",
            )
        if not isinstance(operation_id, str) or not maintenance.OPERATION_ID_RE.fullmatch(operation_id):
            return _error_response("invalid_operation_id", "附件维护操作编号无效。")
        return self._start_job(
            "restore",
            ("restore", operation_id),
            lambda job: self._restore_operation(job, operation_id),
        )

    def purge(self, confirm_word: str) -> dict[str, Any]:
        if not isinstance(confirm_word, str) or confirm_word.strip() != CONFIRM_PURGE:
            return _error_response(
                "confirmation_required",
                "清理到期隔离文件需要输入 PURGE-EXPIRED 并完成确认。",
            )
        return self._start_job("purge", ("purge",), self._purge_operation)
