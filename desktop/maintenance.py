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
import re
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
_TERMINAL_JOB_STATES = frozenset({"succeeded", "partial_failure", "failed", "waiting_recovery", "interrupted"})
_JOB_RECORD_FORMAT = "hephaestus-attachment-maintenance-job"
_JOB_RECORD_VERSION = 1
_JOB_RECORD_FILE_NAME = "job-state.json"
_JOB_RECORD_MAX_BYTES = 512 * 1024
_JOB_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_JOB_RECORD_TEMP_RE = re.compile(r"^[.]job-state[.]json[.][0-9a-f]{32}[.]tmp$")
_JOB_RECORD_TEMP_STALE_SECONDS = 24 * 60 * 60
_JOB_RECORD_TEMP_ITEM_LIMIT = 50
_JOB_RECORD_TEMP_ISSUE_LIMIT = 20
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


def _utc_timestamp_iso(timestamp: float) -> str:
    try:
        return (
            datetime.fromtimestamp(timestamp, tz=timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )
    except (OverflowError, OSError, ValueError):
        return ""


def _inspect_job_state_temp_files(
    config: Any,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Read-only metadata check for our own atomic-write leftovers.

    Matching is deliberately limited to the exact temporary name produced by
    _atomic_write_job_record. File contents are never opened or parsed, and
    nothing is created, removed, renamed or moved.
    """
    checked_at = time.time() if now is None else now
    directory = config.maintenance_dir
    result: dict[str, Any] = {
        "available": False,
        "directory_exists": False,
        "threshold_seconds": _JOB_RECORD_TEMP_STALE_SECONDS,
        "inspected_at": _utc_timestamp_iso(checked_at),
        "total_count": 0,
        "total_bytes": 0,
        "stale_count": 0,
        "stale_bytes": 0,
        "recent_count": 0,
        "recent_bytes": 0,
        "uncertain_count": 0,
        "uncertain_bytes": 0,
        "abnormal_count": 0,
        "items": [],
        "issues": [],
        "truncated": False,
        "issues_truncated": False,
    }
    try:
        directory_info = os.lstat(directory)
    except FileNotFoundError:
        return result
    except OSError:
        result["issues"].append("无法读取维护目录元数据，未执行任务状态临时文件诊断。")
        return result
    result["directory_exists"] = True
    if stat.S_ISLNK(directory_info.st_mode) or not stat.S_ISDIR(directory_info.st_mode):
        result["issues"].append("维护目录不是真实目录（可能是符号链接或其他文件），已跳过诊断。")
        return result
    try:
        with os.scandir(directory) as entries:
            names = sorted(
                entry.name
                for entry in entries
                if _JOB_RECORD_TEMP_RE.fullmatch(entry.name)
            )
    except OSError:
        result["issues"].append("无法读取维护目录，未执行任务状态临时文件诊断。")
        return result
    result["available"] = True
    issues: list[str] = []
    issues_truncated = False

    def add_issue(message: str) -> None:
        nonlocal issues_truncated
        if len(issues) < _JOB_RECORD_TEMP_ISSUE_LIMIT:
            issues.append(message)
        else:
            issues_truncated = True

    all_items: list[dict[str, Any]] = []
    for name in names:
        path = directory / name
        try:
            info = os.lstat(path)
        except OSError:
            result["abnormal_count"] += 1
            add_issue(name + "：无法读取文件元数据，未作判断。")
            continue
        if stat.S_ISLNK(info.st_mode):
            result["abnormal_count"] += 1
            add_issue(name + "：是符号链接，已拒绝跟随，未读取元数据或内容。")
            continue
        if not stat.S_ISREG(info.st_mode):
            result["abnormal_count"] += 1
            add_issue(name + "：不是普通文件，已跳过，未读取内容。")
            continue
        size = max(0, int(info.st_size))
        modified_at = float(info.st_mtime)
        age = checked_at - modified_at
        modified_iso = _utc_timestamp_iso(modified_at)
        if not modified_iso or age < 0:
            state = "uncertain"
        elif age > _JOB_RECORD_TEMP_STALE_SECONDS:
            state = "stale"
        else:
            state = "recent"
        result["total_count"] += 1
        result["total_bytes"] += size
        if state == "stale":
            result["stale_count"] += 1
            result["stale_bytes"] += size
        elif state == "recent":
            result["recent_count"] += 1
            result["recent_bytes"] += size
        else:
            result["uncertain_count"] += 1
            result["uncertain_bytes"] += size
        all_items.append(
            {
                "name": name,
                "size": size,
                "modified_at": modified_iso,
                "age_seconds": int(age),
                "state": state,
            }
        )
    order = {"stale": 0, "uncertain": 1, "recent": 2}
    all_items.sort(
        key=lambda item: (
            order.get(str(item.get("state")), 3),
            1 if item.get("modified_at") == "" else 0,
            str(item.get("name", "")),
        )
    )
    result["truncated"] = len(all_items) > _JOB_RECORD_TEMP_ITEM_LIMIT
    result["items"] = all_items[:_JOB_RECORD_TEMP_ITEM_LIMIT]
    result["issues"] = issues
    result["issues_truncated"] = issues_truncated
    return result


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
    job_state_temp_files = _inspect_job_state_temp_files(config)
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
        "job_state_temp_files": job_state_temp_files,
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
    result_summary = job.get("result_summary")
    return {
        "job_id": job["job_id"],
        "action": job["action"],
        "state": state,
        "stage": job.get("stage"),
        "message": job.get("message", ""),
        "created_at": job.get("created_at"),
        "started_at": job.get("started_at"),
        "updated_at": job.get("updated_at"),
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
        "result_summary": copy.deepcopy(result_summary) if isinstance(result_summary, dict) else None,
        "result_unknown": bool(job.get("result_unknown")),
        "previous_run": bool(job.get("previous_run")),
        "active": state in _ACTIVE_JOB_STATES,
    }


_RESULT_SUMMARY_NUMERIC_FIELDS: dict[str, tuple[str, ...]] = {
    "scan": ("records", "files", "bytes", "eligible_count", "eligible_bytes"),
    "clean": ("quarantined_count", "quarantined_bytes", "target_count"),
    "recover": ("operations_count", "error_count"),
    "restore": ("target_count",),
    "purge": ("deleted_count", "deleted_bytes"),
}
_RESULT_SUMMARY_TEXT_FIELDS: dict[str, tuple[str, ...]] = {
    "scan": (),
    "clean": ("status", "quarantine_until"),
    "recover": ("status",),
    "restore": ("status", "mode"),
    "purge": ("status",),
}


def _sanitize_result_summary(action: object, raw: object) -> dict[str, Any] | None:
    """Keep only small, display-safe final-result counts and status values."""
    if not isinstance(action, str) or not isinstance(raw, dict):
        return None
    numeric_keys = _RESULT_SUMMARY_NUMERIC_FIELDS.get(action)
    text_keys = _RESULT_SUMMARY_TEXT_FIELDS.get(action)
    if numeric_keys is None or text_keys is None:
        return None
    summary: dict[str, Any] = {}
    for key in numeric_keys:
        value = _nonnegative_int(raw.get(key))
        if value is not None:
            summary[key] = value
    for key in text_keys:
        value = _text(raw.get(key), 60)
        if value:
            summary[key] = value
    return summary or None


def _result_summary_from_result(action: str, result: object) -> dict[str, Any] | None:
    if not isinstance(result, dict):
        return None
    status = _text(result.get("status"), 60)
    if action == "scan":
        summary = result.get("summary") if isinstance(result.get("summary"), dict) else {}
        preview = result.get("cleanup_preview") if isinstance(result.get("cleanup_preview"), dict) else {}
        data = {
            "records": summary.get("records"),
            "files": summary.get("files"),
            "bytes": summary.get("bytes"),
            "eligible_count": preview.get("eligible_count"),
            "eligible_bytes": preview.get("eligible_bytes"),
        }
    elif action == "clean":
        targets = result.get("targets")
        data = {
            "status": status,
            "quarantined_count": result.get("quarantined_count"),
            "quarantined_bytes": result.get("quarantined_bytes"),
            "target_count": len(targets) if isinstance(targets, list) else None,
            "quarantine_until": result.get("quarantine_until"),
        }
    elif action == "recover":
        operations = result.get("operations")
        errors = result.get("errors")
        data = {
            "status": status,
            "operations_count": len(operations) if isinstance(operations, list) else None,
            "error_count": len(errors) if isinstance(errors, list) else None,
        }
    elif action == "restore":
        targets = result.get("targets")
        data = {
            "status": status,
            "mode": result.get("mode"),
            "target_count": len(targets) if isinstance(targets, list) else None,
        }
    elif action == "purge":
        data = {
            "status": status,
            "deleted_count": result.get("deleted_count"),
            "deleted_bytes": result.get("deleted_bytes"),
        }
    else:
        return None
    return _sanitize_result_summary(action, data)


def _job_record_time(value: object) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or maintenance._parse_iso(value) is None:
        raise ValueError("invalid job timestamp")
    return _text(value, 40)


def _job_record_error(value: object) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None
    code = _text(value.get("code"), 80)
    message = _text(value.get("message"))
    if not code and not message:
        return None
    return {"code": code or "maintenance_failed", "message": message}


def _job_record_payload(job: dict[str, Any]) -> dict[str, Any]:
    action = job.get("action")
    raw_operation_id = job.get("operation_id")
    operation_id = (
        raw_operation_id
        if isinstance(raw_operation_id, str) and maintenance.OPERATION_ID_RE.fullmatch(raw_operation_id)
        else None
    )
    return {
        "format": _JOB_RECORD_FORMAT,
        "version": _JOB_RECORD_VERSION,
        "job_id": job.get("job_id"),
        "operation": action,
        "state": job.get("state"),
        "stage": _text(job.get("stage"), 40),
        "message": _text(job.get("message")),
        "created_at": _text(job.get("created_at"), 40) or None,
        "started_at": _text(job.get("started_at"), 40) or None,
        "updated_at": _text(job.get("updated_at"), 40) or None,
        "finished_at": _text(job.get("finished_at"), 40) or None,
        "total_count": _nonnegative_int(job.get("total_count")),
        "processed_count": _nonnegative_int(job.get("processed_count")),
        "succeeded_count": _nonnegative_int(job.get("succeeded_count")),
        "skipped_count": _nonnegative_int(job.get("skipped_count")),
        "failed_count": _nonnegative_int(job.get("failed_count")),
        "failures": _summarize_failures(job.get("failures")),
        "pending_recovery": bool(job.get("pending_recovery")),
        "operation_id": operation_id,
        "error": _job_record_error(job.get("error")),
        "result_summary": _sanitize_result_summary(action, job.get("result_summary")),
        "result_unknown": bool(job.get("result_unknown")),
        "interrupted_from": _text(job.get("interrupted_from"), 20) or None,
    }


def _job_from_record(record: object) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("invalid job record")
    if record.get("format") != _JOB_RECORD_FORMAT or record.get("version") != _JOB_RECORD_VERSION:
        raise ValueError("invalid job record format")
    job_id = record.get("job_id")
    if not isinstance(job_id, str) or not _JOB_ID_RE.fullmatch(job_id):
        raise ValueError("invalid job id")
    action = record.get("operation")
    if not isinstance(action, str) or action not in _ACTION_LABELS:
        raise ValueError("invalid job operation")
    state = record.get("state")
    if not isinstance(state, str) or (state not in _ACTIVE_JOB_STATES and state not in _TERMINAL_JOB_STATES):
        raise ValueError("invalid job state")
    raw_operation_id = record.get("operation_id")
    operation_id = (
        raw_operation_id
        if isinstance(raw_operation_id, str) and maintenance.OPERATION_ID_RE.fullmatch(raw_operation_id)
        else None
    )
    return {
        "job_id": job_id,
        "action": action,
        "state": state,
        "stage": _text(record.get("stage"), 40) or state,
        "message": _text(record.get("message")),
        "created_at": _job_record_time(record.get("created_at")),
        "started_at": _job_record_time(record.get("started_at")),
        "updated_at": _job_record_time(record.get("updated_at")),
        "finished_at": _job_record_time(record.get("finished_at")),
        "total_count": _nonnegative_int(record.get("total_count")),
        "processed_count": _nonnegative_int(record.get("processed_count")),
        "succeeded_count": _nonnegative_int(record.get("succeeded_count")),
        "skipped_count": _nonnegative_int(record.get("skipped_count")),
        "failed_count": _nonnegative_int(record.get("failed_count")),
        "failures": _summarize_failures(record.get("failures")),
        "pending_recovery": bool(record.get("pending_recovery")),
        "operation_id": operation_id,
        "error": _job_record_error(record.get("error")),
        "result": None,
        "result_summary": _sanitize_result_summary(action, record.get("result_summary")),
        "result_unknown": bool(record.get("result_unknown")),
        "request_key": None,
        "previous_run": True,
        "interrupted_from": _text(record.get("interrupted_from"), 20) or None,
    }


def _read_job_record(config: Any) -> tuple[dict[str, Any] | None, str | None]:
    path = config.maintenance_dir / _JOB_RECORD_FILE_NAME
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None, None
    except OSError:
        return None, "上一次附件维护任务记录无法读取，无法确认最终结果。"
    if stat.S_ISLNK(info.st_mode):
        return None, "上一次附件维护任务记录路径是符号链接，已拒绝读取。"
    if not stat.S_ISREG(info.st_mode):
        return None, "上一次附件维护任务记录不是普通文件，无法确认最终结果。"
    if info.st_size > _JOB_RECORD_MAX_BYTES:
        return None, "上一次附件维护任务记录超出大小限制，无法确认最终结果。"
    try:
        with open(path, "rb") as handle:
            raw = handle.read(_JOB_RECORD_MAX_BYTES + 1)
        if len(raw) > _JOB_RECORD_MAX_BYTES:
            return None, "上一次附件维护任务记录超出大小限制，无法确认最终结果。"
        record = json.loads(raw.decode("utf-8"))
        return _job_from_record(record), None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        LOGGER.warning("附件维护任务状态记录无法解析")
        return None, "上一次附件维护任务记录已损坏或格式无效，无法确认最终结果。"


def _atomic_write_job_record(config: Any, payload: dict[str, Any]) -> None:
    directory = config.maintenance_dir
    maintenance._ensure_real_directory(directory)
    path = directory / _JOB_RECORD_FILE_NAME
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        info = None
    except OSError as exc:
        raise AttachmentMaintenanceError(
            "job_record_unavailable",
            "无法访问附件维护任务状态记录。",
        ) from exc
    if info is not None and (stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode)):
        raise AttachmentMaintenanceError(
            "job_record_invalid",
            "附件维护任务状态记录路径不是普通文件，已拒绝覆盖。",
        )
    data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    if len(data) > _JOB_RECORD_MAX_BYTES:
        raise AttachmentMaintenanceError(
            "job_record_too_large",
            "附件维护任务状态记录超出大小限制。",
        )
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    replaced = False
    try:
        with open(temp, "xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
        replaced = True
        maintenance._fsync_directory(directory)
    except AttachmentMaintenanceError:
        raise
    except OSError as exc:
        raise AttachmentMaintenanceError(
            "job_record_write_failed",
            "无法保存附件维护任务状态记录。",
        ) from exc
    finally:
        if not replaced:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass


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
    finished.  A small lifecycle record is persisted under the maintenance data
    directory so a later process can recognize the previous run; durable operation
    journals and maintenance locks are still owned by
    app.v2.attachment_maintenance, and a task found active after a restart is
    reported as interrupted and is never replayed automatically.
    """

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._persist_lock = threading.Lock()
        self._closing = False
        self._action_lock = threading.Lock()
        self._job: dict[str, Any] | None = None
        self._restore_previous_job()

    def _persist_job_locked(self, job: dict[str, Any]) -> bool:
        """Write the current job record.  Caller must hold self._condition."""
        if self._job is not job:
            return False
        try:
            with self._persist_lock:
                config = maintenance.resolve_maintenance_config()
                payload = _job_record_payload(job)
                _atomic_write_job_record(config, payload)
            return True
        except AttachmentMaintenanceError as exc:
            LOGGER.warning(
                "附件维护任务状态记录写入失败 job_id=%s code=%s",
                job.get("job_id"),
                exc.code,
            )
        except Exception:  # noqa: BLE001 - persistence must never crash the worker
            LOGGER.warning(
                "附件维护任务状态记录写入异常 job_id=%s",
                job.get("job_id"),
                exc_info=True,
            )
        return False

    def _install_startup_issue(self, issue: str) -> None:
        now = _job_now()
        pending = self._pending_recovery_exists()
        job: dict[str, Any] = {
            "job_id": uuid.uuid4().hex,
            "action": "unknown",
            "state": "interrupted",
            "stage": "interrupted",
            "message": (
                f"{issue}未自动重新执行任何操作，请先检查附件维护日志和待恢复操作，"
                "再重新扫描确认当前状态。"
            ),
            "created_at": now,
            "started_at": None,
            "updated_at": now,
            "finished_at": None,
            "total_count": None,
            "processed_count": None,
            "succeeded_count": None,
            "skipped_count": None,
            "failed_count": None,
            "failures": [],
            "pending_recovery": pending,
            "operation_id": None,
            "error": {"code": "job_record_unreadable", "message": issue},
            "result": None,
            "result_summary": None,
            "result_unknown": True,
            "request_key": None,
            "previous_run": True,
            "interrupted_from": None,
        }
        with self._condition:
            self._job = job

    def _restore_previous_job(self) -> None:
        """Load the last lifecycle record without touching DB or attachment files."""
        try:
            config = maintenance.resolve_maintenance_config()
        except Exception:  # noqa: BLE001 - startup must not fail on a bad data dir
            LOGGER.warning("附件维护配置不可用，无法读取上一次任务状态记录", exc_info=True)
            self._install_startup_issue("无法读取附件维护任务状态记录，无法确认上一次任务结果。")
            return
        try:
            record, issue = _read_job_record(config)
        except Exception:  # noqa: BLE001 - startup must not fail on an unreadable file
            LOGGER.warning("读取附件维护任务状态记录异常", exc_info=True)
            record, issue = None, "上一次附件维护任务记录无法读取，无法确认最终结果。"
        if record is None:
            if issue:
                self._install_startup_issue(issue)
            return
        pending = self._pending_recovery_exists()
        was_active = record.get("state") in _ACTIVE_JOB_STATES
        with self._condition:
            if was_active:
                original = record.get("state")
                record.update(
                    state="interrupted",
                    stage="interrupted",
                    message=(
                        "上一次附件维护任务在应用退出或系统重启期间中断，最终结果未知；"
                        "未自动重新执行隔离、恢复或清理操作。请先检查附件维护日志和待恢复操作，"
                        "再重新扫描确认当前状态。"
                    ),
                    updated_at=_job_now(),
                    finished_at=None,
                    pending_recovery=bool(record.get("pending_recovery") or pending),
                    error={
                        "code": "interrupted",
                        "message": "上次任务在执行期间中断，未自动重放，最终结果未知。",
                    },
                    result=None,
                    result_summary=None,
                    result_unknown=True,
                    previous_run=True,
                    interrupted_from=original if original in _ACTIVE_JOB_STATES else None,
                )
            else:
                record["pending_recovery"] = bool(record.get("pending_recovery") or pending)
                record["previous_run"] = True
            self._job = record
            if was_active:
                persisted = self._persist_job_locked(record)
                LOGGER.info(
                    "识别到上次附件维护任务中断 job_id=%s original_state=%s persisted=%s",
                    record.get("job_id"),
                    record.get("interrupted_from"),
                    persisted,
                )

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
            fields["updated_at"] = _job_now()
            job.update(fields)
            self._persist_job_locked(job)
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
            created_at = _job_now()
            job: dict[str, Any] = {
                "job_id": uuid.uuid4().hex,
                "action": action,
                "state": "queued",
                "stage": "queued",
                "message": "等待执行附件维护任务。",
                "created_at": created_at,
                "started_at": None,
                "updated_at": created_at,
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
                "result_summary": None,
                "result_unknown": False,
                "request_key": request_key,
                "previous_run": False,
                "interrupted_from": None,
            }
            self._job = job
            if not self._persist_job_locked(job):
                message = "无法保存附件维护任务状态记录，任务未启动。"
                finished = _job_now()
                job.update(
                    state="failed",
                    stage="failed",
                    message=message,
                    updated_at=finished,
                    finished_at=finished,
                    failures=[{"reason_code": "job_record_failed", "reason": message}],
                    error={"code": "job_record_failed", "message": message},
                    result=None,
                    result_summary=None,
                    result_unknown=True,
                )
                self._persist_job_locked(job)
                self._condition.notify_all()
                return _error_response(
                    "job_record_failed",
                    message,
                    job=_job_snapshot(job),
                )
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
                finished = _job_now()
                job.update(
                    state="failed",
                    stage="failed",
                    message=message,
                    updated_at=finished,
                    finished_at=finished,
                    error={"code": "maintenance_failed", "message": message},
                    failures=[{"reason_code": "maintenance_failed", "reason": message}],
                    result_summary=None,
                    result_unknown=False,
                )
                self._persist_job_locked(job)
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
                now = _job_now()
                job["state"] = "running"
                job["started_at"] = now
                job["updated_at"] = now
                job["stage"] = stage
                job["message"] = message
                self._persist_job_locked(job)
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
                    still_active = self._job is job and job.get("state") in _ACTIVE_JOB_STATES
                    pending = bool(job.get("pending_recovery"))
                if still_active:
                    message = "附件维护任务未能正常结束，请重新扫描并查看当前状态。"
                    self._finish_job_error(
                        job,
                        "maintenance_failed",
                        message,
                        pending=pending,
                        waiting=job["action"] != "scan" and pending,
                    )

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
        result_summary = _result_summary_from_result(job["action"], result)
        result_unknown = bool(derived.get("unknown"))
        pending_recovery = bool(derived["pending_recovery"])
        operation_id = derived["operation_id"]
        finished_at = _job_now()
        with self._condition:
            if self._job is not job:
                return
            job.update(
                state=state,
                stage=state,
                message=message,
                updated_at=finished_at,
                finished_at=finished_at,
                total_count=derived["total_count"],
                processed_count=derived["processed_count"],
                succeeded_count=derived["succeeded_count"],
                skipped_count=derived["skipped_count"],
                failed_count=derived["failed_count"],
                failures=_summarize_failures(derived["failures"]),
                pending_recovery=pending_recovery,
                operation_id=operation_id,
                error=error,
                result=result,
                result_summary=result_summary,
                result_unknown=result_unknown,
            )
            persisted = self._persist_job_locked(job)
            if not persisted:
                unknown_message = (
                    "任务已结束，但无法保存任务状态记录，无法确认最终结果；"
                    "请先检查附件维护日志和当前存储状态，再重新扫描。"
                )
                failed_at = _job_now()
                job.update(
                    state="failed",
                    stage="failed",
                    message=unknown_message,
                    updated_at=failed_at,
                    finished_at=failed_at,
                    total_count=None,
                    processed_count=None,
                    succeeded_count=None,
                    skipped_count=None,
                    failed_count=None,
                    failures=[
                        {"reason_code": "job_record_failed", "reason": unknown_message}
                    ],
                    pending_recovery=pending_recovery,
                    operation_id=operation_id,
                    error={"code": "job_record_failed", "message": unknown_message},
                    result=None,
                    result_summary=None,
                    result_unknown=True,
                )
                self._persist_job_locked(job)
                state = "failed"
            final_state = job.get("state")
            final_succeeded = job.get("succeeded_count")
            final_skipped = job.get("skipped_count")
            final_failed = job.get("failed_count")
            final_pending = job.get("pending_recovery")
            final_unknown = job.get("result_unknown")
            final_error = job.get("error")
            self._condition.notify_all()
        LOGGER.info(
            "附件维护任务完成 job_id=%s action=%s state=%s succeeded=%s skipped=%s failed=%s pending=%s persisted=%s",
            job["job_id"],
            job["action"],
            final_state,
            final_succeeded,
            final_skipped,
            final_failed,
            final_pending,
            persisted,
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
        pending_recovery = bool(pending or waiting)
        result_unknown = code == "maintenance_failed"
        finished_at = _job_now()
        with self._condition:
            if self._job is not job:
                return
            job.update(
                state=state,
                stage=state,
                message=message,
                updated_at=finished_at,
                finished_at=finished_at,
                processed_count=None,
                succeeded_count=None,
                skipped_count=None,
                failed_count=None,
                failures=[failure],
                pending_recovery=pending_recovery,
                error={"code": code, "message": message},
                result=None,
                result_summary=None,
                result_unknown=result_unknown,
            )
            persisted = self._persist_job_locked(job)
            if not persisted:
                unknown_message = (
                    "任务已结束，但无法保存任务状态记录，无法确认最终结果；"
                    "请先检查附件维护日志和当前存储状态，再重新扫描。"
                )
                failed_at = _job_now()
                job.update(
                    state="failed",
                    stage="failed",
                    message=unknown_message,
                    updated_at=failed_at,
                    finished_at=failed_at,
                    failures=[
                        {"reason_code": "job_record_failed", "reason": unknown_message}
                    ],
                    pending_recovery=pending_recovery,
                    error={"code": "job_record_failed", "message": unknown_message},
                    result=None,
                    result_summary=None,
                    result_unknown=True,
                )
                self._persist_job_locked(job)
            final_state = job.get("state")
            final_error = job.get("error")
            self._condition.notify_all()
        LOGGER.info(
            "附件维护任务结束 job_id=%s action=%s state=%s code=%s persisted=%s",
            job["job_id"],
            job["action"],
            final_state,
            (final_error or {}).get("code") if isinstance(final_error, dict) else code,
            persisted,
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
