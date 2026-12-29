"""R-06 integrity regressions using synthetic backups and isolated directories only."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.v2 import backup as backup_module
from app.v2.backup import BackupError, RestoreError, create_backup, restore_backup, verify_backup_details
from app.v2.contracts import NoteCreate
from app.v2.dataport import SqlAlchemyDataPort
from app.v2.db import configure_sqlite, create_v2_db
from app.v2.models import AttachmentV2, NoteV2

PAYLOAD = b"FICTIONAL R-06 attachment payload; not a user file.\n"
STORED_NAME = "files/att_r06_fixture.txt"


def _engine(database: Path):
    engine = create_engine("sqlite:///" + database.as_posix(), connect_args={"check_same_thread": False})
    configure_sqlite(engine)
    return engine


def _profile(root: Path, *, attach: bool = True):
    root.mkdir(parents=True)
    database = root / "hephaestus.db"
    engine = _engine(database)
    create_v2_db(engine)
    with Session(engine, expire_on_commit=False) as session:
        port = SqlAlchemyDataPort(session)
        note = port.create_note(NoteCreate(title="R-06 虚构备份笔记", content_html="<p>只用于隔离的备份/恢复联调。</p>"))
        stored = root / "attachments" / Path(STORED_NAME)
        if attach:
            stored.parent.mkdir(parents=True, exist_ok=True)
            stored.write_bytes(PAYLOAD)
            row = session.get(NoteV2, note.id)
            row.attachments.append(AttachmentV2(
                id="att_r06_fixture", original_name="虚构附件.txt", mime="text/plain",
                size=len(PAYLOAD), sha256=hashlib.sha256(PAYLOAD).hexdigest(), kind="file",
                stored_name=STORED_NAME, created_at=note.created_at,
            ))
            session.commit()
    engine.dispose()
    return {"root": root, "db": database, "note_id": note.id, "file": stored}


@pytest.fixture()
def profile(tmp_path, monkeypatch):
    monkeypatch.delenv(backup_module.BACKUP_DIR_ENV, raising=False)
    monkeypatch.delenv("HEPHAESTUS_ATTACHMENT_DIR", raising=False)
    return _profile(tmp_path / "profile")


@pytest.fixture()
def bundle(profile, tmp_path):
    return create_backup(profile["db"], tmp_path / "baseline-backups")


def _state(profile):
    files = [] if not profile["root"].joinpath("attachments").exists() else sorted(
        (path.relative_to(profile["root"] / "attachments").as_posix(), path.read_bytes())
        for path in (profile["root"] / "attachments").rglob("*") if path.is_file()
    )
    return profile["db"].read_bytes(), files


def _rows(database: Path):
    conn = sqlite3.connect(database.as_posix())
    try:
        notes = conn.execute("SELECT id, title FROM v2_notes ORDER BY id").fetchall()
        links = conn.execute("SELECT note_id, attachment_id FROM v2_note_attachments ORDER BY note_id, attachment_id").fetchall()
        attachments = conn.execute("SELECT id, stored_name, size, sha256 FROM v2_attachments ORDER BY id").fetchall()
        return notes, links, attachments
    finally:
        conn.close()


def _make_dir_link(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError:
        import _winapi
        _winapi.CreateJunction(str(target.resolve()), str(link))


def _manifest(bundle_path) -> tuple[Path, dict]:
    path = backup_module._manifest_path(Path(bundle_path.destination))
    return path, json.loads(path.read_text(encoding="utf-8"))


def _store_manifest(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_verified_roundtrip_and_complete_safety_snapshot(profile, bundle, tmp_path):
    source_backup = Path(bundle.destination)
    assert bundle.attachments_included is True and bundle.attachment_count == 1
    assert bundle.attachment_size == len(PAYLOAD)
    info, section = verify_backup_details(source_backup)
    assert info.mode == "v2" and section["count"] == 1
    assert section["files"][0]["path"] == STORED_NAME
    assert section["files"][0]["sha256"] == hashlib.sha256(PAYLOAD).hexdigest()

    fresh = tmp_path / "fresh-restore" / "hephaestus.db"
    first = restore_backup(source_backup, fresh, backup_dir=tmp_path / "fresh-safety")
    assert first.rolled_back is False and first.safety_backup is None
    assert first.attachments_included is True and first.attachment_count == 1
    restored_file = fresh.parent / "attachments" / Path(STORED_NAME)
    assert restored_file.read_bytes() == PAYLOAD
    notes, links, attachments = _rows(fresh)
    assert notes == [(profile["note_id"], "R-06 虚构备份笔记")]
    assert links == [(profile["note_id"], "att_r06_fixture")]
    assert attachments == [("att_r06_fixture", STORED_NAME, len(PAYLOAD), hashlib.sha256(PAYLOAD).hexdigest())]

    # Change the existing profile after the backup. Its safety snapshot must
    # contain this newer, self-consistent attachment rather than just a DB.
    changed_payload = b"FICTIONAL R-06 newer attachment after the baseline backup.\n"
    assert len(changed_payload) != len(PAYLOAD)
    restored_file.write_bytes(changed_payload)
    conn = sqlite3.connect(fresh.as_posix())
    try:
        conn.execute("UPDATE v2_attachments SET size=?, sha256=? WHERE id=?", (len(changed_payload), hashlib.sha256(changed_payload).hexdigest(), "att_r06_fixture"))
        conn.execute("UPDATE v2_notes SET title=? WHERE id=?", ("恢复前刚编辑的虚构标题", profile["note_id"]))
        conn.commit()
    finally:
        conn.close()
    second = restore_backup(source_backup, fresh, backup_dir=tmp_path / "second-safety")
    assert second.rolled_back is False and second.safety_verified is True
    assert second.safety_backup is not None
    assert restored_file.read_bytes() == PAYLOAD
    assert _rows(fresh)[0] == [(profile["note_id"], "R-06 虚构备份笔记")]
    safety_info, safety_section = verify_backup_details(Path(second.safety_backup))
    assert safety_info.integrity == "ok" and safety_section["included"] is True
    assert safety_section["count"] == 1
    assert safety_section["files"][0]["sha256"] == hashlib.sha256(changed_payload).hexdigest()
    recovered = tmp_path / "recover-safety" / "hephaestus.db"
    restore_backup(Path(second.safety_backup), recovered, backup_dir=tmp_path / "recover-safety-meta")
    assert _rows(recovered)[0] == [(profile["note_id"], "恢复前刚编辑的虚构标题")]
    assert (recovered.parent / "attachments" / Path(STORED_NAME)).read_bytes() == changed_payload


@pytest.mark.parametrize("case", ["drop_file", "checksum", "size", "extra_file", "extra_dir", "junction", "junction_root", "dotdot", "absolute", "duplicate_id", "duplicate_path", "zero_decls", "bad_total", "bad_id"])
def test_damaged_attachment_bundle_fails_verification_and_restore_without_touching_target(profile, bundle, case):
    backup_path = Path(bundle.destination)
    sidecar = backup_module._attachments_path(backup_path)
    stored = sidecar / Path(STORED_NAME)
    manifest_path, manifest = _manifest(bundle)
    files = manifest["attachments"]["files"]
    if case == "drop_file":
        stored.unlink()
    elif case == "checksum":
        stored.write_bytes(bytes([PAYLOAD[0] ^ 0xff]) + PAYLOAD[1:])
    elif case == "size":
        stored.write_bytes(PAYLOAD + b"extra")
    elif case == "extra_file":
        (sidecar / "files" / "undeclared.bin").write_bytes(b"not declared")
    elif case == "extra_dir":
        (sidecar / "undeclared-empty").mkdir()
    elif case == "junction":
        outside = profile["root"].parent / "outside-dir"
        outside.mkdir()
        (outside / "escaped.txt").write_bytes(b"outside the backup root")
        _make_dir_link(sidecar / "escape", outside)
    elif case == "junction_root":
        outside_root = profile["root"].parent / "outside-root"
        shutil.move(str(sidecar), str(outside_root))
        _make_dir_link(sidecar, outside_root)
    elif case == "dotdot":
        files[0]["path"] = "../outside.txt"
    elif case == "absolute":
        outside_file = profile["root"].parent / "absolute-outside.txt"
        outside_file.write_bytes(PAYLOAD)
        files[0]["path"] = outside_file.as_posix()
    elif case == "duplicate_id":
        files.append(dict(files[0]))
        manifest["attachments"]["count"] = 2
        manifest["attachments"]["size"] = len(PAYLOAD) * 2
    elif case == "duplicate_path":
        duplicate = dict(files[0]); duplicate["id"] = "att_r06_second_id"
        files.append(duplicate)
        manifest["attachments"]["count"] = 2
        manifest["attachments"]["size"] = len(PAYLOAD) * 2
    elif case == "zero_decls":
        stored.unlink()
        (sidecar / "files").rmdir()
        manifest["attachments"].update({"files": [], "count": 0, "size": 0})
    elif case == "bad_total":
        manifest["attachments"]["size"] = len(PAYLOAD) + 1
    elif case == "bad_id":
        files[0]["id"] = ["not", "an", "id"]
    _store_manifest(manifest_path, manifest)
    expected = {
        "drop_file": "attachment_missing",
        "checksum": "attachment_checksum_mismatch",
        "size": "attachment_size_mismatch",
        "extra_file": "attachment_manifest_mismatch",
        "extra_dir": "attachment_manifest_mismatch",
        "junction": "attachment_path_invalid",
        "junction_root": "attachment_path_invalid",
        "dotdot": "attachment_path_invalid",
        "absolute": "attachment_path_invalid",
        "duplicate_id": "manifest_invalid",
        "duplicate_path": "manifest_invalid",
        "zero_decls": "attachment_manifest_mismatch",
        "bad_total": "manifest_invalid",
        "bad_id": "manifest_invalid",
    }[case]
    original = _state(profile)
    # A symlink attachment root is rejected earlier on POSIX with the generic
    # unsafe_path code; Windows directory junctions reach the manifest check.
    accepted = ("attachment_path_invalid", "unsafe_path") if case == "junction_root" else (expected,)
    with pytest.raises(BackupError) as verify_error:
        verify_backup_details(backup_path)
    assert verify_error.value.code in accepted
    with pytest.raises(BackupError) as restore_error:
        restore_backup(backup_path, profile["db"], backup_dir=profile["root"].parent / "must-not-install")
    assert restore_error.value.code in accepted
    assert _state(profile) == original
    assert not (profile["root"].parent / "must-not-install").exists()


@pytest.mark.parametrize("drop_sidecar", [False, True])
def test_missing_attachment_manifest_section_cannot_drop_live_attachment(profile, bundle, drop_sidecar):
    path = Path(bundle.destination)
    manifest_path, manifest = _manifest(bundle)
    manifest.pop("attachments")
    _store_manifest(manifest_path, manifest)
    if drop_sidecar:
        shutil.rmtree(backup_module._attachments_path(path))
    original = _state(profile)
    expected = "attachment_manifest_mismatch" if drop_sidecar else "manifest_invalid"
    with pytest.raises(BackupError) as error:
        verify_backup_details(path)
    assert error.value.code == expected
    with pytest.raises(BackupError) as restore_error:
        restore_backup(path, profile["db"])
    assert restore_error.value.code == expected
    assert _state(profile) == original
    assert not backup_module.default_backup_dir(profile["db"]).exists()


def test_zero_attachment_bundle_is_valid_and_legacy_db_only_still_verifies(tmp_path, monkeypatch):
    monkeypatch.delenv("HEPHAESTUS_ATTACHMENT_DIR", raising=False)
    profile = _profile(tmp_path / "zero-profile", attach=False)
    result = create_backup(profile["db"], tmp_path / "zero-backups")
    info, section = verify_backup_details(result.destination)
    assert info.mode == "v2" and result.attachments_included is True
    assert section["count"] == 0 and section["files"] == []
    target = tmp_path / "zero-fresh" / "hephaestus.db"
    restored = restore_backup(result.destination, target, backup_dir=tmp_path / "zero-safety")
    assert restored.attachments_included is True and restored.attachment_count == 0
    assert (target.parent / "attachments").is_dir()
    assert list((target.parent / "attachments").iterdir()) == []
    assert _rows(target)[0] == [(profile["note_id"], "R-06 虚构备份笔记")]

    # Simulate a genuinely old DB-only backup: no manifest attachment section
    # and no sidecar directory. Empty database references remain compatible.
    manifest_path, manifest = _manifest(result)
    manifest.pop("attachments")
    _store_manifest(manifest_path, manifest)
    shutil.rmtree(backup_module._attachments_path(Path(result.destination)))
    legacy_info, legacy_section = verify_backup_details(result.destination)
    assert legacy_info.integrity == "ok" and legacy_section["included"] is False
    legacy_target = tmp_path / "legacy-fresh" / "hephaestus.db"
    old_restore = restore_backup(result.destination, legacy_target, backup_dir=tmp_path / "legacy-safety")
    assert old_restore.rolled_back is False and old_restore.attachments_included is False
    assert _rows(legacy_target)[0] == [(profile["note_id"], "R-06 虚构备份笔记")]


def test_corrupted_staging_copy_aborts_before_target_replacement(profile, bundle, tmp_path, monkeypatch):
    original = _state(profile)
    real_copy = backup_module._copy_attachments
    corrupted = []

    def copy_then_corrupt_stage(files, source_root, destination_root):
        total = real_copy(files, source_root, destination_root)
        if ".restore-" in Path(destination_root).name:
            stored = Path(destination_root) / Path(STORED_NAME)
            stored.write_bytes(bytes([PAYLOAD[0] ^ 0xff]) + PAYLOAD[1:])
            corrupted.append(str(stored))
        return total

    monkeypatch.setattr(backup_module, "_copy_attachments", copy_then_corrupt_stage)
    with pytest.raises(BackupError) as error:
        restore_backup(bundle.destination, profile["db"], backup_dir=tmp_path / "stage-safety")
    assert error.value.code == "attachment_restore_failed"
    assert len(corrupted) == 1
    assert _state(profile) == original
    safety_dir = tmp_path / "stage-safety"
    assert not any(safety_dir.rglob("*.db")) if safety_dir.exists() else True
    assert list(profile["root"].parent.glob(".*restore*")) == []


def test_failure_after_replacement_rolls_back_existing_database_and_attachments(profile, tmp_path, monkeypatch):
    new_payload = b"FICTIONAL R-06 pre-restore profile state.\n"
    profile["file"].write_bytes(new_payload)
    conn = sqlite3.connect(profile["db"].as_posix())
    try:
        conn.execute("UPDATE v2_attachments SET size=?, sha256=? WHERE id=?", (len(new_payload), hashlib.sha256(new_payload).hexdigest(), "att_r06_fixture"))
        conn.execute("UPDATE v2_notes SET title=? WHERE id=?", ("预恢复前当前笔记", profile["note_id"]))
        conn.commit()
    finally:
        conn.close()
    original = _state(profile)
    original_rows = _rows(profile["db"])
    source = create_backup(profile["db"], tmp_path / "rollback-source")
    assert source.destination != str(profile["db"])
    real_verify = backup_module._verify_attached_bundle
    calls = []

    def fail_only_final(database, info, files, root):
        calls.append(Path(database).name)
        if len(calls) == 2:
            raise BackupError("attachment_restore_failed", "injected post-replacement verification failure")
        return real_verify(database, info, files, root)

    monkeypatch.setattr(backup_module, "_verify_attached_bundle", fail_only_final)
    with pytest.raises(RestoreError) as error:
        restore_backup(source.destination, profile["db"], backup_dir=tmp_path / "rollback-safety")
    assert error.value.code == "restore_verification_failed" and error.value.rolled_back is True
    assert len(calls) == 2
    assert error.value.safety_backup is not None
    # Rollback restores a consistent SQLite snapshot; compare logical rows and
    # attachment bytes, not incidental page layout/header bytes.
    assert _rows(profile["db"]) == original_rows
    assert _state(profile)[1] == original[1]
    safety_info, safety_section = verify_backup_details(Path(error.value.safety_backup))
    assert safety_info.integrity == "ok" and safety_section["count"] == 1
    assert safety_section["files"][0]["sha256"] == hashlib.sha256(new_payload).hexdigest()
    assert list(profile["root"].parent.glob(".*rollback-*")) == []

def test_restore_refuses_target_attachment_root_junction(profile, bundle, tmp_path):
    actual_root = tmp_path / "outside-target-attachments"
    shutil.move(str(profile["root"] / "attachments"), str(actual_root))
    _make_dir_link(profile["root"] / "attachments", actual_root)
    before_database = profile["db"].read_bytes()
    before_attachment = (actual_root / Path(STORED_NAME)).read_bytes()
    with pytest.raises(BackupError) as error:
        restore_backup(bundle.destination, profile["db"], backup_dir=tmp_path / "must-not-start")
    assert error.value.code == "unsafe_path"
    assert profile["db"].read_bytes() == before_database
    assert (actual_root / Path(STORED_NAME)).read_bytes() == before_attachment
    assert not (tmp_path / "must-not-start").exists()
