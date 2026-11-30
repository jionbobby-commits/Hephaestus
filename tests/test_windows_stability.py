"""Windows desktop stability tests against a real headless backend subprocess.

These tests deliberately use the real source tree and a temporary data
directory, so they exercise the same startup path as the installed app:
WebView2-independent preparation, SQLite file handling, uvicorn startup and
graceful shutdown. They never touch %LOCALAPPDATA%\\Hephaestus.
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PYTHON = Path(sys.executable)
SQLITE_HEADER = b"SQLite format 3\x00"


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _command(data_dir: Path, *extra: str, startup_timeout: str = "8") -> list[str]:
    return [
        str(PYTHON),
        "-m",
        "desktop.main",
        "--headless",
        "--data-dir",
        str(data_dir),
        "--port",
        "0",
        "--startup-timeout",
        startup_timeout,
        *extra,
    ]


def _json_lines(text: str) -> list[dict]:
    payloads = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            payloads.append(payload)
    return payloads


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def _port_closed(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def _read_note_titles(db_path: Path) -> list[str]:
    uri = f"file:{db_path.as_posix()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=5)
    try:
        return [row[0] for row in connection.execute("SELECT title FROM notes ORDER BY id")]
    finally:
        connection.close()


class HeadlessApp:
    def __init__(self, data_dir: Path, startup_timeout: float = 60.0) -> None:
        self.data_dir = data_dir
        self.db_path = data_dir / "hephaestus.db"
        self.lines: list[str] = []
        self._queue: queue.Queue[str] = queue.Queue()
        self.process = subprocess.Popen(
            _command(data_dir),
            cwd=REPO_ROOT,
            env=_env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        assert self.process.stdout is not None
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        self.payload = self._wait_for_startup(startup_timeout)
        if not self.payload.get("ok"):
            self.kill()
            raise AssertionError(f"headless backend failed to start: {self.payload}")
        self.url = str(self.payload["url"])
        self.port = int(self.url.rsplit(":", 1)[1])

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.lines.append(line.rstrip("\r\n"))
            self._queue.put(line)

    def _wait_for_startup(self, timeout: float) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            remaining = max(0.1, deadline - time.monotonic())
            try:
                line = self._queue.get(timeout=min(0.5, remaining))
            except queue.Empty:
                if self.process.poll() is not None:
                    break
                continue
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and "ok" in payload:
                return payload
        raise AssertionError(
            "headless backend did not emit a startup JSON line; output:\n"
            + "\n".join(self.lines[-30:])
        )

    def stop(self, timeout: float = 25.0) -> int:
        if self.process.poll() is None:
            assert self.process.stdin is not None
            try:
                self.process.stdin.write("stop\n")
                self.process.stdin.flush()
            except (BrokenPipeError, OSError):
                pass
            try:
                return self.process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.kill()
                raise AssertionError("headless backend did not stop within timeout")
        return int(self.process.returncode)

    def kill(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=10)


def _run_to_completion(data_dir: Path, *extra: str) -> tuple[int, dict | None, str]:
    process = subprocess.run(
        _command(data_dir, *extra),
        cwd=REPO_ROOT,
        env=_env(),
        input="",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
    )
    output = (process.stdout or "") + "\n" + (process.stderr or "")
    payloads = _json_lines(output)
    return process.returncode, (payloads[-1] if payloads else None), output


def test_repeated_start_stop_keeps_notes_and_releases_ports(tmp_path):
    data_dir = tmp_path / "data"
    ports: list[int] = []
    for index in range(3):
        app = HeadlessApp(data_dir)
        try:
            ports.append(app.port)
            response = httpx.post(
                f"{app.url}/notes",
                json={"title": f"稳定性循环-{index}", "content": f"content-{index}"},
                timeout=10,
            )
            assert response.status_code == 201, response.text
            assert httpx.get(f"{app.url}/health", timeout=5).json() == {"status": "ok"}
        finally:
            assert app.stop() == 0
        assert _port_closed(app.port), f"port {app.port} still accepts connections"
        time.sleep(0.2)
    assert len(ports) == 3
    assert _read_note_titles(data_dir / "hephaestus.db") == [
        "稳定性循环-0",
        "稳定性循环-1",
        "稳定性循环-2",
    ]


def test_corrupt_database_is_reported_and_never_rewritten(tmp_path):
    data_dir = tmp_path / "corrupt"
    data_dir.mkdir()
    db_path = data_dir / "hephaestus.db"
    original = b"this is not a sqlite database\n" * 64
    db_path.write_bytes(original)
    before = _sha256(db_path)

    returncode, payload, output = _run_to_completion(data_dir)

    assert returncode == 1, output
    assert payload is not None, output
    assert payload["ok"] is False
    assert payload["code"] == "startup_failed"
    assert "数据库" in payload["error"]
    assert "SQLite" in payload["error"]
    assert _sha256(db_path) == before
    assert db_path.read_bytes() == original


def test_corrupt_database_with_valid_header_is_not_rewritten(tmp_path):
    data_dir = tmp_path / "body-corrupt"
    data_dir.mkdir()
    db_path = data_dir / "hephaestus.db"
    original = SQLITE_HEADER + b"not a real sqlite page" * 200
    db_path.write_bytes(original)
    before = _sha256(db_path)

    returncode, payload, output = _run_to_completion(data_dir)

    assert returncode == 1, output
    assert payload is not None, output
    assert payload["ok"] is False
    assert payload["code"] in {"startup_failed", "backend_start_failed"}
    assert _sha256(db_path) == before
    assert db_path.read_bytes() == original


def test_unusable_data_directory_returns_json_error(tmp_path):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x", encoding="utf-8")

    returncode, payload, output = _run_to_completion(blocker)

    assert returncode == 1, output
    assert payload is not None, output
    assert payload["ok"] is False
    assert payload["code"] == "startup_failed"
    assert "目录" in payload["error"] or "directory" in payload["error"].lower()


def test_locked_database_returns_503_and_recovers(tmp_path):
    app = HeadlessApp(tmp_path / "locked")
    try:
        with httpx.Client(base_url=app.url, timeout=30) as client:
            assert client.post("/notes", json={"title": "锁前写入"}).status_code == 201
            lock = sqlite3.connect(str(app.db_path), timeout=0.1, isolation_level=None)
            try:
                lock.execute("BEGIN EXCLUSIVE")
                response = client.post("/notes", json={"title": "锁定时写入"})
                assert response.status_code == 503, response.text
                body = response.json()
                assert body["error"] == "database_locked"
                assert body["retryable"] is True
                assert response.headers.get("retry-after") == "2"
            finally:
                lock.execute("ROLLBACK")
                lock.close()
            recovered = client.post("/notes", json={"title": "解锁后写入"})
            assert recovered.status_code == 201, recovered.text
    finally:
        app.stop()
    assert _read_note_titles(app.db_path) == ["锁前写入", "解锁后写入"]


def test_database_lock_timeout_is_bounded(tmp_path):
    """A locked database must fail with a bounded wait, not hang forever."""
    app = HeadlessApp(tmp_path / "bounded")
    try:
        lock = sqlite3.connect(str(app.db_path), timeout=0.1, isolation_level=None)
        try:
            lock.execute("BEGIN EXCLUSIVE")
            started = time.monotonic()
            response = httpx.post(
                f"{app.url}/notes", json={"title": "等待上限"}, timeout=30
            )
            elapsed = time.monotonic() - started
        finally:
            lock.execute("ROLLBACK")
            lock.close()
        assert response.status_code == 503
        assert elapsed < 20
    finally:
        app.stop()
