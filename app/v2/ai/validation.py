"""Sanitise request-validation errors before they leave the API.

FastAPI/Pydantic diagnostics can include the rejected input, a validator
context exception, or an upstream URL. None of those are needed by callers.
The public validation contract is deliberately an allow-list: only a bounded
location and static error type/message leave this boundary.
"""
from __future__ import annotations

import re
from typing import Any

from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

_SAFE_LOCATION_PART = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,63}\Z")
_SECRET_LOCATION_VALUE = re.compile(
    r"sk-[A-Za-z0-9_-]{8,}|Bearer\s+[A-Za-z0-9._~+/-]{8,}|X-Hephaestus-Capability|PRIVATE KEY",
    re.IGNORECASE,
)


def _safe_location(location: Any) -> list[str | int]:
    if not isinstance(location, (list, tuple)):
        return ["<input>"]
    safe: list[str | int] = []
    for part in location:
        if type(part) is int:
            safe.append(part)
        elif isinstance(part, str) and _SAFE_LOCATION_PART.fullmatch(part) and not _SECRET_LOCATION_VALUE.search(part):
            safe.append(part)
        else:
            safe.append("<redacted>")
    return safe


def sanitize_validation_errors(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return only location/type/message; never propagate input, ctx or urls."""
    sanitized: list[dict[str, Any]] = []
    for error in errors:
        if not isinstance(error, dict):
            continue
        kind = error.get("type")
        message = error.get("msg")
        sanitized.append({
            "loc": _safe_location(error.get("loc")),
            "type": kind if isinstance(kind, str) else "validation_error",
            "msg": message if isinstance(message, str) else "请求参数无效",
        })
    return sanitized


_AI_PREFIX = "/api/v2/ai"


def _is_ai_path(request) -> bool:
    path = getattr(getattr(request, "url", None), "path", "")
    return path.startswith(_AI_PREFIX)


def _ai_error(status_code: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "provider_id": None,
                "retryable": False,
                "details": details or {},
            }
        },
    )


async def validation_exception_handler(request, exc: RequestValidationError) -> JSONResponse:
    errors = jsonable_encoder(sanitize_validation_errors(exc.errors()))
    if _is_ai_path(request):
        # AI routes share one error envelope, including framework-level 422s.
        return _ai_error(
            422,
            "invalid_request",
            "请求参数校验失败",
            {"errors": errors},
        )
    return JSONResponse(status_code=422, content={"detail": errors})
