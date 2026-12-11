"""User-facing backup API tests (V2.0.2), isolated temporary databases only."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.v2 import backup_api
from app.v2.backup import RestoreError


def _make_db(path: Path, titles: list[str]) -> Path:
    conn = sqlite3.connect(path.as_posix())
    try:
        conn.execute(
            """
            CREATE TABLE notes (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT '未分类',
                is_favorite BOOLEAN NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE frontend_state (
                id INTEGER PRIMARY KEY,
                payload TEXT NOT NULL DEFAULT '{}',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.executemany("INSERT INTO notes (title) VALUES (?)", [(t,) for t in titles])
        conn.execute("INSERT INTO frontend_state (id, payload) VALUES (1, '{}')")
        conn.commit()
    finally:
        conn.close()
    return path


def _titles(path: Path) -> list[str]:
    conn = sqlite3.connect(path.as_posix())
    try:
        return [row[0] for row in conn.execute("SELECT title FROM notes ORDER BY id")]
    finally:
        conn.close()


@pytest.fixture()
def api(tmp_path: Path, monkeypatch):
    db = _make_db(tmp_path / "hephaestus.db", ["原始笔记"])
    monkeypatch.setattr(backup_api, "database_path", lambda: db.resolve())
    monkeypatch.setattr(backup_api, "_dispose_engines", lambda: None)
    monkeypatch.delenv("HEPHAESTUS_BACKUP_DIR", raising=False)
    monkeypatch.setenv("HEPHAESTUS_DESKTOP", "1")
    app = FastAPI()
    app.include_router(backup_api.router, prefix="/api/v2")
    with TestClient(app) as client:
        yield client, db


def test_api_create_list_and_verify(api):
    client, _db = api
    created = client.post("/api/v2/backup/create")
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["ok"] is True
    name = Path(payload["backup"]["destination"]).name
    assert name.endswith(".db")

    listed = client.get("/api/v2/backup/list")
    assert listed.status_code == 200
    item = next(entry for entry in listed.json()["items"] if entry["name"] == name)
    assert item["valid"] is True
    assert item["sha256"]
    assert item["error"] is None

    verified = client.post("/api/v2/backup/verify", json={"name": name})
    assert verified.status_code == 200
    assert verified.json()["backup"]["integrity"] == "ok"

    missing = client.post("/api/v2/backup/verify", json={"name": "not-here.db"})
    assert missing.status_code == 404


def test_api_restore_requires_confirmation_and_desktop_mode(api, monkeypatch):
    client, _db = api
    name = Path(client.post("/api/v2/backup/create").json()["backup"]["destination"]).name

    no_confirm = client.post("/api/v2/backup/restore", json={"name": name})
    assert no_confirm.status_code == 422

    wrong_word = client.post(
        "/api/v2/backup/restore", json={"name": name, "confirm": "restore"}
    )
    assert wrong_word.status_code == 422

    monkeypatch.delenv("HEPHAESTUS_DESKTOP", raising=False)
    web_mode = client.post(
        "/api/v2/backup/restore", json={"name": name, "confirm": "RESTORE"}
    )
    assert web_mode.status_code == 409
    assert web_mode.json()["detail"]["code"] == "restore_requires_offline"


def test_api_restore_replaces_database_and_reports_safety_copy(api):
    client, db = api
    name = Path(client.post("/api/v2/backup/create").json()["backup"]["destination"]).name
    conn = sqlite3.connect(db.as_posix())
    try:
        conn.execute("INSERT INTO notes (title) VALUES ('临时写入')")
        conn.commit()
    finally:
        conn.close()
    assert _titles(db) == ["原始笔记", "临时写入"]

    response = client.post(
        "/api/v2/backup/restore", json={"name": name, "confirm": "RESTORE"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["restored"] == name
    assert body["integrity"] == "ok"
    assert body["safety_backup"]
    assert _titles(db) == ["原始笔记"]


def test_api_rejects_path_traversal_and_invalid_names(api):
    client, _db = api
    for name in ("../evil.db", "..\\evil.db", ".hidden.db", "sub/evil.db", "evil.txt"):
        response = client.post("/api/v2/backup/verify", json={"name": name})
        assert response.status_code == 422, (name, response.text)


def test_api_does_not_expose_invalid_backup_as_restorable(api):
    client, _db = api
    backup_dir = backup_api.backup_directory()
    backup_dir.mkdir(parents=True, exist_ok=True)
    (backup_dir / "broken.db").write_text("not sqlite", encoding="utf-8")

    listed = client.get("/api/v2/backup/list").json()["items"]
    broken = next(entry for entry in listed if entry["name"] == "broken.db")
    assert broken["valid"] is False
    assert broken["error"] == "manifest_missing"

    response = client.post(
        "/api/v2/backup/restore", json={"name": "broken.db", "confirm": "RESTORE"}
    )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "manifest_missing"


def test_api_restore_failure_reports_rollback(api, monkeypatch):
    client, _db = api
    name = Path(client.post("/api/v2/backup/create").json()["backup"]["destination"]).name

    def fail(*args, **kwargs):
        raise RestoreError(
            "restore_verification_failed",
            "模拟恢复后校验失败",
            rolled_back=True,
            safety_backup=str(_db.parent / "pre-restore-test.db"),
        )

    monkeypatch.setattr(backup_api.backup_core, "restore_backup", fail)
    response = client.post(
        "/api/v2/backup/restore", json={"name": name, "confirm": "RESTORE"}
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "restore_verification_failed"
    assert detail["rolled_back"] is True
    assert detail["safety_backup"] == "pre-restore-test.db"


def test_api_list_does_not_crash_on_malformed_manifest(api):
    client, _db = api
    name = Path(client.post("/api/v2/backup/create").json()["backup"]["destination"]).name
    manifest = backup_api.backup_core._manifest_path(
        backup_api.backup_directory() / name
    )
    manifest.write_text("{not-json", encoding="utf-8")
    response = client.get("/api/v2/backup/list")
    assert response.status_code == 200
    item = next(entry for entry in response.json()["items"] if entry["name"] == name)
    assert item["valid"] is False
    assert item["error"] == "manifest_invalid"
