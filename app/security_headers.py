"""Security response headers for the local Hephaestus web surface.

The CSP is intentionally strict for the application shell: scripts are
same-origin only, no eval, no framing, and no third-party connections. Inline
styles remain allowed because the existing UI uses many style attributes; the
documented residual risk is limited to CSS injection, not script execution.

The interactive API documentation is served by Swagger UI / ReDoc from
FastAPI's CDN-backed defaults. Those two development-only pages receive a
narrowly relaxed policy so `/docs` keeps working; the application itself never
uses that policy.
"""
from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send

APP_CSP = (
    "default-src 'self'; "
    "base-uri 'self'; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "frame-src 'none'; "
    "form-action 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "worker-src 'none'"
)

DOCS_CSP = (
    "default-src 'self'; "
    "base-uri 'self'; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "form-action 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.jsdelivr.net; "
    "font-src 'self' data: https://cdn.jsdelivr.net; "
    "connect-src 'self'"
)

STATIC_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (
        b"permissions-policy",
        b"camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    ),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
)


def _is_docs_path(path: str) -> bool:
    return (
        path == "/docs"
        or path.startswith("/docs/")
        or path == "/redoc"
        or path.startswith("/redoc/")
    )


def _append_header(headers: list[tuple[bytes, bytes]], name: bytes, value: bytes) -> None:
    if any(existing.lower() == name for existing, _ in headers):
        return
    headers.append((name, value))


class SecurityHeadersMiddleware:
    """Add browser hardening headers without wrapping the response body."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        csp = DOCS_CSP if _is_docs_path(scope.get("path", "")) else APP_CSP

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                for name, value in STATIC_HEADERS:
                    _append_header(headers, name, value)
                _append_header(
                    headers,
                    b"content-security-policy",
                    csp.encode("ascii"),
                )
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
