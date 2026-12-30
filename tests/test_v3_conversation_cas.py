"""R-07 regressions for conversation metadata on real isolated SQLite files."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.main import app
from app.v2.ai.api import get_ai_secret_store
from app.v2.ai.secrets import InMemorySecretStore
from app.v2.ai.capability import CAPABILITY_HEADER, configure_capability_token, current_token, reset_for_tests
from app.v2.contracts import ConversationCreate, ConversationPatch
from app.v2.dataport import ConflictError, SqlAlchemyDataPort
from app.v2.db import configure_sqlite, create_v2_db, get_v2_session
from app.v2.models import ConversationV2

CAP_TOKEN = "v3-conversation-cas-capability-token-0123456789abcdef"


def _engine(database):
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
        first = port.create_conversation(ConversationCreate(
            provider_id="provider-fixture-a", model="fixture-model-a",
            title="原始会话（虚构）", system_prompt="原始系统提示（虚构）",
        ), model="fixture-model-a")
        other = port.create_conversation(ConversationCreate(
            provider_id="provider-fixture-b", model="fixture-model-b", title="独立会话（虚构）",
        ), model="fixture-model-b")
        first_message = port.append_message(first.id, role="user", content="虚构用户消息一")
        other_message = port.append_message(other.id, role="user", content="另一个虚构会话消息")
        row = session.get(ConversationV2, first.id)
        row.extra_json = json.dumps({"system_prompt": "原始系统提示（虚构）", "keep_key": {"nested": "保持不动"}}, ensure_ascii=False)
        session.commit()
    engine.dispose()
    return {"db": database, "id": first.id, "other": other.id, "message": first_message.id, "other_message": other_message.id}


def _fresh(profile):
    engine = _engine(profile["db"])
    try:
        with Session(engine, expire_on_commit=False) as session:
            return SqlAlchemyDataPort(session).get_conversation(profile["id"])
    finally:
        engine.dispose()


def _raw_rows(profile):
    engine = _engine(profile["db"])
    try:
        with engine.connect() as conn:
            return {
                "conversations": [tuple(row) for row in conn.execute(text("SELECT id,title,provider_id,model,archived_at,updated_at,revision,extra_json FROM v2_conversations ORDER BY id"))],
                "messages": [tuple(row) for row in conn.execute(text("SELECT id,conversation_id,role,content,status,sequence,error_code,updated_at,revision FROM v2_messages ORDER BY id"))],
            }
    finally:
        engine.dispose()


def test_two_preloaded_sessions_one_cas_winner_preserves_other_rows(profile):
    first, second = _engine(profile["db"]), _engine(profile["db"])
    cid = profile["id"]
    messages_before = _raw_rows(profile)["messages"]
    try:
        with Session(first, expire_on_commit=False) as a, Session(second, expire_on_commit=False) as b:
            port_a, port_b = SqlAlchemyDataPort(a), SqlAlchemyDataPort(b)
            stale_a, stale_b = port_a.get_conversation(cid), port_b.get_conversation(cid)
            assert stale_a.revision == stale_b.revision == 1
            winner = port_a.update_conversation(cid, ConversationPatch(
                title="写入者 A（虚构）", provider_id="provider-fixture-a2", model="fixture-model-a2",
                archived=True, system_prompt="写入者 A 的系统提示", revision=1,
            ))
            assert winner.revision == 2 and winner.title == "写入者 A（虚构）"
            assert winner.archived_at is not None and winner.system_prompt == "写入者 A 的系统提示"
            with pytest.raises(ConflictError, match="revision=2"):
                port_b.update_conversation(cid, ConversationPatch(
                    title="写入者 B（不得落盘）", provider_id="provider-fixture-b2", model="fixture-model-b2",
                    archived=False, system_prompt="写入者 B 的系统提示", revision=1,
                ))
            latest = port_b.get_conversation(cid)
            assert latest.model_dump() == winner.model_dump()
    finally:
        first.dispose()
        second.dispose()
    persisted = _fresh(profile)
    assert persisted.model_dump() == winner.model_dump()
    assert persisted.message_count == 1
    engine = _engine(profile["db"])
    try:
        with Session(engine) as session:
            other = SqlAlchemyDataPort(session).get_conversation(profile["other"])
            assert other.revision == 1 and other.title == "独立会话（虚构）" and other.system_prompt is None
            row = session.get(ConversationV2, cid)
            extra = json.loads(row.extra_json)
            assert extra["keep_key"] == {"nested": "保持不动"} and extra["system_prompt"] == "写入者 A 的系统提示"
    finally:
        engine.dispose()
    assert _raw_rows(profile)["messages"] == messages_before


def test_concurrent_file_connections_one_winner_monotonic_revision(profile):
    barrier = Barrier(2)
    cid = profile["id"]

    def writer(label):
        engine = _engine(profile["db"])
        try:
            with Session(engine, expire_on_commit=False) as session:
                port = SqlAlchemyDataPort(session)
                observed = port.get_conversation(cid)
                assert observed.revision == 1
                barrier.wait(timeout=10)
                try:
                    updated = port.update_conversation(cid, ConversationPatch(title=label, revision=observed.revision))
                    return ("ok", label, updated.revision)
                except ConflictError as exc:
                    return ("conflict", label, str(exc))
        finally:
            engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(writer, ["线程 A（虚构）", "线程 B（虚构）"]))
    assert [item[0] for item in results].count("ok") == 1
    assert [item[0] for item in results].count("conflict") == 1
    winner = next(item[1] for item in results if item[0] == "ok")
    conflict = next(item[2] for item in results if item[0] == "conflict")
    assert "revision=2" in conflict
    final = _fresh(profile)
    assert final.revision == 2 and final.title == winner and final.message_count == 1
    assert final.model == "fixture-model-a" and final.system_prompt == "原始系统提示（虚构）"
    engine = _engine(profile["db"])
    try:
        with Session(engine, expire_on_commit=False) as session:
            next_version = SqlAlchemyDataPort(session).update_conversation(cid, ConversationPatch(archived=True, revision=2))
            assert next_version.revision == 3 and next_version.title == winner and next_version.archived_at is not None
            assert SqlAlchemyDataPort(session).get_conversation(cid).revision == 3
    finally:
        engine.dispose()


def test_failed_commit_rolls_back_every_field_and_revision(profile, monkeypatch):
    engine = _engine(profile["db"])
    cid = profile["id"]
    raw_before = _raw_rows(profile)
    try:
        with Session(engine, expire_on_commit=False) as session:
            port = SqlAlchemyDataPort(session)
            before = port.get_conversation(cid)
            snapshot = before.model_dump()
            real_commit = session.commit

            def fail_commit():
                raise OperationalError("UPDATE v2_conversations", {}, Exception("模拟磁盘提交故障（虚构）"))

            monkeypatch.setattr(session, "commit", fail_commit)
            with pytest.raises(OperationalError):
                port.update_conversation(cid, ConversationPatch(
                    title="失败提交不得落盘", provider_id="provider-failure", model="failed-model",
                    archived=False, system_prompt="失败提交提示", revision=1,
                ))
            monkeypatch.setattr(session, "commit", real_commit)
            assert port.get_conversation(cid).model_dump() == snapshot
    finally:
        engine.dispose()
    assert _fresh(profile).model_dump() == snapshot
    assert _raw_rows(profile) == raw_before


def test_current_revision_clears_prompt_preserves_extra_and_no_revision_is_legacy(profile):
    engine = _engine(profile["db"])
    cid = profile["id"]
    try:
        with Session(engine, expire_on_commit=False) as session:
            port = SqlAlchemyDataPort(session)
            first = port.update_conversation(cid, ConversationPatch(title="无版本号的兼容重命名"))
            assert first.revision == 2 and first.title == "无版本号的兼容重命名"
            assert first.model == "fixture-model-a" and first.system_prompt == "原始系统提示（虚构）"
            assert first.archived_at is None and first.message_count == 1
            cleared = port.update_conversation(cid, ConversationPatch(system_prompt="", revision=2))
            assert cleared.revision == 3 and cleared.system_prompt is None and cleared.title == first.title
            row = session.get(ConversationV2, cid)
            extra = json.loads(row.extra_json)
            assert "system_prompt" not in extra and extra["keep_key"] == {"nested": "保持不动"}
            restored = port.update_conversation(cid, ConversationPatch(system_prompt="新提示（虚构）", revision=3))
            assert restored.revision == 4 and restored.system_prompt == "新提示（虚构）"
            assert restored.title == first.title and restored.message_count == 1
    finally:
        engine.dispose()
    assert _fresh(profile).revision == 4


def test_malformed_extra_json_is_replaced_safely_when_prompt_saved(profile):
    engine = _engine(profile["db"])
    cid = profile["id"]
    try:
        with engine.begin() as connection:
            connection.execute(update(ConversationV2).where(ConversationV2.id == cid).values(extra_json="{broken"))
        with Session(engine, expire_on_commit=False) as session:
            updated = SqlAlchemyDataPort(session).update_conversation(cid, ConversationPatch(system_prompt="恢复后的提示", revision=1))
            assert updated.revision == 2 and updated.system_prompt == "恢复后的提示"
    finally:
        engine.dispose()
    engine = _engine(profile["db"])
    try:
        with Session(engine) as session:
            assert json.loads(session.get(ConversationV2, cid).extra_json) == {"system_prompt": "恢复后的提示"}
    finally:
        engine.dispose()


def test_http_stale_patch_is_409_missing_404_and_delete_is_isolated(profile):
    engine = _engine(profile["db"])
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)

    def override():
        with factory() as session:
            yield session

    app.dependency_overrides[get_v2_session] = override
    # The metadata route builds ChatService, whose provider dependency initializes
    # a system key store on some platforms. This test never uses provider secrets.
    app.dependency_overrides[get_ai_secret_store] = lambda: InMemorySecretStore()
    configure_capability_token(CAP_TOKEN)
    cid = profile["id"]
    other_id = profile["other"]
    try:
        with TestClient(app, headers={CAPABILITY_HEADER: current_token()}) as client:
            url = "/api/v2/ai/conversations/" + cid
            current = client.patch(url, json={"title": "HTTP 首次保存（虚构）", "revision": 1})
            assert current.status_code == 200 and current.json()["revision"] == 2
            stale = client.patch(url, json={"title": "旧写入者（不得落盘）", "archived": True, "system_prompt": "不能应用", "revision": 1})
            assert stale.status_code == 409
            assert stale.json()["error"]["code"] == "conflict" and "revision=2" in stale.json()["error"]["message"]
            reread = client.get(url)
            assert reread.status_code == 200
            waited = reread.json()["conversation"]
            assert waited["revision"] == 2
            assert waited["title"] == "HTTP 首次保存（虚构）" and waited["archived_at"] is None
            assert waited["system_prompt"] == "原始系统提示（虚构）"
            next_patch = client.patch(url, json={"title": "HTTP 新标题（虚构）", "revision": 2})
            assert next_patch.status_code == 200 and next_patch.json()["revision"] == 3
            legacy = client.patch(url, json={"archived": True})
            assert legacy.status_code == 200 and legacy.json()["revision"] == 4 and legacy.json()["title"] == "HTTP 新标题（虚构）"
            missing = client.patch("/api/v2/ai/conversations/not-present", json={"title": "不存在", "revision": 1})
            assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"
            assert client.patch(url, json={"revision": 4}).status_code == 422
            other = client.delete("/api/v2/ai/conversations/" + other_id)
            assert other.status_code == 204
    finally:
        app.dependency_overrides.pop(get_v2_session, None)
        app.dependency_overrides.pop(get_ai_secret_store, None)
        reset_for_tests()
        engine.dispose()
    final = _fresh(profile)
    assert final.revision == 4 and final.archived_at is not None and final.title == "HTTP 新标题（虚构）"
    engine = _engine(profile["db"])
    try:
        with Session(engine) as session:
            assert session.get(ConversationV2, other_id) is None
            assert len(session.execute(text("SELECT id FROM v2_messages WHERE conversation_id=:cid"), {"cid": cid}).all()) == 1
    finally:
        engine.dispose()


def test_message_status_cas_fences_late_writer_and_unrelated_conversation(profile):
    engine = _engine(profile["db"])
    cid = profile["id"]
    try:
        with Session(engine, expire_on_commit=False) as session:
            port = SqlAlchemyDataPort(session)
            pending = port.append_message(cid, role="assistant", content="", status="streaming")
            stopped = port.update_message_if_status(pending.id, expected_statuses=("pending", "streaming"), status="stopped", content="已停止的虚构回复")
            assert stopped is not None and stopped.status == "stopped" and stopped.revision == 2
            late = port.update_message_if_status(pending.id, expected_statuses=("pending", "streaming"), status="complete", content="迟到回复不得覆盖")
            assert late is None
            message = port.get_message(pending.id)
            assert message.status == "stopped" and message.content == "已停止的虚构回复" and message.revision == 2
            other = port.get_conversation(profile["other"])
            assert other.revision == 1 and other.message_count == 1
    finally:
        engine.dispose()
