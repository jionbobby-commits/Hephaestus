"""Process-wide reader/writer gate for the SQLite database.

SQLite itself serialises writers, but a restore replaces the database file.  A
replacement is only safe when no request can still be reading or writing the
old file.  This gate is intentionally small:

* normal request sessions hold read() for their lifetime;
* backup and verification also hold read();
* restore holds write(), which waits for all readers and blocks new ones.

The gate cannot coordinate other processes.  The desktop API therefore exposes
restore only in single-instance desktop mode; the CLI documents that the
application must be closed.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Iterator


class DatabaseGateTimeout(RuntimeError):
    """Raised when a writer cannot drain readers before the deadline."""


class DatabaseGate:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._readers = 0
        self._writer = False
        self._waiting_writers = 0

    @contextmanager
    def read(self) -> Iterator[None]:
        with self._condition:
            while self._writer or self._waiting_writers:
                self._condition.wait()
            self._readers += 1
        try:
            yield
        finally:
            with self._condition:
                self._readers -= 1
                self._condition.notify_all()

    @contextmanager
    def write(self, timeout: float = 30.0) -> Iterator[None]:
        deadline = time.monotonic() + timeout
        with self._condition:
            self._waiting_writers += 1
            try:
                while self._writer or self._readers:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise DatabaseGateTimeout(
                            "数据库仍有活动请求，无法获得恢复所需的独占访问。"
                        )
                    self._condition.wait(remaining)
                self._writer = True
            finally:
                self._waiting_writers -= 1
        try:
            yield
        finally:
            with self._condition:
                self._writer = False
                self._condition.notify_all()

    @property
    def active_readers(self) -> int:
        with self._condition:
            return self._readers

    @property
    def writer_active(self) -> bool:
        with self._condition:
            return self._writer


database_gate = DatabaseGate()
