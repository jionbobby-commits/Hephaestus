"""Request-size guard for multipart attachment uploads.

Starlette parses a multipart body before the route function runs, so the file
size check inside the service happens too late to protect memory or temporary
storage.  This middleware caps the whole request body first and only then
replays the bounded bytes to the application.
"""
from __future__ import annotations

import json
import re

from app.v2.attachments import _human_size, get_max_upload_body_bytes, get_max_upload_bytes

_UPLOAD_PATH = re.compile(r"^/api/v2/notes/[^/]+/attachments/?$")


def _json_response(status_code: int, code: str, message: str) -> dict:
    body = json.dumps({"detail": message, "code": code}, ensure_ascii=False).encode("utf-8")
    return {
        "type": "http.response.start",
        "status": status_code,
        "headers": [
            (b"content-type", b"application/json; charset=utf-8"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
    }, body


class AttachmentUploadLimitMiddleware:
    """Pure ASGI middleware: reject oversized POSTs before multipart parsing."""

    def __init__(self, app) -> None:
        self.app = app

    async def _reject(self, send, status_code: int, code: str, message: str) -> None:
        start, body = _json_response(status_code, code, message)
        await send(start)
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send) -> None:
        if (
            scope.get("type") != "http"
            or scope.get("method") != "POST"
            or not _UPLOAD_PATH.match(str(scope.get("path") or ""))
        ):
            await self.app(scope, receive, send)
            return

        limit = get_max_upload_body_bytes()
        message = f"上传请求超过大小限制（附件最大 {_human_size(get_max_upload_bytes())}）。"
        for key, value in scope.get("headers") or []:
            if key.lower() != b"content-length":
                continue
            try:
                length = int(value.decode("ascii").strip())
            except (UnicodeDecodeError, ValueError):
                continue
            if length > limit:
                await self._reject(send, 413, "file_too_large", message)
                return

        chunks: list[bytes] = []
        total = 0
        more_body = True
        while more_body:
            incoming = await receive()
            if incoming["type"] == "http.disconnect":
                return
            if incoming["type"] != "http.request":
                continue
            chunk = incoming.get("body", b"")
            if not isinstance(chunk, (bytes, bytearray)):
                await self._reject(send, 400, "invalid_request", "请求体格式不合法。")
                return
            if chunk:
                total += len(chunk)
                if total > limit:
                    await self._reject(send, 413, "file_too_large", message)
                    return
                chunks.append(bytes(chunk))
            more_body = bool(incoming.get("more_body", False))

        body = b"".join(chunks)
        delivered = False

        async def replay_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay_receive, send)
