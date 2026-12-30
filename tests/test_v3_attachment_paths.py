"""R-08 Windows attachment path boundaries; synthetic SQLite/files under pytest temp only."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.v2.attachment_store import AttachmentPathError, attachment_path, normalize_stored_name, resolve_attachment_root
from app.v2.attachments import AttachmentError, delete_attachment, prepare_attachment_content
from app.v2.attachment_maintenance import scan_attachment_storage
from app.v2.contracts import NoteCreate
from app.v2.dataport import SqlAlchemyDataPort
from app.v2.db import configure_sqlite, create_v2_db
from app.v2.models import AttachmentV2, NoteV2, v2_note_attachments

PAYLOAD = b'FICTIONAL R-08 attachment payload; never a real user file.\n'
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()


def _junction(link: Path, target: Path) -> None:
    import _winapi
    link.parent.mkdir(parents=True, exist_ok=True)
    _winapi.CreateJunction(str(target.resolve()), str(link))


@pytest.fixture()
def profile(tmp_path, monkeypatch):
    monkeypatch.delenv('HEPHAESTUS_ATTACHMENT_DIR', raising=False)
    monkeypatch.delenv('HEPHAESTUS_ATTACHMENT_MAINTENANCE_DIR', raising=False)
    profile_dir = tmp_path / 'profile'
    profile_dir.mkdir()
    database = profile_dir / 'hephaestus.db'
    root = profile_dir / 'attachments'
    root.mkdir()
    outside = tmp_path / 'outside'
    outside.mkdir()
    engine = create_engine('sqlite:///' + database.as_posix(), connect_args={'check_same_thread': False})
    configure_sqlite(engine)
    create_v2_db(engine)
    with Session(engine, expire_on_commit=False) as session:
        note = SqlAlchemyDataPort(session).create_note(NoteCreate(title='R08 虚构路径安全笔记'))
    engine.dispose()
    return {'database': database, 'root': root, 'outside': outside, 'note_id': note.id}


def _attach(profile: dict, attachment_id: str, stored_name: str, payload: bytes) -> None:
    engine = create_engine('sqlite:///' + profile['database'].as_posix(), connect_args={'check_same_thread': False})
    try:
        with Session(engine, expire_on_commit=False) as session:
            row = session.get(NoteV2, profile['note_id'])
            row.attachments.append(AttachmentV2(id=attachment_id, original_name='虚构附件.txt', mime='text/plain', size=len(payload), sha256=hashlib.sha256(payload).hexdigest(), kind='file', stored_name=stored_name, created_at=row.created_at))
            session.commit()
    finally:
        engine.dispose()


def test_normal_mixed_separator_is_canonical_and_case_is_preserved(profile):
    nested = profile['root'] / 'Folder' / 'Sub'
    nested.mkdir(parents=True)
    file = nested / 'CaseName.TXT'
    file.write_bytes(PAYLOAD)
    assert normalize_stored_name('Folder\\Sub/CaseName.TXT') == 'Folder/Sub/CaseName.TXT'
    lookup = attachment_path(profile['root'], 'folder/sub/casename.txt')
    if sys.platform == 'win32':
        # NTFS is case-insensitive, so the lower-case spelling reaches the same file.
        assert lookup == file.resolve()
    else:
        # POSIX keeps distinct spellings; normalization must not rename the stored file.
        assert lookup == profile['root'] / 'folder' / 'sub' / 'casename.txt'
        assert not lookup.exists()
    assert attachment_path(profile['root'], 'Folder\\Sub/CaseName.TXT') == file.resolve()
    _attach(profile, 'att-case', 'Folder\\Sub/CaseName.TXT', PAYLOAD)
    with Session(create_engine('sqlite:///' + profile['database'].as_posix())) as session:
        item = prepare_attachment_content(session, profile['note_id'], 'att-case', allow_inline=False)
        assert item.path == file.resolve() and item.path.read_bytes() == PAYLOAD
        assert item.media_type == 'text/plain'


@pytest.mark.parametrize('bad_name', [
    '../outside/secret.txt', r'..\outside\secret.txt', 'folder/../../outside/secret.txt',
    r'folder\..\..\outside\secret.txt', '/outside/secret.txt', r'\outside\secret.txt',
    'C:/outside/secret.txt', r'C:\outside\secret.txt', 'C:outside.txt', r'\\server\share\x.txt',
    'folder//file.txt', r'folder\\file.txt', 'folder/./file.txt', '.', '..', '', ' file.txt',
    'file.txt.', 'file.txt ', 'file.txt:ads', 'dir/file.txt:ads', 'CON', 'nul.txt', 'folder/' + chr(0) + 'x',
])
def test_malformed_relative_paths_rejected_before_any_access(tmp_path, bad_name):
    root = tmp_path / 'attachments'
    root.mkdir()
    outside = tmp_path / 'outside.txt'
    outside.write_bytes(PAYLOAD)
    with pytest.raises(AttachmentPathError):
        normalize_stored_name(bad_name)
    with pytest.raises(AttachmentPathError):
        attachment_path(root, bad_name)
    assert outside.read_bytes() == PAYLOAD


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows junction escape semantics')
def test_windows_junction_escape_is_rejected_and_outside_file_is_intact(profile):
    secret = profile['outside'] / 'secret.txt'
    secret.write_bytes(PAYLOAD)
    link = profile['root'] / 'linked'
    _junction(link, profile['outside'])
    assert link.is_junction()
    for spelling in ('linked/secret.txt', 'LINKED\\Secret.TXT'):
        with pytest.raises(AttachmentPathError):
            attachment_path(profile['root'], spelling)
        assert not (link / 'secret.txt').is_symlink()
    assert secret.read_bytes() == PAYLOAD


@pytest.mark.parametrize('case', [
    'traversal', 'absolute', 'drive',
    pytest.param('junction', marks=pytest.mark.skipif(sys.platform != 'win32', reason='Windows junction escape semantics')),
])
def test_production_read_and_delete_never_remove_outside_file(profile, case):
    secret = profile['outside'] / 'secret.txt'
    secret.write_bytes(PAYLOAD)
    if case == 'traversal':
        stored = '../outside/secret.txt'
    elif case == 'absolute':
        stored = secret.resolve().as_posix()
    elif case == 'drive':
        stored = str(secret.resolve())
    else:
        _junction(profile['root'] / 'linked', profile['outside'])
        stored = 'linked/secret.txt'
    _attach(profile, 'att-malicious', stored, PAYLOAD)
    engine = create_engine('sqlite:///' + profile['database'].as_posix())
    try:
        with Session(engine, expire_on_commit=False) as session:
            with pytest.raises(AttachmentError) as caught:
                prepare_attachment_content(session, profile['note_id'], 'att-malicious', allow_inline=False)
            assert caught.value.code == 'attachment_path_invalid' and caught.value.status_code == 409
            result = delete_attachment(session, profile['note_id'], 'att-malicious')
            assert result.detached is True and result.deleted is True
            assert session.scalar(select(func.count()).select_from(AttachmentV2)) == 0
            assert session.scalar(select(func.count()).select_from(v2_note_attachments)) == 0
    finally:
        engine.dispose()
    assert secret.read_bytes() == PAYLOAD


def test_normal_attachment_read_and_delete_disk_and_metadata(profile):
    file = profile['root'] / 'fake-normal.txt'
    file.write_bytes(PAYLOAD)
    _attach(profile, 'att-normal', 'fake-normal.txt', PAYLOAD)
    engine = create_engine('sqlite:///' + profile['database'].as_posix())
    try:
        with Session(engine, expire_on_commit=False) as session:
            item = prepare_attachment_content(session, profile['note_id'], 'att-normal', allow_inline=False)
            assert item.path == file.resolve() and item.path.read_bytes() == PAYLOAD
            assert item.media_type == 'text/plain'
            result = delete_attachment(session, profile['note_id'], 'att-normal')
            assert result.detached is True and result.deleted is True and result.remaining_links == 0
            assert session.scalar(select(func.count()).select_from(AttachmentV2)) == 0
            assert session.scalar(select(func.count()).select_from(v2_note_attachments)) == 0
    finally:
        engine.dispose()
    assert not file.exists()


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows junction scan semantics')
def test_scan_does_not_follow_junction_or_offer_its_target_for_cleanup(profile):
    file = profile['root'] / 'normal.txt'
    file.write_bytes(PAYLOAD)
    _attach(profile, 'att-normal', 'normal.txt', PAYLOAD)
    secret = profile['outside'] / 'secret.txt'
    secret.write_bytes(b'outside maintenance canary')
    _junction(profile['root'] / 'linked', profile['outside'])
    result = scan_attachment_storage(profile['database'], attachment_root=profile['root'], maintenance_dir=profile['database'].parent / 'maintenance')
    assert result.issues == () or all(i.category != 'unreferenced' for i in result.issues)
    assert [(i.category, i.relative_path, i.reason_code) for i in result.issues if i.category == 'path_invalid'] == [('path_invalid', 'linked', 'junction_not_allowed')]
    assert result.cleanup_preview['eligible_count'] == 0
    assert result.summary['categories']['normal']['count'] == 1
    assert secret.read_bytes() == b'outside maintenance canary'


def test_scan_reports_missing_referenced_file_without_cleaning_anything(profile):
    _attach(profile, 'att-missing', 'missing.txt', PAYLOAD)
    result = scan_attachment_storage(profile['database'], attachment_root=profile['root'], maintenance_dir=profile['database'].parent / 'maintenance')
    assert [(i.category, i.relative_path, i.reason_code) for i in result.issues] == [('missing', 'missing.txt', 'file_missing')]
    assert result.cleanup_preview['eligible_count'] == 0
    assert result.cleanup_preview['eligible'] == []
