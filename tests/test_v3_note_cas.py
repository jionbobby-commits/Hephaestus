"""R-05 regressions on isolated file-backed SQLite databases (fake data only)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.main import app
from app.v2.contracts import NoteCreate, NotePatch, TagCreate
from app.v2.dataport import ConflictError, InvalidReferenceError, SqlAlchemyDataPort
from app.v2.db import configure_sqlite, create_v2_db, get_v2_session


def _engine(database: Path):
    engine = create_engine(
        "sqlite:///" + database.as_posix(),
        connect_args={"check_same_thread": False, "timeout": 10.0},
    )
    configure_sqlite(engine)
    return engine


@pytest.fixture()
def profile(tmp_path):
    database = tmp_path / "profile" / "hephaestus.db"
    database.parent.mkdir()
    engine = _engine(database)
    create_v2_db(engine)
    with Session(engine, expire_on_commit=False) as session:
        port = SqlAlchemyDataPort(session)
        first_tag = port.create_tag(TagCreate(name="初始标签", color="#48be80"))
        second_tag = port.create_tag(TagCreate(name="新标签", color="#7c83e6"))
        note = port.create_note(
            NoteCreate(title="原始标题（虚构）", content_html="<p>原始正文（虚构）</p>", category="原始分类", tags=[first_tag.id])
        )
        other = port.create_note(NoteCreate(title="另一条独立笔记（虚构）", content_html="<p>不要被连带修改</p>"))
    engine.dispose()
    return {
        "db": database,
        "note_id": note.id,
        "other_id": other.id,
        "first_tag": first_tag.id,
        "second_tag": second_tag.id,
    }


def _fresh(profile):
    engine = _engine(profile["db"])
    try:
        with Session(engine, expire_on_commit=False) as session:
            return SqlAlchemyDataPort(session).get_note(profile["note_id"])
    finally:
        engine.dispose()


def test_two_preloaded_sessions_have_one_cas_winner(profile):
    first = _engine(profile["db"])
    second = _engine(profile["db"])
    note_id = profile["note_id"]
    try:
        with Session(first, expire_on_commit=False) as a, Session(second, expire_on_commit=False) as b:
            port_a, port_b = SqlAlchemyDataPort(a), SqlAlchemyDataPort(b)
            stale_a = port_a.get_note(note_id)
            stale_b = port_b.get_note(note_id)
            assert stale_a.revision == stale_b.revision == 1
            winner = port_a.update_note(note_id, NotePatch(
                title="写入者 A", content_html="<p>正文 A</p>", content_text="正文 A",
                category="分类 A", is_favorite=True, tags=[profile["second_tag"]], revision=1,
            ))
            assert winner.revision == 2 and winner.title == "写入者 A"
            assert [tag.id for tag in winner.tags] == [profile["second_tag"]]
            with pytest.raises(ConflictError, match="revision=2"):
                port_b.update_note(note_id, NotePatch(
                    title="写入者 B（不得落盘）", content_text="正文 B", category="分类 B",
                    is_favorite=False, tags=[profile["first_tag"]], revision=1,
                ))
            latest = port_b.get_note(note_id)
            assert latest.revision == 2 and latest.title == "写入者 A"
            assert latest.content_text == "正文 A" and latest.category == "分类 A"
            assert latest.is_favorite is True
            assert [tag.id for tag in latest.tags] == [profile["second_tag"]]
    finally:
        first.dispose()
        second.dispose()
    engine = _engine(profile["db"])
    try:
        with Session(engine, expire_on_commit=False) as fresh:
            port = SqlAlchemyDataPort(fresh)
            persisted = port.get_note(note_id)
            assert persisted.model_dump() == latest.model_dump()
            untouched = port.get_note(profile["other_id"])
            assert untouched.revision == 1 and untouched.title == "另一条独立笔记（虚构）"
    finally:
        engine.dispose()


def test_concurrent_connections_one_winner_and_monotonic_revision(profile):
    barrier = Barrier(2)
    note_id = profile["note_id"]

    def writer(label: str):
        engine = _engine(profile["db"])
        try:
            with Session(engine, expire_on_commit=False) as session:
                port = SqlAlchemyDataPort(session)
                observed = port.get_note(note_id)
                assert observed.revision == 1
                barrier.wait(timeout=10)
                try:
                    updated = port.update_note(
                        note_id, NotePatch(title=label, content_text="正文 " + label, revision=observed.revision)
                    )
                    return ("ok", label, updated.revision)
                except ConflictError as exc:
                    return ("conflict", label, str(exc))
        finally:
            engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(writer, ["线程 A", "线程 B"]))
    assert [item[0] for item in results].count("ok") == 1
    assert [item[0] for item in results].count("conflict") == 1
    winner = next(item[1] for item in results if item[0] == "ok")
    conflict = next(item[2] for item in results if item[0] == "conflict")
    assert "revision=2" in conflict
    final = _fresh(profile)
    assert final.revision == 2 and final.title == winner and final.content_text == "正文 " + winner
    engine = _engine(profile["db"])
    try:
        with Session(engine, expire_on_commit=False) as session:
            next_revision = SqlAlchemyDataPort(session).update_note(note_id, NotePatch(title="顺序下一步", revision=2))
            assert next_revision.revision == 3 and next_revision.title == "顺序下一步"
            assert SqlAlchemyDataPort(session).get_note(note_id).revision == 3
    finally:
        engine.dispose()


def test_invalid_tag_or_stale_revision_rolls_back_every_field(profile):
    engine = _engine(profile["db"])
    try:
        with Session(engine, expire_on_commit=False) as session:
            port = SqlAlchemyDataPort(session)
            before = port.get_note(profile["note_id"])
            changed = port.update_note(profile["note_id"], NotePatch(title="无版本号的兼容更新"))
            assert changed.revision == 2 and changed.title == "无版本号的兼容更新"
            snapshot = changed.model_dump()
            with pytest.raises(InvalidReferenceError):
                port.update_note(profile["note_id"], NotePatch(
                    title="不应落盘", content_text="不应落盘", category="不应落盘",
                    is_favorite=True, tags=["missing-tag"], revision=2,
                ))
            after = port.get_note(profile["note_id"])
            assert after.model_dump() == snapshot
            with pytest.raises(ConflictError):
                port.update_note(profile["note_id"], NotePatch(title="太旧", revision=1))
            assert port.get_note(profile["note_id"]).model_dump() == snapshot
            third = port.update_note(profile["note_id"], NotePatch(content_text="仅改正文", revision=2))
            assert third.revision == 3 and third.title == changed.title
            assert third.tags and third.tags[0].id == profile["first_tag"]
    finally:
        engine.dispose()


@pytest.mark.parametrize("action", ["favorite", "trash", "restore"])
def test_transition_from_stale_session_preserves_newer_note_fields(profile, action):
    note_id = profile["note_id"]
    setup = _engine(profile["db"])
    try:
        with Session(setup, expire_on_commit=False) as session:
            port = SqlAlchemyDataPort(session)
            base = port.trash_note(note_id) if action == "restore" else port.get_note(note_id)
            expected_revision = base.revision
            assert expected_revision == (2 if action == "restore" else 1)
            assert base.is_trashed is (action == "restore")
    finally:
        setup.dispose()
    first, second = _engine(profile["db"]), _engine(profile["db"])
    try:
        with Session(first, expire_on_commit=False) as a, Session(second, expire_on_commit=False) as b:
            port_a, port_b = SqlAlchemyDataPort(a), SqlAlchemyDataPort(b)
            assert port_a.get_note(note_id).revision == expected_revision
            assert port_b.get_note(note_id).revision == expected_revision  # stale identity-map copy
            newer = port_a.update_note(note_id, NotePatch(
                title="刚保存的新标题", content_text="刚保存的新正文", revision=expected_revision,
            ))
            assert newer.revision == expected_revision + 1
            if action == "favorite":
                result = port_b.set_favorite(note_id, True)
                assert result.is_favorite is True and result.favorited_at is not None
            elif action == "trash":
                result = port_b.trash_note(note_id)
                assert result.is_trashed is True and result.trashed_at is not None
            else:
                result = port_b.restore_note(note_id)
                assert result.is_trashed is False and result.trashed_at is None
            assert result.title == "刚保存的新标题" and result.content_text == "刚保存的新正文"
            assert result.revision == expected_revision + 2
            reread = port_b.get_note(note_id)
            assert reread.model_dump() == result.model_dump()
    finally:
        first.dispose()
        second.dispose()
    persisted = _fresh(profile)
    assert persisted.title == "刚保存的新标题" and persisted.content_text == "刚保存的新正文"
    assert persisted.revision == expected_revision + 2
    assert persisted.is_trashed is (action == "trash")
    assert persisted.is_favorite is (action == "favorite")


def test_repeat_trash_and_restore_are_idempotent_without_revision_bump(profile):
    engine = _engine(profile["db"])
    try:
        with Session(engine, expire_on_commit=False) as session:
            port = SqlAlchemyDataPort(session)
            trashed = port.trash_note(profile["note_id"])
            repeated = port.trash_note(profile["note_id"])
            assert (trashed.revision, trashed.trashed_at) == (2, repeated.trashed_at)
            assert repeated.revision == 2 and repeated.is_trashed is True
            restored = port.restore_note(profile["note_id"])
            repeated_restore = port.restore_note(profile["note_id"])
            assert restored.revision == repeated_restore.revision == 3
            assert restored.trashed_at is None and repeated_restore.is_trashed is False
    finally:
        engine.dispose()


def test_http_stale_patch_is_409_and_current_patch_advances_revision(profile):
    engine = _engine(profile["db"])
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)

    def override():
        with factory() as session:
            yield session

    app.dependency_overrides[get_v2_session] = override
    try:
        with TestClient(app) as client:
            current = client.patch(f"/api/v2/notes/{profile['note_id']}", json={"title": "HTTP 首次保存", "revision": 1})
            assert current.status_code == 200 and current.json()["revision"] == 2
            stale = client.patch(f"/api/v2/notes/{profile['note_id']}", json={"title": "旧写入者", "revision": 1})
            assert stale.status_code == 409
            assert "revision=2" in stale.json().get("detail", "")
            reread = client.get(f"/api/v2/notes/{profile['note_id']}")
            assert reread.json()["title"] == "HTTP 首次保存" and reread.json()["revision"] == 2
            next_patch = client.patch(f"/api/v2/notes/{profile['note_id']}", json={"title": "HTTP 新标题", "revision": 2})
            assert next_patch.status_code == 200 and next_patch.json()["revision"] == 3
            favorite = client.patch(f"/api/v2/notes/{profile['note_id']}/favorite", json={"favorite": True})
            assert favorite.status_code == 200 and favorite.json()["revision"] == 4
            missing = client.patch("/api/v2/notes/not-present", json={"title": "不存在", "revision": 1})
            assert missing.status_code == 404
    finally:
        app.dependency_overrides.pop(get_v2_session, None)
        engine.dispose()
