import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.exception_handlers import http_exception_handler as default_http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.database import create_db
from app.release import release_info
from app.version import APP_VERSION
from app.security_headers import SecurityHeadersMiddleware
from app.routers import notes, state
from app.v2.ai.capability import ensure_capability_token
from app.v2.ai.middleware import AISecurityMiddleware
from app.v2.ai.validation import validation_exception_handler
from app.v2.api import router as v2_router
from app.v2.attachment_middleware import AttachmentUploadLimitMiddleware

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    # C2.1: the token lives only in memory. Desktop sets it before importing
    # this module; web deployments must provision it explicitly.
    ensure_capability_token()
    create_db()
    if os.getenv("HEPHAESTUS_DESKTOP") == "1":
        # A brand-new desktop install has no snapshot to migrate, so create the
        # V2 schema only while the database is still completely empty. Any
        # existing note or frontend_state row keeps the explicit B1 flow.
        from app.v2.bootstrap import bootstrap_empty_v2

        try:
            result = bootstrap_empty_v2()
            logging.getLogger("hephaestus").info("V2 bootstrap: %s", result)
        except Exception:
            logging.getLogger("hephaestus").exception(
                "V2 bootstrap failed; continuing in legacy mode"
            )
    yield


app = FastAPI(title="Hephaestus", version=APP_VERSION, lifespan=lifespan)
# Never echo api_key/key_ref values back in FastAPI's 422 diagnostics.
app.add_exception_handler(RequestValidationError, validation_exception_handler)


_AI_ERROR_CODES = {
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "invalid_request",
    429: "too_many_requests",
    503: "service_unavailable",
}


def _database_error(exc: OperationalError) -> tuple[str, str, bool]:
    """Translate SQLAlchemy/SQLite failures into a stable, user-safe response."""
    text = str(exc).lower()
    if "locked" in text or "busy" in text:
        return (
            "database_locked",
            "数据库暂时被占用，请关闭其他 Hephaestus 窗口或稍后重试。",
            True,
        )
    if "readonly" in text or "read-only" in text or "unable to open" in text:
        return (
            "database_unavailable",
            "数据库无法写入，请检查数据目录权限或磁盘空间。",
            True,
        )
    if "disk i/o" in text or "full" in text:
        return (
            "disk_io_error",
            "写入数据库失败，请检查磁盘空间后重试。",
            True,
        )
    return (
        "database_error",
        "数据库操作失败，请稍后重试；原始数据库文件未被删除。",
        True,
    )


@app.exception_handler(OperationalError)
async def database_exception_handler(request, exc: OperationalError):
    code, message, retryable = _database_error(exc)
    # Do not log the exception text: SQLAlchemy includes the SQL statement and
    # bound parameters, which may contain note titles or content.
    logging.getLogger("hephaestus").warning(
        "数据库操作失败: code=%s path=%s error_type=%s",
        code,
        request.url.path,
        type(exc).__name__,
    )
    if request.url.path.startswith("/api/v2/ai"):
        content = {
            "error": {
                "code": code,
                "message": message,
                "provider_id": None,
                "retryable": retryable,
                "details": {},
            }
        }
    else:
        content = {"error": code, "message": message, "retryable": retryable}
    return JSONResponse(
        status_code=503,
        content=content,
        headers={"Retry-After": "2"},
    )


@app.exception_handler(StarletteHTTPException)
async def ai_http_exception_handler(request, exc: StarletteHTTPException):
    """Keep dependency/framework errors on AI routes in the same envelope."""
    if not request.url.path.startswith("/api/v2/ai"):
        return await default_http_exception_handler(request, exc)
    message = exc.detail if isinstance(exc.detail, str) else "请求失败"
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": _AI_ERROR_CODES.get(exc.status_code, "http_error"),
                "message": message,
                "provider_id": None,
                "retryable": exc.status_code in {429, 503},
                "details": {},
            }
        },
        headers=getattr(exc, "headers", None),
    )
# Cap multipart attachment uploads before Starlette parses them. Added before
# the AI boundary so the AI guard still runs inside the shared security headers.
app.add_middleware(AttachmentUploadLimitMiddleware)
# Local-only boundary for AI routes: Host/Origin validation and a body cap.
app.add_middleware(AISecurityMiddleware)
# Strict CSP and browser hardening for every response. Added last so it wraps
# the AI boundary as well (Starlette treats the most recently added middleware
# as the outermost layer).
app.add_middleware(SecurityHeadersMiddleware)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(notes.router)
app.include_router(state.router)
app.include_router(v2_router)


@app.get("/", include_in_schema=False)
def read_root():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health", tags=["系统"])
def health():
    return {"status": "ok"}


@app.get("/api/release", tags=["系统"])
def release():
    return release_info()


@app.get("/download/windows", include_in_schema=False)
def download_windows():
    return RedirectResponse(release_info()["download_url"], status_code=307)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)