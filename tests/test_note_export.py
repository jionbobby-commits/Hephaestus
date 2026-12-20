import json
from types import SimpleNamespace
from zipfile import ZipFile
from io import BytesIO

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.v2 import note_export
from app.v2.attachments import AttachmentError
from app.v2.contracts import NoteCreate, TagCreate, utc_now_iso
from app.v2.db import create_v2_db
from app.v2.dataport import SqlAlchemyDataPort
from app.v2.models import AttachmentV2, NoteV2


@pytest.fixture
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    create_v2_db(engine)
    with Session(engine, expire_on_commit=False) as db:
        yield db
    engine.dispose()


def test_export_notes_and_shared_attachment(session, tmp_path, monkeypatch):
    port = SqlAlchemyDataPort(session)
    tag = port.create_tag(TagCreate(name="研究"))
    first = port.create_note(NoteCreate(title="同名", content_html="<p>正文 <b>重点</b></p>", tags=[tag.id]))
    second = port.create_note(NoteCreate(title="同名"))
    deleted = port.create_note(NoteCreate(title="回收站"))
    port.trash_note(deleted.id)
    attachment = AttachmentV2(id="shared", original_name="资料.pdf", mime="application/pdf", size=3,
                              sha256="abc", kind="document", stored_name="file", created_at=utc_now_iso())
    session.add(attachment)
    for nid in (first.id, second.id):
        row = session.get(NoteV2, nid)
        row.attachments.append(attachment)
    session.commit()
    file = tmp_path / "data"
    file.write_bytes(b"pdf")
    calls = []
    def read(_session, nid, aid, **_kwargs):
        calls.append((nid, aid))
        return SimpleNamespace(path=file)
    monkeypatch.setattr(note_export, "prepare_attachment_content", read)
    archive, summary = note_export.build_export(session)
    with archive, ZipFile(archive) as z:
        root = note_export.ROOT
        data = json.loads(z.read(f"{root}/metadata/notes.json"))
        assert summary["note_count"] == 2 and summary["attachment_count"] == 1
        assert len(calls) == 1
        assert len({n["path"] for n in data["notes"]}) == 2
        assert all(n["attachment_ids"] == ["shared"] for n in data["notes"])
        record = next(n for n in data["notes"] if n["id"] == first.id)
        assert record["tags"] == [{"id": tag.id, "name": "研究"}]
        text = z.read(f"{root}/{record['path']}").decode()
        assert "**重点**" in text and "../attachments/" in text
        assert z.read(f"{root}/{data['attachments'][0]['path']}") == b"pdf"


def test_missing_attachment_keeps_notes(session, monkeypatch):
    port = SqlAlchemyDataPort(session)
    note = port.create_note(NoteCreate(title="笔记"))
    attachment = AttachmentV2(id="missing", original_name="图片.png", mime="image/png", size=1,
                              sha256="abc", kind="image", stored_name="file", created_at=utc_now_iso())
    session.add(attachment)
    row = session.get(NoteV2, note.id)
    row.attachments.append(attachment)
    session.commit()
    def missing(*args, **kwargs):
        raise AttachmentError("missing", "missing")
    monkeypatch.setattr(note_export, "prepare_attachment_content", missing)
    archive, summary = note_export.build_export(session, ids=[note.id])
    with archive, ZipFile(archive) as z:
        assert summary["attachment_count"] == 0
        assert summary["warnings"][0]["attachment_id"] == "missing"
        assert json.loads(z.read(f"{note_export.ROOT}/manifest.json"))["warnings"]


def test_markdown_blocks_and_selection(session):
    port = SqlAlchemyDataPort(session)
    note = port.create_note(NoteCreate(title="表格", content_html="<h2>标题</h2><table><tr><th>A</th></tr><tr><td>B</td></tr></table>"))
    port.create_note(NoteCreate(title="其他"))
    archive, summary = note_export.build_export(session, ids=[note.id, note.id])
    with archive, ZipFile(archive) as z:
        text = z.read(f"{note_export.ROOT}/notes/note-000001.md").decode()
        assert "## 标题" in text and "| --- |" in text
        assert summary["note_count"] == 1


def test_download_endpoint(session):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.v2.api import router
    from app.v2.db import get_v2_session

    port = SqlAlchemyDataPort(session)
    note = port.create_note(NoteCreate(title="下载测试"))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_v2_session] = lambda: session
    with TestClient(app) as client:
        url = "/api/v2/exports/notes"
        response = client.get(url, params={"ids": note.id})
        assert response.status_code == 200
        assert response.headers["X-Export-Notes"] == "1"
        with ZipFile(BytesIO(response.content)) as archive:
            assert json.loads(archive.read(f"{note_export.ROOT}/manifest.json"))["note_count"] == 1
        preview = client.head(url)
        assert preview.status_code == 200 and not preview.content
        assert preview.headers["X-Export-Notes"] == "1"


def test_trash_export_is_separate_and_manifest_matches(session):
    port = SqlAlchemyDataPort(session)
    live = port.create_note(NoteCreate(title="正常"))
    deleted = port.create_note(NoteCreate(title="已删除", content_html="<p>回收内容</p>"))
    port.trash_note(deleted.id)
    archive, summary = note_export.build_export(session, trashed=True)
    with archive, ZipFile(archive) as z:
        root = note_export.ROOT
        manifest = json.loads(z.read(f"{root}/manifest.json"))
        metadata = json.loads(z.read(f"{root}/metadata/notes.json"))
        assert manifest == summary
        assert manifest["note_count"] == len(metadata["notes"]) == 1
        assert manifest["attachment_count"] == 0
        record = metadata["notes"][0]
        assert record["id"] == deleted.id and record["id"] != live.id and record["is_trashed"]
        content = z.read(f"{root}/{record['path']}").decode("utf-8")
        assert record["title"] in content and "回收内容" in content
