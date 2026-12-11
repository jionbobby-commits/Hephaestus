"""Cross-process advisory lock for the SQLite database file.

The in-process app.db_gate condition only serialises requests inside one
Python process. V2.0.2 therefore adds a small OS-level lock around every
database session and around backup/restore:

* normal sessions (legacy API and V2 API) take a shared lock;
* backup takes a shared lock while SQLite's online backup copies pages;
* restore takes an exclusive lock for the whole replace/verify/rollback window;
* table creation takes a shared lock so a restore cannot replace the file
  between create_all and the first request.

Lock files live in the system temporary directory and are keyed by the absolute
database path, so a CLI, the desktop process and a Web process all contend on
the same object even when they use different working directories. The lock is
advisory: a process that does not use this module can still write. The desktop
and CLI entry points do use it; the remaining boundary is documented in
docs/SECURITY.md.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy.engine import make_url

LOCK_DIR_ENV = "HEPHAESTUS_LOCK_DIR"
LOCK_TIMEOUT_ENV = "HEPHAESTUS_DB_LOCK_TIMEOUT"
DEFAULT_LOCK_TIMEOUT = 30.0
_POLL_INTERVAL = 0.05


class DatabaseLockTimeout(RuntimeError):
    """The database is held by another process for longer than allowed."""


def _from_url(database: str) -> Path | None:
    try:
        url = make_url(database)
    except Exception:
        return None
    if url.get_backend_name() != "sqlite":
        return None
    name = url.database
    if not name or name == ":memory:":
        return None
    return Path(name)


def sqlite_database_path(database: str | Path | None) -> Path | None:
    """Return the absolute SQLite file path, or None for non-file DBs."""
    if database is None:
        return None
    if isinstance(database, Path):
        candidate = database
    elif "://" in str(database):
        candidate = _from_url(str(database))
    else:
        candidate = Path(str(database))
    if candidate is None:
        return None
    return candidate.expanduser().resolve()


def default_timeout() -> float:
    raw = os.environ.get(LOCK_TIMEOUT_ENV, "").strip()
    if not raw:
        return DEFAULT_LOCK_TIMEOUT
    try:
        return max(0.0, float(raw))
    except ValueError:
        return DEFAULT_LOCK_TIMEOUT


def _lock_root() -> Path:
    override = os.environ.get(LOCK_DIR_ENV, "").strip()
    root = Path(override).expanduser() if override else Path(tempfile.gettempdir()) / "hephaestus-db-locks"
    root.mkdir(parents=True, exist_ok=True)
    return root


def lock_file_for(database: str | Path | None) -> Path | None:
    resolved = sqlite_database_path(database)
    if resolved is None:
        return None
    digest = hashlib.sha256(
        os.path.normcase(str(resolved)).encode("utf-8", "surrogatepass")
    ).hexdigest()[:40]
    return _lock_root() / f"db-{digest}.lock"


if os.name == "nt":  # pragma: no cover - exercised on Windows CI/dev host
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _LOCKFILE_FAIL_IMMEDIATELY = 0x00000001
    _LOCKFILE_EXCLUSIVE_LOCK = 0x00000002
    _ERROR_LOCK_VIOLATION = 33
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _OVERLAPPED(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_void_p),
            ("InternalHigh", ctypes.c_void_p),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    _kernel32.LockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_OVERLAPPED),
    ]
    _kernel32.LockFileEx.restype = wintypes.BOOL
    _kernel32.UnlockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_OVERLAPPED),
    ]
    _kernel32.UnlockFileEx.restype = wintypes.BOOL

    def _try_lock(fd: int, *, exclusive: bool) -> bool:
        flags = _LOCKFILE_FAIL_IMMEDIATELY
        if exclusive:
            flags |= _LOCKFILE_EXCLUSIVE_LOCK
        overlapped = _OVERLAPPED()
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(fd))
        if _kernel32.LockFileEx(handle, flags, 0, 1, 0, ctypes.byref(overlapped)):
            return True
        error = ctypes.get_last_error()
        if error == _ERROR_LOCK_VIOLATION:
            return False
        raise OSError(error, "LockFileEx failed")

    def _unlock(fd: int) -> None:
        overlapped = _OVERLAPPED()
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(fd))
        _kernel32.UnlockFileEx(handle, 0, 1, 0, ctypes.byref(overlapped))


else:  # pragma: no cover - exercised on POSIX CI
    import fcntl

    def _try_lock(fd: int, *, exclusive: bool) -> bool:
        operation = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        try:
            fcntl.flock(fd, operation | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextmanager
def database_file_lock(
    database: str | Path | None,
    *,
    shared: bool = False,
    exclusive: bool = False,
    timeout: float | None = None,
) -> Iterator[None]:
    """Hold an OS advisory lock for database.

    Exactly one of shared / exclusive should be true. Passing neither takes an
    exclusive lock, which is the safe default for callers that do not specify.
    A non-SQLite or in-memory URL is a no-op.
    """
    if database is None:
        yield
        return
    if shared and exclusive:
        raise ValueError("shared and exclusive are mutually exclusive")
    exclusive = exclusive or not shared
    lock_path = lock_file_for(database)
    if lock_path is None:
        yield
        return
    if lock_path.is_symlink():
        raise DatabaseLockTimeout("数据库锁路径是符号链接，已拒绝。")
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    acquired = False
    try:
        budget = default_timeout() if timeout is None else max(0.0, timeout)
        deadline = time.monotonic() + budget
        while True:
            try:
                if _try_lock(fd, exclusive=exclusive):
                    acquired = True
                    break
            except OSError as exc:
                raise DatabaseLockTimeout(f"无法获取数据库锁：{exc}") from exc
            if time.monotonic() >= deadline:
                mode = "独占" if exclusive else "共享"
                raise DatabaseLockTimeout(
                    f"数据库正被其他 Hephaestus 进程使用，{budget:g} 秒内无法获取{mode}访问锁。"
                )
            time.sleep(_POLL_INTERVAL)
        yield
    finally:
        if acquired:
            try:
                _unlock(fd)
            except OSError:
                pass
        os.close(fd)
