"""V3 conversation lifecycle races: deterministic SQLite + fake-provider regressions."""
from __future__ import annotations

import json
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.v2.ai.api import get_ai_secret_store, get_ai_transport
from app.v2.ai.capability import CAPABILITY_HEADER, configure_capability_token, current_token, reset_for_tests
from app.v2.ai.chat import ChatService
from app.v2.ai.secrets import InMemorySecretStore
from app.v2.ai.service import AIProviderService
from app.v2.ai.transport import HttpResponse, HttpResponseStream
from app.v2.contracts import AIProviderConfigCreate, ConversationCreate, SendMessageRequest
from app.v2.dataport import SqlAlchemyDataPort
from app.v2.db import configure_sqlite, create_v2_db, get_v2_session

OPENAI_BASE = "http://127.0.0.1:8080/v1"
CAP_TOKEN = "v3-lifecycle-test-capability-0123456789abcdef0123456789abcdef"
FAKE_KEY = "sk-lifecycle-test-never-used"


def _stream_lines(chunks):
    lines = []
    for text in chunks:
        event = {"choices": [{"delta": {"content": text}, "finish_reason": None}]}
        lines.append(("data: " + json.dumps(event, ensure_ascii=False) + "\n").encode())
    lines.append(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n')
    lines.append(b"data: [DONE]\n")
    return lines


class _LifecycleTransport:
    """Only queues deterministic in-memory provider responses; no sockets or real data."""

    def __init__(self):
        self.calls = []
        self.stream_calls = []
        self.responses = []
        self.streams = []

    def request(self, method, url, *, headers, json_body, timeout, max_bytes, resolved_ips=None):
        self.calls.append({"method": method, "url": url, "json": json_body})
        assert self.responses, "unexpected provider request"
        payload = self.responses.pop(0)
        return HttpResponse(status=200, headers={"content-type": "application/json"}, body=json.dumps(payload, ensure_ascii=False).encode())

    def stream(self, method, url, *, headers, json_body, timeout, max_bytes, resolved_ips=None):
        self.stream_calls.append({"method": method, "url": url, "json": json_body})
        assert self.streams, "unexpected provider stream"
        lines = self.streams.pop(0)
        return HttpResponseStream(status=200, headers={"content-type": "text/event-stream"}, lines=iter(lines), close=lambda: None)


def _tool_call():
    return {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [{
        "id": "call-lifecycle-1", "type": "function", "function": {"name": "list_tags", "arguments": "{}"},
    }]}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6}}


def _final_answer():
    return {"choices": [{"message": {"role": "assistant", "content": "最终答复"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 5, "completion_tokens": 4, "total_tokens": 9}}


@pytest.fixture()
def lifecycle_env():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    configure_sqlite(engine)
    create_v2_db(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    store = InMemorySecretStore()
    transport = _LifecycleTransport()

    def override_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_v2_session] = override_session
    app.dependency_overrides[get_ai_secret_store] = lambda: store
    app.dependency_overrides[get_ai_transport] = lambda: transport
    configure_capability_token(CAP_TOKEN)
    headers = {CAPABILITY_HEADER: current_token()}
    try:
        with TestClient(app, headers=headers) as client:
            response = client.post("/api/v2/ai/providers", json={
                "kind": "openai", "label": "生命周期假 Provider", "base_url": OPENAI_BASE,
                "model": "gpt-lifecycle-test", "api_key": FAKE_KEY,
                "params": {"temperature": 0.2, "max_tokens": 64, "timeout_seconds": 5},
            })
            assert response.status_code == 201, response.text
            provider = response.json()
            response = client.post("/api/v2/ai/conversations", json={"provider_id": provider["id"], "title": "生命周期测试"})
            assert response.status_code == 201, response.text
            yield {"client": client, "conversation": response.json(), "transport": transport,
                   "factory": factory, "store": store, "engine": engine}
    finally:
        app.dependency_overrides.pop(get_v2_session, None)
        app.dependency_overrides.pop(get_ai_secret_store, None)
        app.dependency_overrides.pop(get_ai_transport, None)
        reset_for_tests()
        engine.dispose()


def _service(env):
    port = SqlAlchemyDataPort(env["factory"]())
    providers = AIProviderService(port, secret_store=env["store"], transport=env["transport"], platform="desktop")
    return ChatService(port, providers, session_factory=env["factory"], platform="desktop")


def _read_assistant(env):
    with env["factory"]() as session:
        port = SqlAlchemyDataPort(session)
        page = port.list_messages(env["conversation"]["id"], page=1, page_size=200)
        return [item for item in page.items if item.role == "assistant"][-1]


def _events(chunks):
    return [json.loads(chunk[6:]) for chunk in chunks if chunk.startswith("data: ")]


@pytest.mark.parametrize("tools", [False, True], ids=["ordinary", "read-tools"])
@pytest.mark.parametrize("stream", [False, True], ids=["sync", "stream"])
def test_stop_wins_if_completion_is_scheduled_first(lifecycle_env, monkeypatch, stream, tools):
    """Pause a real completion write, let /stop commit, then resume the writer."""
    env = lifecycle_env
    transport = env["transport"]
    if tools:
        transport.responses.extend([_tool_call(), _final_answer()])
    else:
        transport.streams.append(_stream_lines(["最终答复"]))
    original_update = SqlAlchemyDataPort.update_message
    original_cas = SqlAlchemyDataPort.update_message_if_status
    at_write = threading.Event()
    resume = threading.Event()
    worker_name = "lifecycle-terminal-worker"

    def gated_update(self, message_id, **kwargs):
        if threading.current_thread().name == worker_name and kwargs.get("status") == "complete":
            at_write.set()
            assert resume.wait(5), "test did not release completion writer"
        return original_update(self, message_id, **kwargs)

    def gated_cas(self, message_id, **kwargs):
        if threading.current_thread().name == worker_name and kwargs.get("status") == "complete":
            at_write.set()
            assert resume.wait(5), "test did not release completion writer"
        return original_cas(self, message_id, **kwargs)

    monkeypatch.setattr(SqlAlchemyDataPort, "update_message", gated_update)
    monkeypatch.setattr(SqlAlchemyDataPort, "update_message_if_status", gated_cas)
    payload = SendMessageRequest(content="停止与完成竞争", stream=stream, allowed_tools=["list_tags"] if tools else [])
    result = {}

    def run_generation():
        try:
            worker = _service(env)
            if stream:
                generator = worker.stream_message(env["conversation"]["id"], payload)
                result["events"] = list(generator)
            else:
                result["reply"] = worker.send_message(env["conversation"]["id"], payload)
        except BaseException as exc:
            result["raised"] = exc

    worker = threading.Thread(target=run_generation, name=worker_name, daemon=True)
    worker.start()
    try:
        assert at_write.wait(5), "generation did not reach its terminal write"
        stopped = _service(env).stop(env["conversation"]["id"])
        assert stopped.stopped is True
        assert stopped.message is not None and stopped.message.status == "stopped"
    finally:
        resume.set()
        worker.join(5)
    assert not worker.is_alive()
    assert "raised" not in result, repr(result.get("raised"))
    persisted = _read_assistant(env)
    assert persisted.status == "stopped" and persisted.error_code is None
    if stream:
        events = _events(result["events"])
        assert [item["type"] for item in events if item["type"] in {"stopped", "done", "error"}] == ["stopped"]
    else:
        assert result["reply"].assistant_message.status == "stopped"
        assert result["reply"].assistant_message.error_code is None


@pytest.mark.parametrize("tools", [False, True], ids=["ordinary", "read-tools"])
@pytest.mark.parametrize("stream", [False, True], ids=["sync", "stream"])
def test_stop_before_streaming_transition_cannot_be_resurrected(lifecycle_env, monkeypatch, stream, tools):
    """A stop arriving after pending creation but before provider start must win."""
    env = lifecycle_env
    transport = env["transport"]
    if tools:
        transport.responses.extend([_tool_call(), _final_answer()])
    else:
        transport.streams.append(_stream_lines(["不应调用或提交"]))
    original_update = SqlAlchemyDataPort.update_message
    original_cas = SqlAlchemyDataPort.update_message_if_status
    at_write = threading.Event()
    resume = threading.Event()
    worker_name = "lifecycle-start-worker"

    def gated_update(self, message_id, **kwargs):
        if threading.current_thread().name == worker_name and kwargs.get("status") == "streaming":
            at_write.set()
            assert resume.wait(5), "test did not release streaming writer"
        return original_update(self, message_id, **kwargs)

    def gated_cas(self, message_id, **kwargs):
        if threading.current_thread().name == worker_name and kwargs.get("status") == "streaming":
            at_write.set()
            assert resume.wait(5), "test did not release streaming writer"
        return original_cas(self, message_id, **kwargs)

    monkeypatch.setattr(SqlAlchemyDataPort, "update_message", gated_update)
    monkeypatch.setattr(SqlAlchemyDataPort, "update_message_if_status", gated_cas)
    payload = SendMessageRequest(content="启动前停止竞争", stream=stream, allowed_tools=["list_tags"] if tools else [])
    result = {}

    def run_generation():
        try:
            worker = _service(env)
            if stream:
                generator = worker.stream_message(env["conversation"]["id"], payload)
                result["events"] = list(generator)
            else:
                result["reply"] = worker.send_message(env["conversation"]["id"], payload)
        except BaseException as exc:
            result["raised"] = exc

    worker = threading.Thread(target=run_generation, name=worker_name, daemon=True)
    worker.start()
    try:
        assert at_write.wait(5), "generation did not reach its first status write"
        stopped = _service(env).stop(env["conversation"]["id"])
        assert stopped.stopped is True
        assert stopped.message is not None and stopped.message.status == "stopped"
    finally:
        resume.set()
        worker.join(5)
    assert not worker.is_alive()
    assert "raised" not in result, repr(result.get("raised"))
    persisted = _read_assistant(env)
    assert persisted.status == "stopped" and persisted.error_code is None and persisted.content == ""
    assert transport.calls == [] and transport.stream_calls == []
    if stream:
        events = _events(result["events"])
        assert [item["type"] for item in events if item["type"] in {"stopped", "done", "error", "delta", "tool_start", "tool_result"}] == ["stopped"]
    else:
        assert result["reply"].assistant_message.status == "stopped"
        assert result["reply"].assistant_message.error_code is None


def test_repeated_stop_is_idempotent_while_worker_is_blocked(lifecycle_env, monkeypatch):
    """A losing/repeated /stop must not touch the winner's terminal revision."""
    env = lifecycle_env
    transport = env["transport"]
    original_stream = transport.stream
    provider_started = threading.Event()
    resume = threading.Event()

    def blocked_stream(*args, **kwargs):
        provider_started.set()
        assert resume.wait(5), "test did not release fake provider"
        return original_stream(*args, **kwargs)

    monkeypatch.setattr(transport, "stream", blocked_stream)
    result = {}

    def run_generation():
        try:
            result["events"] = list(_service(env).stream_message(
                env["conversation"]["id"], SendMessageRequest(content="重复停止", stream=True)
            ))
        except BaseException as exc:
            result["raised"] = exc

    worker = threading.Thread(target=run_generation, daemon=True)
    worker.start()
    try:
        assert provider_started.wait(3)
        first = _service(env).stop(env["conversation"]["id"])
        assert first.stopped is True and first.message is not None
        stopped = _read_assistant(env)
        second = _service(env).stop(env["conversation"]["id"])
        assert second.stopped is False and second.message is not None
        assert second.message.status == "stopped" and second.message.revision == stopped.revision
        assert second.message.error_code is None and _read_assistant(env) == stopped
    finally:
        resume.set()
        worker.join(5)
    assert not worker.is_alive() and "raised" not in result, repr(result.get("raised"))
    final = _read_assistant(env)
    assert final == stopped
    third = _service(env).stop(env["conversation"]["id"], final.id)
    assert third.stopped is False and third.message == stopped
    events = _events(result["events"])
    assert [item["type"] for item in events if item["type"] in {"stopped", "done", "error"}] == ["stopped"]
    assert _service(env)._active_ids() == set()


@pytest.mark.parametrize("tools", [False, True], ids=["ordinary", "read-tools"])
@pytest.mark.parametrize("stream", [False, True], ids=["sync", "stream"])
def test_stop_after_completion_preserves_reply_and_revision(lifecycle_env, stream, tools):
    env = lifecycle_env
    transport = env["transport"]
    if tools:
        transport.responses.extend([_tool_call(), _final_answer()])
    else:
        # Sync ordinary turns also consume chat_stream internally; stream=True only
        # selects SSE transport to the browser. Both append the same fake delta.
        transport.streams.append(_stream_lines(["最终答复"]))
    service = _service(env)
    payload = SendMessageRequest(content="已完成再停止", stream=stream, allowed_tools=["list_tags"] if tools else [])
    if stream:
        events = _events(list(service.stream_message(env["conversation"]["id"], payload)))
        assert [item["type"] for item in events if item["type"] in {"done", "stopped", "error"}] == ["done"]
    else:
        assert service.send_message(env["conversation"]["id"], payload).assistant_message.status == "complete"
    committed = _read_assistant(env)
    assert committed.status == "complete" and committed.error_code is None and committed.content == "最终答复"
    for message_id in (None, committed.id):
        for _ in range(2):
            late = _service(env).stop(env["conversation"]["id"], message_id)
            assert late.stopped is False
            # Without an explicit id, /stop has no live target to report. With
            # one, it returns the already-complete row without writing it.
            assert late.message == (None if message_id is None else committed)
            assert _read_assistant(env) == committed
    assert _service(env)._active_ids() == set()


def test_concurrent_stop_requests_have_one_winner_on_file_database(tmp_path):
    """Separate SQLite connections, separate services, no shared in-memory shortcut."""
    engine = create_engine(
        "sqlite:///" + tmp_path.joinpath("lifecycle-concurrent.db").as_posix(),
        connect_args={"check_same_thread": False},
    )
    configure_sqlite(engine)
    create_v2_db(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        with factory() as session:
            port = SqlAlchemyDataPort(session)
            provider = port.create_ai_provider(AIProviderConfigCreate(kind="openai", label="并发停止假 Provider", base_url=OPENAI_BASE, model="gpt-lifecycle-test"))
            conversation = port.create_conversation(ConversationCreate(provider_id=provider.id, title="并发停止测试"), model="")
            pending = port.append_message(conversation.id, role="assistant", content="已提交的部分", status="streaming")
        count = 6
        barrier = threading.Barrier(count)
        outcomes = [None] * count
        failures = [None] * count
        sessions = []

        def stop_once(index):
            session = factory()
            sessions.append(session)
            port = SqlAlchemyDataPort(session)
            providers = AIProviderService(port, secret_store=InMemorySecretStore(), transport=_LifecycleTransport(), platform="desktop")
            service = ChatService(port, providers, session_factory=factory, platform="desktop")
            try:
                barrier.wait(3)
                outcomes[index] = service.stop(conversation.id, pending.id)
            except BaseException as exc:
                failures[index] = exc

        threads = [threading.Thread(target=stop_once, args=(index,), daemon=True) for index in range(count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(8)
        try:
            assert not any(thread.is_alive() for thread in threads)
            assert failures == [None] * count, repr(failures)
            assert [item.stopped for item in outcomes].count(True) == 1
            assert all(item.message is not None and item.message.status == "stopped" for item in outcomes)
            with factory() as session:
                final = SqlAlchemyDataPort(session).get_message(pending.id)
            assert final.status == "stopped" and final.error_code is None
            assert final.content == pending.content and final.revision == pending.revision + 1
            assert len({item.message.revision for item in outcomes}) == 1
        finally:
            for session in sessions:
                session.close()
    finally:
        engine.dispose()


def test_recovered_stale_message_cannot_be_overwritten_by_late_cas(lifecycle_env):
    env = lifecycle_env
    with env["factory"]() as session:
        port = SqlAlchemyDataPort(session)
        pending = port.append_message(env["conversation"]["id"], role="assistant", content="中途崩溃", status="streaming")
    from sqlalchemy import update
    from app.v2.models import MessageV2

    with env["factory"]() as session:
        session.execute(update(MessageV2).where(MessageV2.id == pending.id).values(updated_at="2000-01-01T00:00:00.000Z"))
        session.commit()
        port = SqlAlchemyDataPort(session)
        assert port.recover_stale_messages(env["conversation"]["id"], older_than_seconds=1) == 1
        recovered = port.get_message(pending.id)
        assert recovered.status == "error" and recovered.error_code == "generation_interrupted"
        late = port.update_message_if_status(
            pending.id, expected_statuses=("pending", "streaming"),
            content="迟到的回答", status="complete", error_code=None,
        )
        assert late is None
        assert port.get_message(pending.id) == recovered
