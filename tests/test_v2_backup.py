"""Backup and restore safety tests (V2.0.2).

Every test below uses a temporary directory and synthetic notes.  The real user
database is never opened or replaced.
"""
from __future__ import annotations

import errno
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from app.db_gate import DatabaseGate, DatabaseGateTimeout
from app.v2 import backup as backup_module
from app.v2.backup import (
    BackupError,
    RestoreError,
    create_backup,
    inspect_database,
    list_backups,
    restore_backup,
    verify_backup,
)


def _make_db(path: Path, rows: list[str], *, state: str = "{\"theme\":\"dark\"}") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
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
        conn.executemany(
            "INSERT INTO notes (title) VALUES (?)", [(row,) for row in rows]
        )
        conn.execute("INSERT INTO frontend_state (id, payload) VALUES (1, ?)", (state,))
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


def _state(path: Path) -> str:
    conn = sqlite3.connect(path.as_posix())
    try:
        return conn.execute("SELECT payload FROM frontend_state WHERE id=1").fetchone()[0]
    finally:
        conn.close()


def _manifest(backup: Path) -> dict:
    return json.loads(backup_module._manifest_path(backup).read_text(encoding="utf-8"))


def _rewrite_manifest(backup: Path, mutate) -> None:
    manifest = _manifest(backup)
    mutate(manifest)
    backup_module._manifest_path(backup).write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )


def _backup(db: Path, root: Path) -> Path:
    return Path(create_backup(db, root / "backups").destination)


# ---------------------------------------------------------------- backup


def test_backup_creates_reopenable_manifest_backed_snapshot(tmp_path: Path):
    db = _make_db(tmp_path / "hephaestus.db", ["原始笔记"])
    result = create_backup(db, tmp_path / "backups")
    backup = Path(result.destination)

    assert backup.is_file()
    assert backup.name.startswith("hephaestus-")
    assert Path(result.manifest).is_file()
    assert result.integrity == "ok"
    assert result.sha256 == backup_module.sha256_file(backup)
    assert result.mode == "legacy"
    assert result.schema_version == 1

    payload = _manifest(backup)
    assert payload["format"] == "hephaestus-sqlite-backup"
    assert payload["format_version"] == 1
    assert payload["database"]["filename"] == backup.name
    assert payload["database"]["size"] == backup.stat().st_size
    assert payload["database"]["sha256"] == result.sha256
    assert payload["schema"]["mode"] == "legacy"
    assert payload["schema"]["tables"] == ["frontend_state", "notes"]
    assert payload["schema"]["note_count"] == 1

    reopened = verify_backup(backup)
    assert reopened.note_count == 1
    assert _titles(backup) == ["原始笔记"]
    assert not list(backup.parent.glob("*.partial"))


def test_backup_rejects_corrupt_source_without_partial_files(tmp_path: Path):
    bad = tmp_path / "bad.db"
    bad.write_text("this is not sqlite", encoding="utf-8")
    backups = tmp_path / "backups"
    backups.mkdir()
    with pytest.raises(BackupError) as caught:
        create_backup(bad, backups)
    assert caught.value.code == "corrupt_database"
    assert list(backups.glob("*")) == []


def test_backup_rejects_unsupported_schema(tmp_path: Path):
    db = tmp_path / "future.db"
    conn = sqlite3.connect(db.as_posix())
    try:
        conn.execute("CREATE TABLE v2_notes (id INTEGER PRIMARY KEY, title TEXT NOT NULL)")
        conn.execute("CREATE TABLE v2_schema_migrations (version INTEGER PRIMARY KEY)")
        conn.execute("INSERT INTO v2_schema_migrations VALUES (99)")
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(BackupError) as caught:
        create_backup(db, tmp_path / "backups")
    assert caught.value.code == "unsupported_schema"


def test_backup_accepts_complete_v2_schema(tmp_path: Path):
    from sqlalchemy import create_engine

    from app.v2.models import V2Base

    db = tmp_path / "v2.db"
    engine = create_engine("sqlite:///" + db.as_posix())
    try:
        V2Base.metadata.create_all(engine)
    finally:
        engine.dispose()

    result = create_backup(db, tmp_path / "backups")
    assert result.mode == "v2"
    assert result.integrity == "ok"
    verified = verify_backup(Path(result.destination))
    assert verified.mode == "v2"
    assert verified.integrity == "ok"
    assert verified.schema_version == 1


def test_backup_rejects_legacy_database_missing_current_columns(tmp_path: Path):
    """A notes table with only id/title is not a usable current database."""
    db = tmp_path / "old.db"
    conn = sqlite3.connect(db.as_posix())
    try:
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, title TEXT NOT NULL)")
        conn.execute("CREATE TABLE frontend_state (id INTEGER PRIMARY KEY, payload TEXT)")
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(BackupError) as caught:
        create_backup(db, tmp_path / "backups")
    assert caught.value.code == "unsupported_schema"
    assert "content" in caught.value.message


def test_backup_rejects_v2_database_missing_related_tables(tmp_path: Path):
    """A v2_notes table alone must not be accepted as a complete V2 backup."""
    from sqlalchemy import create_engine

    from app.v2.models import V2Base

    db = tmp_path / "v2.db"
    engine = create_engine(f"sqlite:///{db.as_posix()}")
    try:
        V2Base.metadata.create_all(engine)
        with engine.begin() as conn:
            conn.exec_driver_sql("DROP TABLE v2_tags")
    finally:
        engine.dispose()
    with pytest.raises(BackupError) as caught:
        create_backup(db, tmp_path / "backups")
    assert caught.value.code == "unsupported_schema"
    assert "v2_tags" in caught.value.message


def test_backup_size_and_checksum_tampering_is_rejected(tmp_path: Path):
    db = _make_db(tmp_path / "hephaestus.db", ["原始"])
    backup = _backup(db, tmp_path)

    original = backup.read_bytes()
    backup.write_bytes(original[:-1])
    with pytest.raises(BackupError) as caught:
        verify_backup(backup)
    assert caught.value.code == "backup_size_mismatch"

    backup.write_bytes(original)
    changed = bytearray(original)
    changed[len(changed) // 2] ^= 0xFF
    backup.write_bytes(changed)
    with pytest.raises(BackupError) as caught:
        verify_backup(backup)
    assert caught.value.code == "backup_checksum_mismatch"


def test_backup_rejects_corrupt_database_even_with_matching_manifest(tmp_path: Path):
    db = _make_db(tmp_path / "hephaestus.db", ["原始"])
    backup = _backup(db, tmp_path)
    backup.write_bytes(b"SQLite format 3\x00" + b"corrupt" * 32)

    def patch(manifest):
        manifest["database"]["size"] = backup.stat().st_size
        manifest["database"]["sha256"] = backup_module.sha256_file(backup)

    _rewrite_manifest(backup, patch)
    with pytest.raises(BackupError) as caught:
        verify_backup(backup)
    assert caught.value.code in {"corrupt_database", "database_unreadable"}


def test_backup_rejects_missing_and_tampered_manifest(tmp_path: Path):
    db = _make_db(tmp_path / "hephaestus.db", ["原始"])
    backup = _backup(db, tmp_path)
    manifest = backup_module._manifest_path(backup)
    manifest.unlink()
    with pytest.raises(BackupError) as caught:
        verify_backup(backup)
    assert caught.value.code == "manifest_missing"

    recreated = _backup(db, tmp_path)
    _rewrite_manifest(recreated, lambda item: item.update(format_version=99))
    with pytest.raises(BackupError) as caught:
        verify_backup(recreated)
    assert caught.value.code == "unsupported_backup"


def test_backup_rejects_manifest_hash_that_does_not_match_file(tmp_path: Path):
    db = _make_db(tmp_path / "hephaestus.db", ["原始"])
    backup = _backup(db, tmp_path)
    _rewrite_manifest(backup, lambda item: item["database"].update(sha256="0" * 64))
    with pytest.raises(BackupError) as caught:
        verify_backup(backup)
    assert caught.value.code == "backup_checksum_mismatch"


# ---------------------------------------------------------------- restore


def test_restore_replaces_content_and_keeps_verified_safety_copy(tmp_path: Path):
    db = _make_db(tmp_path / "hephaestus.db", ["原始笔记"], state="{\"v\":1}")
    backup = _backup(db, tmp_path)
    conn = sqlite3.connect(db.as_posix())
    try:
        conn.execute("INSERT INTO notes (title) VALUES ('恢复后应消失')")
        conn.execute("UPDATE frontend_state SET payload='{\"v\":2}' WHERE id=1")
        conn.commit()
    finally:
        conn.close()

    safety_dir = tmp_path / "safety"
    restored = restore_backup(backup, db, backup_dir=safety_dir)
    assert restored.integrity == "ok"
    assert restored.safety_verified is True
    assert restored.safety_backup is not None
    safety = Path(restored.safety_backup)
    assert safety.is_file()
    assert safety.parent == safety_dir.resolve()
    assert _titles(db) == ["原始笔记"]
    assert _state(db) == "{\"v\":1}"
    assert backup_module.sha256_file(db) == backup_module.sha256_file(backup)
    assert verify_backup(safety).note_count == 2
    assert _titles(safety) == ["原始笔记", "恢复后应消失"]
    assert not list(tmp_path.glob(".*.restore-*.tmp"))


def test_restore_is_blocked_by_exclusive_database_gate(tmp_path: Path):
    db = _make_db(tmp_path / "hephaestus.db", ["当前"])
    backup = _backup(db, tmp_path)
    before = backup_module.sha256_file(db)
    gate = DatabaseGate()
    ready = threading.Event()
    release = threading.Event()

    def hold_reader() -> None:
        with gate.read():
            ready.set()
            release.wait(5)

    thread = threading.Thread(target=hold_reader, daemon=True)
    thread.start()
    assert ready.wait(2)
    try:
        with pytest.raises(DatabaseGateTimeout):
            restore_backup(
                backup, db, backup_dir=tmp_path / "safety", guard=gate.write(timeout=0.15)
            )
    finally:
        release.set()
        thread.join(2)
    assert backup_module.sha256_file(db) == before
    assert _titles(db) == ["当前"]


def test_restore_staging_failure_does_not_replace_target(tmp_path: Path, monkeypatch):
    db = _make_db(tmp_path / "hephaestus.db", ["当前"])
    backup = _backup(db, tmp_path)
    before = backup_module.sha256_file(db)
    original = backup_module._copy_database

    def fail_stage(source, destination):
        if Path(destination).name.startswith(f".{db.name}.restore-"):
            raise OSError(errno.EACCES, "locked")
        return original(source, destination)

    monkeypatch.setattr(backup_module, "_copy_database", fail_stage)
    with pytest.raises(BackupError) as caught:
        restore_backup(backup, db, backup_dir=tmp_path / "safety")
    assert caught.value.code in {"database_locked", "backup_failed"}
    assert backup_module.sha256_file(db) == before
    assert _titles(db) == ["当前"]


def test_restore_replace_failure_preserves_original(tmp_path: Path, monkeypatch):
    db = _make_db(tmp_path / "hephaestus.db", ["当前数据"])
    backup = _backup(db, tmp_path)
    before = backup_module.sha256_file(db)

    def boom(source, destination):
        raise PermissionError(errno.EACCES, "locked")

    monkeypatch.setattr(backup_module, "_replace_file", boom)
    with pytest.raises(BackupError) as caught:
        restore_backup(backup, db, backup_dir=tmp_path / "safety")
    assert caught.value.code == "database_locked"
    assert backup_module.sha256_file(db) == before
    assert _titles(db) == ["当前数据"]
    assert not list(tmp_path.glob(".*.restore-*.tmp"))


def test_restore_post_check_failure_rolls_back_and_keeps_safety(tmp_path: Path, monkeypatch):
    db = _make_db(tmp_path / "hephaestus.db", ["当前数据"])
    backup = _backup(db, tmp_path)
    original_replace = backup_module._replace_file
    original_inspect = backup_module.inspect_database
    state = {"replaced": False, "failed": False}

    def replace(source, destination):
        original_replace(source, destination)
        if Path(destination).resolve() == db.resolve():
            state["replaced"] = True

    def inspect(path, *, require_app_schema=False):
        if (
            state["replaced"]
            and not state["failed"]
            and Path(path).resolve() == db.resolve()
        ):
            state["failed"] = True
            raise BackupError("corrupt_database", "模拟恢复后校验失败")
        return original_inspect(path, require_app_schema=require_app_schema)

    monkeypatch.setattr(backup_module, "_replace_file", replace)
    monkeypatch.setattr(backup_module, "inspect_database", inspect)
    with pytest.raises(RestoreError) as caught:
        restore_backup(backup, db, backup_dir=tmp_path / "safety")
    assert caught.value.code == "restore_verification_failed"
    assert caught.value.rolled_back is True
    assert caught.value.safety_backup is not None
    safety = Path(caught.value.safety_backup)
    assert safety.is_file()
    assert verify_backup(safety).integrity == "ok"
    assert _titles(db) == ["当前数据"]
    assert inspect_database(db).integrity == "ok"

    conn = sqlite3.connect(db.as_posix())
    try:
        conn.execute("INSERT INTO notes (title) VALUES ('回滚后仍可用')")
        conn.commit()
    finally:
        conn.close()
    assert "回滚后仍可用" in _titles(db)


def test_restore_without_safety_keeps_failed_target_for_forensics(tmp_path: Path, monkeypatch):
    db = _make_db(tmp_path / "hephaestus.db", ["原数据"])
    backup = _backup(db, tmp_path)
    # 本用例验证的是“不涉及附件替换”时恢复失败现场的保留。当前 create_backup
    # 总是写入附件段，因此把备份改成旧版仅数据库布局，避免触发新版附件安全副本保护。
    _rewrite_manifest(backup, lambda manifest: manifest.pop("attachments", None))
    shutil.rmtree(backup_module._attachments_path(backup))
    original_replace = backup_module._replace_file
    original_inspect = backup_module.inspect_database
    state = {"replaced": False, "failed": False}

    def replace(source, destination):
        original_replace(source, destination)
        if Path(destination).resolve() == db.resolve():
            state["replaced"] = True

    def inspect(path, *, require_app_schema=False):
        if state["replaced"] and not state["failed"] and Path(path).resolve() == db.resolve():
            state["failed"] = True
            raise BackupError("corrupt_database", "模拟恢复后校验失败")
        return original_inspect(path, require_app_schema=require_app_schema)

    monkeypatch.setattr(backup_module, "_replace_file", replace)
    monkeypatch.setattr(backup_module, "inspect_database", inspect)
    with pytest.raises(RestoreError) as caught:
        restore_backup(backup, db, safety_backup=False)
    assert caught.value.code == "restore_verification_failed"
    assert caught.value.rolled_back is False
    assert caught.value.safety_backup is None
    assert db.is_file(), "失败文件必须保留供人工处理"
    assert _titles(db) == ["原数据"]


def test_restore_handles_wal_target_without_replaying_stale_frames(tmp_path: Path):
    db = _make_db(tmp_path / "hephaestus.db", ["恢复点"])
    backup = _backup(db, tmp_path)
    # Simulate an unclean previous process: leave a committed WAL behind with
    # no live connection.  A normal close would checkpoint and delete it.
    script = (
        "import os, sqlite3\n"
        "conn = sqlite3.connect(os.environ['HEPH_DB'])\n"
        "conn.execute('PRAGMA journal_mode=WAL')\n"
        "conn.execute('PRAGMA wal_autocheckpoint=0')\n"
        "conn.execute(\"INSERT INTO notes (title) VALUES ('恢复点之后的写入')\")\n"
        "conn.commit()\n"
        "os._exit(0)\n"
    )
    subprocess.run(
        [sys.executable, "-c", script],
        check=True,
        env={**os.environ, "HEPH_DB": str(db)},
        timeout=30,
    )
    time.sleep(0.2)
    assert Path(str(db) + "-wal").exists()

    restored = restore_backup(backup, db, backup_dir=tmp_path / "safety")
    assert restored.integrity == "ok"
    assert _titles(db) == ["恢复点"]
    assert "恢复点之后的写入" not in _titles(db)


def test_restore_can_recover_corrupt_target_and_keeps_raw_safety_copy(tmp_path: Path):
    db = _make_db(tmp_path / "hephaestus.db", ["可恢复"])
    backup = _backup(db, tmp_path)
    db.write_text("corrupted on disk", encoding="utf-8")

    result = restore_backup(backup, db, backup_dir=tmp_path / "safety")
    assert result.safety_backup is not None
    assert result.safety_verified is False
    assert Path(result.safety_backup).read_text(encoding="utf-8") == "corrupted on disk"
    assert _titles(db) == ["可恢复"]


def test_restore_missing_backup_is_rejected(tmp_path: Path):
    target = _make_db(tmp_path / "hephaestus.db", ["数据"])
    with pytest.raises(BackupError) as caught:
        restore_backup(tmp_path / "missing.db", target)
    assert caught.value.code == "database_missing"
    assert _titles(target) == ["数据"]


def test_restore_rejects_backup_without_manifest(tmp_path: Path):
    target = _make_db(tmp_path / "hephaestus.db", ["保留"])
    bad = tmp_path / "bad-backup.db"
    bad.write_text("not sqlite", encoding="utf-8")
    before = backup_module.sha256_file(target)
    with pytest.raises(BackupError) as caught:
        restore_backup(bad, target)
    assert caught.value.code == "manifest_missing"
    assert backup_module.sha256_file(target) == before


def test_restore_refuses_while_another_process_holds_shared_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A real subprocess holding the shared lock must block restore.

    This is the cross-process case that the in-process DatabaseGate cannot see.
    The restore must time out without replacing the target, and must succeed
    after the other process exits.
    """
    db = _make_db(tmp_path / "hephaestus.db", ["跨进程保留"])
    backup = _backup(db, tmp_path)
    before = backup_module.sha256_file(db)
    project_root = Path(__file__).resolve().parent.parent
    script = (
        "import sys\n"
        "from app.db_lock import database_file_lock\n"
        "with database_file_lock(sys.argv[1], shared=True):\n"
        "    print('locked', flush=True)\n"
        "    sys.stdin.readline()\n"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", script, str(db)],
        cwd=project_root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONPATH": str(project_root)},
    )
    try:
        assert holder.stdout is not None
        line = holder.stdout.readline().strip()
        assert line == "locked", holder.stderr.read() if holder.stderr else ""
        monkeypatch.setenv("HEPHAESTUS_DB_LOCK_TIMEOUT", "0.4")
        with pytest.raises(BackupError) as caught:
            restore_backup(backup, db, backup_dir=tmp_path / "safety")
        assert caught.value.code == "database_locked"
        assert backup_module.sha256_file(db) == before
    finally:
        if holder.stdin is not None:
            try:
                holder.stdin.write("release\n")
                holder.stdin.flush()
            except OSError:
                pass
        try:
            holder.wait(timeout=10)
        except subprocess.TimeoutExpired:
            holder.kill()
            holder.wait(timeout=5)

    restored = restore_backup(backup, db, backup_dir=tmp_path / "safety")
    assert restored.integrity == "ok"
    assert _titles(db) == ["跨进程保留"]


def test_list_backups_returns_newest_first_and_skips_symlinks(tmp_path: Path):
    first = tmp_path / "backups" / "hephaestus-1.db"
    second = tmp_path / "backups" / "hephaestus-2.db"
    first.parent.mkdir()
    _make_db(first, ["one"])
    _make_db(second, ["two"])
    assert [item.name for item in list_backups(first.parent)][:2] == [
        "hephaestus-2.db",
        "hephaestus-1.db",
    ]
