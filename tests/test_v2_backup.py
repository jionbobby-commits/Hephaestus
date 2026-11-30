"""DB backup/restore safety tests."""
from __future__ import annotations

import errno
import sqlite3
from pathlib import Path

import pytest

from app.v2 import backup as backup_module
from app.v2.backup import (
    BackupError,
    create_backup,
    inspect_database,
    list_backups,
    restore_backup,
)


def _make_db(path: Path, rows: list[str]) -> Path:
    conn = sqlite3.connect(path.as_posix())
    try:
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, title TEXT NOT NULL)")
        conn.execute("CREATE TABLE frontend_state (id INTEGER PRIMARY KEY, payload TEXT)")
        conn.executemany(
            "INSERT INTO notes (title) VALUES (?)", [(row,) for row in rows]
        )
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


def test_backup_and_restore_roundtrip_keeps_safety_copy(tmp_path: Path):
    db = _make_db(tmp_path / "hephaestus.db", ["原始笔记"])
    result = create_backup(db, tmp_path / "backups")
    assert Path(result.destination).is_file()
    assert Path(result.destination).name.startswith("hephaestus-")
    assert result.integrity == "ok"
    assert inspect_database(result.destination).note_count == 1
    assert not list(Path(result.destination).parent.glob("*.partial"))

    conn = sqlite3.connect(db.as_posix())
    try:
        conn.execute("INSERT INTO notes (title) VALUES ('恢复后应消失')")
        conn.commit()
    finally:
        conn.close()

    restored = restore_backup(result.destination, db)
    assert restored.integrity == "ok"
    assert restored.safety_backup is not None
    assert Path(restored.safety_backup).is_file()
    assert _titles(db) == ["原始笔记"]
    assert backup_module.sha256_file(db) == backup_module.sha256_file(Path(result.destination))
    assert not list(tmp_path.glob(".*.restore-*.tmp"))


def test_corrupt_source_is_rejected_without_partial_file(tmp_path: Path):
    bad = tmp_path / "bad.db"
    bad.write_text("this is not sqlite", encoding="utf-8")
    backups = tmp_path / "backups"
    backups.mkdir()
    with pytest.raises(BackupError) as caught:
        create_backup(bad, backups)
    assert caught.value.code == "corrupt_database"
    assert list(backups.glob("*")) == []


def test_corrupt_backup_is_rejected_and_target_is_untouched(tmp_path: Path):
    target = _make_db(tmp_path / "hephaestus.db", ["保留"])
    before = backup_module.sha256_file(target)
    bad = tmp_path / "bad-backup.db"
    bad.write_text("not sqlite", encoding="utf-8")
    with pytest.raises(BackupError) as caught:
        restore_backup(bad, target)
    assert caught.value.code == "corrupt_database"
    assert backup_module.sha256_file(target) == before
    assert not list(tmp_path.glob(".*.restore-*.tmp"))


def test_restore_replace_failure_preserves_original(tmp_path: Path, monkeypatch):
    db = _make_db(tmp_path / "hephaestus.db", ["当前数据"])
    backup = create_backup(db, tmp_path / "backups").destination
    before = backup_module.sha256_file(db)

    def boom(source, destination):
        raise PermissionError(errno.EACCES, "locked")

    monkeypatch.setattr(backup_module, "_replace_file", boom)
    with pytest.raises(BackupError) as caught:
        restore_backup(backup, db)
    assert caught.value.code == "database_locked"
    assert backup_module.sha256_file(db) == before
    assert _titles(db) == ["当前数据"]
    assert not list(tmp_path.glob(".*.restore-*.tmp"))


def test_disk_full_during_backup_cleans_partial(tmp_path: Path, monkeypatch):
    db = _make_db(tmp_path / "hephaestus.db", ["数据"])
    before = backup_module.sha256_file(db)
    backups = tmp_path / "backups"

    def no_space(path):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(backup_module, "_fsync", no_space)
    with pytest.raises(BackupError) as caught:
        create_backup(db, backups)
    assert caught.value.code == "disk_full"
    assert backup_module.sha256_file(db) == before
    assert list(backups.glob("*")) == []


def test_safety_backup_failure_aborts_before_touching_target(tmp_path: Path, monkeypatch):
    db = _make_db(tmp_path / "hephaestus.db", ["当前数据"])
    backup = create_backup(db, tmp_path / "backups").destination
    before = backup_module.sha256_file(db)

    def no_space(source, destination):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(backup_module, "_copy_file", no_space)
    with pytest.raises(BackupError) as caught:
        restore_backup(backup, db)
    assert caught.value.code == "disk_full"
    assert backup_module.sha256_file(db) == before
    assert _titles(db) == ["当前数据"]


def test_restore_can_recover_a_corrupt_target_and_keeps_raw_safety_copy(tmp_path: Path):
    db = _make_db(tmp_path / "hephaestus.db", ["可恢复"])
    backup = create_backup(db, tmp_path / "backups").destination
    db.write_text("corrupted on disk", encoding="utf-8")

    result = restore_backup(backup, db)
    assert result.safety_backup is not None
    assert Path(result.safety_backup).read_text(encoding="utf-8") == "corrupted on disk"
    assert _titles(db) == ["可恢复"]


def test_missing_backup_is_rejected(tmp_path: Path):
    target = _make_db(tmp_path / "hephaestus.db", ["数据"])
    with pytest.raises(BackupError) as caught:
        restore_backup(tmp_path / "missing.db", target)
    assert caught.value.code == "database_missing"
    assert _titles(target) == ["数据"]


def test_list_backups_returns_newest_first(tmp_path: Path):
    first = tmp_path / "backups" / "hephaestus-1.db"
    second = tmp_path / "backups" / "hephaestus-2.db"
    first.parent.mkdir()
    _make_db(first, ["one"])
    _make_db(second, ["two"])
    assert [item.name for item in list_backups(first.parent)][:2] == [
        "hephaestus-2.db",
        "hephaestus-1.db",
    ]
