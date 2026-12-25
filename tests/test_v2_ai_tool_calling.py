"""V3 tool-calling tests use fake transports and isolated in-memory databases only."""
from __future__ import annotations

import json
import threading
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.v2.ai import tool_calling
from app.v2.ai.api import get_ai_secret_store, get_ai_transport
from app.v2.ai.capability import CAPABILITY_HEADER, configure_capability_token, current_token, reset_for_tests
from app.v2.ai.chat import ChatService
from app.v2.ai.errors import AIError
from app.v2.ai.secrets import InMemorySecretStore
from app.v2.ai.service import AIProviderService
from app.v2.ai.tool_calling import ToolLoopBudget, ToolLoopCancelled, run_tool_loop
from app.v2.ai.tools import NoteToolService
from app.v2.ai.transport import HttpResponse, HttpResponseStream, TransportTimeout
from app.v2.contracts import (
    NoteCreate, RegenerateRequest, SendMessageRequest, TagCreate,
)
from app.v2.dataport import SqlAlchemyDataPort
from app.v2.db import configure_sqlite, create_v2_db, get_v2_session

OPENAI_BASE = "http://127.0.0.1:8080/v1"
OLLAMA_BASE = "http://127.0.0.1:11434"
CAP_TOKEN = "v3-tool-loop-test-capability-0123456789abcdef0123456789abcdef"
API_KEY = "sk-v3-test-never-leak"
SECRET_BODY = "私密正文XYZ-这段内容只能作为受控工具结果使用，不应出现在进度事件中。"
NOTE_TITLE = "晨间计划"


def _sse_lines(chunks):
    lines = []
    for text in chunks:
        event = {"choices": [{"delta": {"content": text}, "finish_reason": None}]}
        lines.append(("data: " + json.dumps(event, ensure_ascii=False) + "\n").encode())
    lines.append(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n')
    lines.append(b"data: [DONE]\n")
    return lines


class ToolTransport:
    """Queueable HTTP fake. It records payloads but never opens a socket."""

    def __init__(self):
        self.calls = []
        self.stream_calls = []
        self._queue = []
        self._stream_queue = []

    def route(self, payload, status=200):
        self._queue.append((status, payload))

    def route_function(self, fn):
        self._queue.append(fn)

    def route_stream(self, lines, status=200):
        self._stream_queue.append((status, lines))

    def request(self, method, url, *, headers, json_body, timeout, max_bytes, resolved_ips=None):
        self.calls.append({"method": method, "url": url, "json": json_body, "timeout": timeout})
        assert self._queue, "unexpected provider HTTP request"
        item = self._queue.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item(json_body)
        if isinstance(item, tuple):
            status, payload = item
        else:
            status, payload = 200, item
        body = bytes(payload) if isinstance(payload, (bytes, bytearray)) else json.dumps(payload, ensure_ascii=False).encode()
        return HttpResponse(status=status, headers={"content-type": "application/json"}, body=body)

    def stream(self, method, url, *, headers, json_body, timeout, max_bytes, resolved_ips=None):
        self.stream_calls.append({"method": method, "url": url, "json": json_body})
        assert self._stream_queue, "unexpected streaming request"
        status, lines = self._stream_queue.pop(0)
        iterator = iter(lines) if not callable(lines) else lines()
        return HttpResponseStream(status=status, headers={"content-type": "text/event-stream"}, lines=iterator, close=lambda: None)


def _provider_payload(kind="openai"):
    return {
        "kind": kind,
        "label": "V3 测试 Provider",
        "base_url": OPENAI_BASE if kind == "openai" else OLLAMA_BASE,
        "model": "gpt-test" if kind == "openai" else "llama-test",
        "api_key": API_KEY if kind == "openai" else None,
        "params": {"temperature": 0.2, "max_tokens": 128, "timeout_seconds": 5},
    }


@pytest.fixture()
def tool_env():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    configure_sqlite(engine)
    create_v2_db(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    store = InMemorySecretStore()
    transport = ToolTransport()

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
            created = client.post("/api/v2/ai/providers", json=_provider_payload())
            assert created.status_code == 201, created.text
            provider = created.json()
            conv = client.post("/api/v2/ai/conversations", json={"provider_id": provider["id"], "title": "工具测试"})
            assert conv.status_code == 201, conv.text
            port = SqlAlchemyDataPort(factory())
            first = port.create_note(NoteCreate(title=NOTE_TITLE, content_text=SECRET_BODY))
            second = port.create_note(NoteCreate(title="晚间复盘", content_text="散步以后早点休息。"))
            tag = port.create_tag(TagCreate(name="测试", color="#44aa88"))
            yield {"client": client, "provider": provider, "conversation": conv.json(), "transport": transport,
                   "factory": factory, "store": store, "headers": headers, "engine": engine,
                   "note": first, "second": second, "tag": tag}
    finally:
        app.dependency_overrides.pop(get_v2_session, None)
        app.dependency_overrides.pop(get_ai_secret_store, None)
        app.dependency_overrides.pop(get_ai_transport, None)
        reset_for_tests()
        engine.dispose()


def _service(env, budget=None):
    port = SqlAlchemyDataPort(env["factory"]())
    providers = AIProviderService(port, secret_store=env["store"], transport=env["transport"], platform="desktop")
    return ChatService(port, providers, session_factory=env["factory"], platform="desktop", tool_budget=budget)


def _post(client, conversation_id, content, **extra):
    return client.post(f"/api/v2/ai/conversations/{conversation_id}/messages", json={"content": content, **extra})


def _openai_tool(*calls):
    return {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
        {"id": ident, "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}
        for ident, name, args in calls
    ]}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}}


def _openai_final(text="这是最终回答。"):
    return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13}}


def _ollama_tool(*calls):
    return {"message": {"role": "assistant", "content": "", "tool_calls": [
        {"type": "function", "function": {"index": index, "name": name, "arguments": args}}
        for index, (name, args) in enumerate(calls)
    ]}, "done": True, "done_reason": "stop", "prompt_eval_count": 5, "eval_count": 1}


def _ollama_tags():
    return {"models": [{"name": "llama-test", "model": "llama-test"}]}


def _ollama_final(text="本地模型最终回答。"):
    return {"message": {"role": "assistant", "content": text}, "done": True, "done_reason": "stop",
            "prompt_eval_count": 11, "eval_count": 6}


def _events(response_text):
    return [json.loads(line[6:]) for line in response_text.splitlines() if line.startswith("data: ")]


def _assistant(env):
    items = env["client"].get(f"/api/v2/ai/conversations/{env['conversation']['id']}/messages").json()["items"]
    return [item for item in items if item["role"] == "assistant"][-1]


def _tool_payload(call_message):
    return json.loads(call_message["content"])


# ---------- contracts ----------

def test_tool_grant_contract_is_closed_and_per_request():
    request = SendMessageRequest(content="查一下", allowed_tools=["search_notes", "list_tags"])
    assert request.allowed_tools == ["search_notes", "list_tags"]
    assert SendMessageRequest(content="普通聊天").allowed_tools == []
    regenerate = RegenerateRequest(message_id="msg-1", allowed_tools=["get_note"])
    assert regenerate.allowed_tools == ["get_note"]
    for bad in (["write_note"], ["search_notes", "search_notes"], ["delete_note"], ["search_notes", "search_notes", "get_note"]):
        with pytest.raises(ValidationError):
            SendMessageRequest(content="x", allowed_tools=bad)
        with pytest.raises(ValidationError):
            RegenerateRequest(message_id="msg-1", allowed_tools=bad)


def test_bad_or_duplicate_grant_is_rejected_before_provider_call(tool_env):
    env = tool_env
    for bad in (["search_notes", "search_notes"], ["write_note"], ["get_note", "list_tags", "search_notes", "search_notes"]):
        response = _post(env["client"], env["conversation"]["id"], "拒绝无效授权", allowed_tools=bad)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_request"
    assert env["transport"].calls == []
    assert env["transport"].stream_calls == []
    assert env["client"].get(f"/api/v2/ai/conversations/{env['conversation']['id']}/messages").json()["total"] == 0


# ---------- OpenAI-compatible protocol ----------

def test_openai_tool_roundtrip_persists_only_final_answer(tool_env):
    env = tool_env
    env["transport"].route(_openai_tool(("call-search-1", "search_notes", {"query": "晨间"})))
    env["transport"].route(_openai_final("你记录了晨间计划。"))
    before = SqlAlchemyDataPort(env["factory"]()).get_note(env["note"].id)
    response = _post(env["client"], env["conversation"]["id"], "帮我找晨间笔记", allowed_tools=["search_notes"])
    assert response.status_code == 200, response.text
    assert response.json()["assistant_message"]["content"] == "你记录了晨间计划。"
    assert response.json()["assistant_message"]["status"] == "complete"
    assert len(env["transport"].calls) == 2
    first, second = [call["json"] for call in env["transport"].calls]
    assert [tool["function"]["name"] for tool in first["tools"]] == ["search_notes"]
    assert first["stream"] is False and second["stream"] is False
    assert [m["role"] for m in second["messages"]] == ["system", "user", "assistant", "tool"]
    assistant_call = second["messages"][2]
    assert assistant_call["tool_calls"][0]["id"] == "call-search-1"
    assert json.loads(assistant_call["tool_calls"][0]["function"]["arguments"]) == {"query": "晨间"}
    tool_message = second["messages"][3]
    assert tool_message["tool_call_id"] == "call-search-1"
    payload = json.loads(tool_message["content"])
    assert payload["ok"] is True and payload["tool"] == "search_notes"
    assert payload["result"]["items"][0]["title"] == NOTE_TITLE
    assert _assistant(env)["content"] == "你记录了晨间计划。"
    after = SqlAlchemyDataPort(env["factory"]()).get_note(env["note"].id)
    assert after.updated_at == before.updated_at and after.revision == before.revision
    assert env["transport"].stream_calls == []


def test_openai_multiple_calls_and_multiple_rounds_keep_ids(tool_env):
    env = tool_env
    note_id = env["note"].id
    env["transport"].route(_openai_tool(
        ("call-list-1", "search_notes", {"query": "晨间"}),
        ("call-tags-1", "list_tags", {}),
    ))
    env["transport"].route(_openai_tool(("call-get-2", "get_note", {"note_id": note_id})))
    env["transport"].route(_openai_final("两轮工具完成。"))
    response = _post(env["client"], env["conversation"]["id"], "综合查询", allowed_tools=["search_notes", "get_note", "list_tags"])
    assert response.status_code == 200, response.text
    assert response.json()["assistant_message"]["content"] == "两轮工具完成。"
    assert len(env["transport"].calls) == 3
    second = env["transport"].calls[1]["json"]["messages"]
    assert second[-3]["role"] == "assistant" and second[-2]["role"] == "tool" and second[-1]["role"] == "tool"
    assert [m["tool_call_id"] for m in second[-2:]] == ["call-list-1", "call-tags-1"]
    assert _tool_payload(second[-1])["result"]["items"] == [{"id": env["tag"].id, "name": "测试", "color": "#44aa88"}]
    third = env["transport"].calls[2]["json"]["messages"]
    assert third[-2]["role"] == "assistant" and third[-2]["tool_calls"][0]["id"] == "call-get-2"
    assert third[-1]["role"] == "tool" and third[-1]["tool_call_id"] == "call-get-2"
    assert _tool_payload(third[-1])["result"]["title"] == NOTE_TITLE
    assert _assistant(env)["status"] == "complete"


def test_stream_tool_loop_emits_bounded_progress_and_persists_final(tool_env):
    env = tool_env
    env["transport"].route(_openai_tool(("call-s1", "search_notes", {"query": "晨间"})))
    env["transport"].route(_openai_final("最终答复已保存。"))
    response = _post(env["client"], env["conversation"]["id"], "流式工具查询", stream=True, allowed_tools=["search_notes"])
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response.text)
    assert [event["type"] for event in events] == ["start", "tool_start", "tool_result", "delta", "done"]
    started, result = events[1], events[2]
    assert started["tool"] == "search_notes" and "搜索" in started["label"]
    assert result["ok"] is True and result["summary"] == "找到 1 条笔记"
    assert started["message_id"] == result["message_id"] == events[0]["assistant_message"]["id"]
    assert SECRET_BODY not in response.text
    assert events[3]["text"] == "最终答复已保存。"
    assert events[4]["reply"]["assistant_message"]["status"] == "complete"
    assert _assistant(env)["content"] == "最终答复已保存。"


def test_stream_plain_answer_with_grant_exposes_tools_but_runs_none(tool_env):
    env = tool_env
    env["transport"].route(_openai_final("无需工具。"))
    response = _post(env["client"], env["conversation"]["id"], "直接回答", stream=True, allowed_tools=["list_tags"])
    assert response.status_code == 200, response.text
    events = _events(response.text)
    assert [event["type"] for event in events] == ["start", "delta", "done"]
    payload = env["transport"].calls[0]["json"]
    assert [tool["function"]["name"] for tool in payload["tools"]] == ["list_tags"]
    assert "tools" in payload


def test_no_grant_keeps_original_streaming_without_tool_definitions(tool_env):
    env = tool_env
    env["transport"].route_stream(_sse_lines(["普通", "流式回答"]))
    response = _post(env["client"], env["conversation"]["id"], "不授权工具", stream=True)
    assert response.status_code == 200, response.text
    assert [e["type"] for e in _events(response.text)] == ["start", "delta", "delta", "done"]
    assert env["transport"].calls == []
    payload = env["transport"].stream_calls[0]["json"]
    assert "tools" not in payload
    assert payload["stream"] is True


def test_regenerate_uses_that_requests_grant(tool_env):
    env = tool_env
    cid = env["conversation"]["id"]
    env["transport"].route_stream(_sse_lines(["旧回答"]))
    first = _post(env["client"], cid, "先普通回答")
    assert first.status_code == 200
    assistant_id = first.json()["assistant_message"]["id"]
    env["transport"].route(_openai_tool(("regen-tags-1", "list_tags", {})))
    env["transport"].route(_openai_final("重新生成的最终回答。"))
    response = env["client"].post(
        f"/api/v2/ai/conversations/{cid}/messages/{assistant_id}/regenerate",
        json={"message_id": assistant_id, "allowed_tools": ["list_tags"]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["assistant_message"]["id"] == assistant_id
    assert response.json()["assistant_message"]["content"] == "重新生成的最终回答。"
    assert [t["function"]["name"] for t in env["transport"].calls[0]["json"]["tools"]] == ["list_tags"]
    assert env["client"].get(f"/api/v2/ai/conversations/{cid}/messages").json()["total"] == 2


# ---------- Ollama native protocol ----------

def test_ollama_native_tool_calls_roundtrip(tool_env):
    env = tool_env
    client = env["client"]
    created = client.post("/api/v2/ai/providers", json=_provider_payload("ollama"))
    assert created.status_code == 201, created.text
    provider = created.json()
    conv = client.post("/api/v2/ai/conversations", json={"provider_id": provider["id"], "title": "Ollama 工具"})
    assert conv.status_code == 201, conv.text
    cid = conv.json()["id"]
    env["transport"].route(_ollama_tags())
    env["transport"].route(_ollama_tool(("search_notes", {"query": "晨间"}), ("list_tags", {})))
    env["transport"].route(_ollama_tags())
    env["transport"].route(_ollama_final())
    response = _post(client, cid, "本地查询", allowed_tools=["search_notes", "list_tags"])
    assert response.status_code == 200, response.text
    assert response.json()["assistant_message"]["content"] == "本地模型最终回答。"
    assert [call["url"] for call in env["transport"].calls] == [
        OLLAMA_BASE + "/api/tags", OLLAMA_BASE + "/api/chat", OLLAMA_BASE + "/api/tags", OLLAMA_BASE + "/api/chat",
    ]
    first_payload = env["transport"].calls[1]["json"]
    assert first_payload["stream"] is False and first_payload["model"] == "llama-test"
    assert [t["function"]["name"] for t in first_payload["tools"]] == ["search_notes", "list_tags"]
    second_payload = env["transport"].calls[3]["json"]
    assistant_call, tool_one, tool_two = second_payload["messages"][-3:]
    assert assistant_call["role"] == "assistant"
    historical_calls = assistant_call["tool_calls"]
    assert [call["type"] for call in historical_calls] == ["function", "function"]
    assert [call["function"]["index"] for call in historical_calls] == [0, 1]
    assert [call["function"]["name"] for call in historical_calls] == ["search_notes", "list_tags"]
    assert historical_calls[0]["function"]["arguments"] == {"query": "晨间"}
    assert historical_calls[1]["function"]["arguments"] == {}
    assert all("id" not in call for call in historical_calls)
    assert tool_one["role"] == "tool" and tool_one["tool_name"] == "search_notes"
    assert tool_two["role"] == "tool" and tool_two["tool_name"] == "list_tags"
    assert json.loads(tool_one["content"])["result"]["items"][0]["title"] == NOTE_TITLE
    assert response.json()["usage"]["prompt_tokens"] == 16
    assert response.json()["usage"]["total_tokens"] == 23
    assert env["transport"].stream_calls == []


def test_ollama_model_not_installed_is_safe_error(tool_env):
    env = tool_env
    client = env["client"]
    created = client.post("/api/v2/ai/providers", json=_provider_payload("ollama")).json()
    conv = client.post("/api/v2/ai/conversations", json={"provider_id": created["id"]}).json()
    env["transport"].route({"models": [{"name": "other"}]})
    response = _post(client, conv["id"], "查询", allowed_tools=["list_tags"])
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "model_not_found"
    assert len(env["transport"].calls) == 1


# ---------- error and malformed provider responses ----------

@pytest.mark.parametrize("bad_call", [
    {"type": "function", "function": {"name": "list_tags", "arguments": "{}"}},
    {"id": "dup", "type": "function", "function": {"name": "list_tags", "arguments": "{}"}},
    {"id": "x", "type": "function", "function": {"name": "list_tags", "arguments": "[1,2]"}},
    {"id": "x", "type": "function", "function": {"name": "list_tags", "arguments": "{bad json"}},
    {"id": "x", "type": "weird", "function": {"name": "list_tags", "arguments": "{}"}},
    {"id": "x", "type": "function", "function": {"name": "", "arguments": "{}"}},
    {"id": "x", "type": "function", "function": {"name": "list_tags", "arguments": '{"x":NaN}'}},
])
def test_malformed_openai_tool_call_is_rejected_without_execution(tool_env, monkeypatch, bad_call):
    env = tool_env
    called = []
    original = NoteToolService.execute
    def spy(self, name, arguments, *, allowed_tools):
        called.append(name)
        return original(self, name, arguments, allowed_tools=allowed_tools)
    monkeypatch.setattr(NoteToolService, "execute", spy)
    calls = [bad_call] if bad_call.get("id") == "dup" else [bad_call]
    if bad_call.get("id") == "dup":
        calls = [bad_call, {"id": "dup", "type": "function", "function": {"name": "list_tags", "arguments": "{}"}}]
    env["transport"].route({"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": calls}, "finish_reason": "tool_calls"}]})
    response = _post(env["client"], env["conversation"]["id"], "坏调用", allowed_tools=["list_tags"])
    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "invalid_tool_call"
    assert called == []
    persisted = _assistant(env)
    assert persisted["status"] == "error" and persisted["error_code"] == "invalid_tool_call"


@pytest.mark.parametrize("raw_calls,content,expected_code", [
    ("not-a-list", "", "invalid_tool_call"),
    ([42], "", "invalid_tool_call"),
    ([{"type": "other", "function": {"name": "list_tags", "arguments": {}}}], "", "invalid_tool_call"),
    ([{"type": "function"}], "", "invalid_tool_call"),
    ([{"type": "function", "function": {"name": "  ", "arguments": {}}}], "", "invalid_tool_call"),
    ([{"type": "function", "function": {"name": "list_tags"}}], "", "invalid_tool_call"),
    ([{"type": "function", "function": {"name": "list_tags", "arguments": "[1]"}}], "", "invalid_tool_call"),
    ([{"type": "function", "function": {"name": "list_tags", "arguments": "{bad json"}}], "", "invalid_tool_call"),
    ([{"type": "function", "function": {"name": "list_tags", "arguments": {"n": float("nan")}}}], "", "invalid_tool_call"),
    ([{"id": "dup", "type": "function", "function": {"name": "list_tags", "arguments": {}}},
      {"id": "dup", "type": "function", "function": {"name": "list_tags", "arguments": {}}}], "", "invalid_tool_call"),
    ([], "", "invalid_provider_response"),
    (None, "", "invalid_provider_response"),
    ([{"type": "function", "function": {"name": "list_tags", "arguments": {}}}], 123, "invalid_provider_response"),
])
def test_malformed_ollama_tool_response_is_rejected_without_execution(
    tool_env, monkeypatch, raw_calls, content, expected_code
):
    env = tool_env
    called = []
    original = NoteToolService.execute
    def spy(self, name, arguments, *, allowed_tools):
        called.append(name)
        return original(self, name, arguments, allowed_tools=allowed_tools)
    monkeypatch.setattr(NoteToolService, "execute", spy)
    client = env["client"]
    provider = client.post("/api/v2/ai/providers", json=_provider_payload("ollama")).json()
    conv = client.post("/api/v2/ai/conversations", json={"provider_id": provider["id"]}).json()
    env["conversation"] = conv
    env["transport"].route(_ollama_tags())
    env["transport"].route({"message": {"role": "assistant", "content": content, "tool_calls": raw_calls},
                             "done": True, "done_reason": "stop"})
    response = _post(client, conv["id"], "坏 Ollama 调用", allowed_tools=["list_tags"])
    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == expected_code
    assert called == []
    assert len(env["transport"].calls) == 2
    persisted = _assistant(env)
    assert persisted["status"] == "error" and persisted["error_code"] == expected_code


def _opaque_error_provider(env):
    client = env["client"]
    payload = _provider_payload()
    payload.update(label="不透明错误边界测试 Provider", model="gpt-error-test",
                   api_key="opaque-provider-sentinel-7c91f2aa")
    created = client.post("/api/v2/ai/providers", json=payload)
    assert created.status_code == 201, created.text
    conv = client.post("/api/v2/ai/conversations", json={"provider_id": created.json()["id"]})
    assert conv.status_code == 201, conv.text
    env["conversation"] = conv.json()
    return conv.json()["id"]


_UPSTREAM_SENTINELS = (
    "opaque-provider-sentinel-7c91f2aa", "Traceback", "sqlite_master",
    "/srv/internal/hephaestus.db", "password=unlabelled-upstream-secret",
)
_UPSTREAM_ERROR_BODY = (
    "upstream failure credential=opaque-provider-sentinel-7c91f2aa "
    "password=unlabelled-upstream-secret Traceback (most recent call last): "
    "SELECT sqlite_master FROM /srv/internal/hephaestus.db"
).encode()


@pytest.mark.parametrize("upstream_status,expected_code,expected_status", [
    (500, "provider_unavailable", 503),
    (400, "invalid_request", 422),
    (401, "auth_failed", 401),
])
def test_tool_http_error_never_forwards_untrusted_provider_body(
    tool_env, upstream_status, expected_code, expected_status
):
    env = tool_env
    cid = _opaque_error_provider(env)
    env["transport"].route(_UPSTREAM_ERROR_BODY, status=upstream_status)
    response = _post(env["client"], cid, "查询标签", allowed_tools=["list_tags"])
    assert response.status_code == expected_status, response.text
    assert response.json()["error"]["code"] == expected_code
    for sentinel in _UPSTREAM_SENTINELS:
        assert sentinel not in response.text
    details = response.json()["error"]["details"]
    assert set(details) == {"status", "endpoint"} and details["status"] == upstream_status
    assert details["endpoint"].endswith("/v1/chat/completions")
    assert _assistant(env)["status"] == "error" and _assistant(env)["content"] == ""
    assert len(env["transport"].calls) == 1


def test_tool_malformed_success_body_never_echoed(tool_env):
    env = tool_env
    cid = _opaque_error_provider(env)
    env["transport"].route(_UPSTREAM_ERROR_BODY)
    response = _post(env["client"], cid, "查询标签", allowed_tools=["list_tags"])
    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "invalid_provider_response"
    for sentinel in _UPSTREAM_SENTINELS:
        assert sentinel not in response.text
    assert response.json()["error"]["details"] == {"status": 200}
    assert _assistant(env)["status"] == "error" and _assistant(env)["content"] == ""


def test_stream_tool_error_never_forwards_untrusted_provider_body(tool_env):
    env = tool_env
    cid = _opaque_error_provider(env)
    env["transport"].route(_UPSTREAM_ERROR_BODY, status=500)
    response = _post(env["client"], cid, "流式查询标签", stream=True, allowed_tools=["list_tags"])
    assert response.status_code == 200, response.text
    events = _events(response.text)
    assert [event["type"] for event in events] == ["start", "error"]
    error = events[-1]["error"]
    assert error["code"] == "provider_unavailable"
    for sentinel in _UPSTREAM_SENTINELS:
        assert sentinel not in response.text
    assert set(error["details"]) == {"status", "endpoint"} and error["details"]["status"] == 500
    assert events[-1]["message"]["status"] == "error" and events[-1]["message"]["content"] == ""
    assert _assistant(env)["status"] == "error" and _assistant(env)["content"] == ""


def test_empty_tool_call_response_is_invalid(tool_env):
    env = tool_env
    env["transport"].route({"choices": [{"message": {"role": "assistant", "content": None}, "finish_reason": "stop"}]})
    response = _post(env["client"], env["conversation"]["id"], "空响应", allowed_tools=["list_tags"])
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "invalid_provider_response"
    assert _assistant(env)["status"] == "error"


def test_upstream_tool_unsupported_is_explicit_and_sanitized(tool_env):
    env = tool_env
    env["transport"].route({"error": {"message": "tools are not supported by this endpoint " + API_KEY}}, status=400)
    response = _post(env["client"], env["conversation"]["id"], "判定支持性", allowed_tools=["list_tags"])
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "tools_not_supported"
    assert "不支持工具调用" in error["message"]
    assert API_KEY not in response.text
    assert _assistant(env)["status"] == "error"
    assert _assistant(env)["error_code"] == "tools_not_supported"


@pytest.mark.parametrize("name,expected", [("search_notes", "tool_not_allowed"), ("delete_note", "tool_not_found")])
def test_ungranted_and_unknown_tool_names_never_reach_service(tool_env, monkeypatch, name, expected):
    env = tool_env
    executed = []
    original = NoteToolService.execute
    def spy(self, tool_name, arguments, *, allowed_tools):
        executed.append(tool_name)
        return original(self, tool_name, arguments, allowed_tools=allowed_tools)
    monkeypatch.setattr(NoteToolService, "execute", spy)
    env["transport"].route(_openai_tool(("bad-1", name, {"query": "晨间"})))
    env["transport"].route(_openai_final("已处理拒绝结果。"))
    response = _post(env["client"], env["conversation"]["id"], "越权尝试", allowed_tools=["list_tags"])
    assert response.status_code == 200, response.text
    assert response.json()["assistant_message"]["content"] == "已处理拒绝结果。"
    assert executed == []
    tool_msg = env["transport"].calls[1]["json"]["messages"][-1]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "bad-1"
    payload = _tool_payload(tool_msg)
    assert payload["ok"] is False and payload["error"]["code"] == expected
    assert payload.get("tool") == ("search_notes" if expected == "tool_not_allowed" else "unknown")


def test_invalid_arguments_return_safe_tool_error_to_model(tool_env, monkeypatch):
    env = tool_env
    executed = []
    original = NoteToolService.execute
    def spy(self, tool_name, arguments, *, allowed_tools):
        executed.append(tool_name)
        return original(self, tool_name, arguments, allowed_tools=allowed_tools)
    monkeypatch.setattr(NoteToolService, "execute", spy)
    env["transport"].route(_openai_tool(("invalid-1", "search_notes", {"limit": 0})))
    env["transport"].route(_openai_final("参数有误，我将重试。"))
    response = _post(env["client"], env["conversation"]["id"], "参数测试", allowed_tools=["search_notes"])
    assert response.status_code == 200, response.text
    assert executed == ["search_notes"]
    payload = _tool_payload(env["transport"].calls[1]["json"]["messages"][-1])
    assert payload["ok"] is False and payload["error"]["code"] == "invalid_arguments"
    assert _assistant(env)["status"] == "complete"


def test_duplicate_tool_call_uses_cache_guard_not_second_execution(tool_env, monkeypatch):
    env = tool_env
    executed = []
    original = NoteToolService.execute
    def spy(self, tool_name, arguments, *, allowed_tools):
        executed.append(tool_name)
        return original(self, tool_name, arguments, allowed_tools=allowed_tools)
    monkeypatch.setattr(NoteToolService, "execute", spy)
    call = {"query": "晨间", "limit": 5}
    env["transport"].route(_openai_tool(("first-1", "search_notes", call), ("dup-2", "search_notes", call)))
    env["transport"].route(_openai_final("已完成。"))
    response = _post(env["client"], env["conversation"]["id"], "重复调用", allowed_tools=["search_notes"])
    assert response.status_code == 200, response.text
    assert executed == ["search_notes"]
    messages = env["transport"].calls[1]["json"]["messages"]
    first = _tool_payload(messages[-2])
    duplicate = _tool_payload(messages[-1])
    assert first["ok"] is True
    assert duplicate["ok"] is False and duplicate["error"]["code"] == "duplicate_tool_call"
    assert messages[-1]["tool_call_id"] == "dup-2"


def test_unexpected_tool_exception_is_sanitized_and_loop_continues(tool_env, monkeypatch, caplog):
    env = tool_env
    def explode(self, name, arguments, *, allowed_tools):
        raise RuntimeError("SECRET_PATH_RM /private/hephaestus.db " + SECRET_BODY)
    monkeypatch.setattr(NoteToolService, "execute", explode)
    env["transport"].route(_openai_tool(("boom-1", "search_notes", {"query": "晨间"})))
    env["transport"].route(_openai_final("暂时无法读取。"))
    with caplog.at_level("WARNING"):
        response = _post(env["client"], env["conversation"]["id"], "异常测试", allowed_tools=["search_notes"])
    assert response.status_code == 200, response.text
    assert response.json()["assistant_message"]["content"] == "暂时无法读取。"
    tool_message = env["transport"].calls[1]["json"]["messages"][-1]["content"]
    assert "SECRET_PATH_RM" not in tool_message and SECRET_BODY not in tool_message
    payload = json.loads(tool_message)
    assert payload["error"]["code"] == "tool_execution_failed"
    assert payload["error"]["message"] == "工具执行失败，请稍后重试。"
    assert "SECRET_PATH_RM" not in caplog.text and SECRET_BODY not in caplog.text


# ---------- controller budgets and cancellation ----------

def test_round_limit_stops_before_extra_tool_execution(tool_env, monkeypatch):
    env = tool_env
    executed = []
    original = NoteToolService.execute
    def spy(self, tool_name, arguments, *, allowed_tools):
        executed.append(tool_name)
        return original(self, tool_name, arguments, allowed_tools=allowed_tools)
    monkeypatch.setattr(NoteToolService, "execute", spy)
    budget = ToolLoopBudget(max_rounds=2, max_calls_per_round=4, max_result_chars=16000, max_context_chars=64000, timeout_seconds=5)
    service = _service(env, budget)
    env["transport"].route(_openai_tool(("r1", "list_tags", {})))
    env["transport"].route(_openai_tool(("r2", "search_notes", {"query": "晨间"})))
    env["transport"].route(_openai_tool(("r3", "search_notes", {"query": "晚间"})))
    with pytest.raises(AIError) as caught:
        service.send_message(env["conversation"]["id"], SendMessageRequest(content="轮数", allowed_tools=["search_notes", "list_tags"]))
    assert caught.value.code == "tool_round_limit" and caught.value.status_code == 422
    assert executed == ["list_tags", "search_notes"]
    assert len(env["transport"].calls) == 3
    assistant = _assistant(env)
    assert assistant["status"] == "error" and assistant["error_code"] == "tool_round_limit"


def test_per_round_call_limit_rejects_whole_batch_before_execution(tool_env, monkeypatch):
    env = tool_env
    executed = []
    original = NoteToolService.execute
    def spy(self, tool_name, arguments, *, allowed_tools):
        executed.append(tool_name)
        return original(self, tool_name, arguments, allowed_tools=allowed_tools)
    monkeypatch.setattr(NoteToolService, "execute", spy)
    budget = ToolLoopBudget(max_rounds=4, max_calls_per_round=2, max_result_chars=16000, max_context_chars=64000, timeout_seconds=5)
    service = _service(env, budget)
    env["transport"].route(_openai_tool(("a", "list_tags", {}), ("b", "list_tags", {}), ("c", "search_notes", {"query": "x"})))
    with pytest.raises(AIError) as caught:
        service.send_message(env["conversation"]["id"], SendMessageRequest(content="批量", allowed_tools=["search_notes", "list_tags"]))
    assert caught.value.code == "tool_call_limit" and caught.value.status_code == 422
    assert executed == []
    assert len(env["transport"].calls) == 1
    assert _assistant(env)["error_code"] == "tool_call_limit"


def test_oversized_tool_result_is_replaced_not_truncated_or_leaked(tool_env):
    env = tool_env
    budget = ToolLoopBudget(max_rounds=4, max_calls_per_round=4, max_result_chars=120, max_context_chars=64000, timeout_seconds=5)
    service = _service(env, budget)
    env["transport"].route(_openai_tool(("big-1", "get_note", {"note_id": env["note"].id})))
    env["transport"].route(_openai_final("结果过大，未采用。"))
    reply = service.send_message(env["conversation"]["id"], SendMessageRequest(content="读取长文", allowed_tools=["get_note"]))
    assert reply.assistant_message.content == "结果过大，未采用。"
    tool_message = env["transport"].calls[1]["json"]["messages"][-1]["content"]
    assert SECRET_BODY not in tool_message
    payload = json.loads(tool_message)
    assert payload["ok"] is False and payload["error"]["code"] == "tool_result_too_large"


def test_context_budget_fails_before_calling_provider(tool_env):
    env = tool_env
    budget = ToolLoopBudget(max_rounds=4, max_calls_per_round=4, max_result_chars=16000, max_context_chars=1, timeout_seconds=5)
    service = _service(env, budget)
    with pytest.raises(AIError) as caught:
        service.send_message(env["conversation"]["id"], SendMessageRequest(content="上下文", allowed_tools=["list_tags"]))
    assert caught.value.code == "context_budget_exceeded" and caught.value.status_code == 422
    assert env["transport"].calls == []
    assert _assistant(env)["error_code"] == "context_budget_exceeded"


def test_total_loop_timeout_includes_final_provider_response(tool_env):
    env = tool_env
    budget = ToolLoopBudget(max_rounds=4, max_calls_per_round=4, max_result_chars=16000, max_context_chars=64000, timeout_seconds=0.02)
    service = _service(env, budget)
    def slow_final(_):
        time.sleep(0.08)
        return _openai_final("迟到的回答")
    env["transport"].route_function(slow_final)
    with pytest.raises(AIError) as caught:
        service.send_message(env["conversation"]["id"], SendMessageRequest(content="超时", allowed_tools=["list_tags"]))
    assert caught.value.code == "timeout" and caught.value.status_code == 504 and caught.value.retryable is True
    assert len(env["transport"].calls) == 1
    assistant = _assistant(env)
    assert assistant["status"] == "error" and assistant["content"] == "" and assistant["error_code"] == "timeout"


def test_stop_cancels_waiting_tool_loop_across_service_instances(tool_env):
    env = tool_env
    started = threading.Event()
    release = threading.Event()
    def blocking(_):
        started.set()
        assert release.wait(5)
        return _openai_tool(("late-1", "list_tags", {}))
    env["transport"].route_function(blocking)
    streaming = _service(env)
    stopper = _service(env)
    stream = streaming.stream_message(env["conversation"]["id"], SendMessageRequest(content="取消工具调用", stream=True, allowed_tools=["list_tags"]))
    events_text = []
    def consume():
        events_text.extend(stream)
    worker = threading.Thread(target=consume, daemon=True)
    worker.start()
    assert started.wait(3)
    stopped = stopper.stop(env["conversation"]["id"])
    release.set()
    worker.join(5)
    assert stopped.stopped is True
    assert '"type":"stopped"' in "".join(events_text)
    assert '"type":"tool_start"' not in "".join(events_text)
    assert '"type":"done"' not in "".join(events_text)
    assistant = _assistant(env)
    assert assistant["status"] == "stopped" and assistant["content"] == ""
    assert len(env["transport"].calls) == 1


@pytest.mark.parametrize("failure", ["timeout", "unexpected"])
@pytest.mark.parametrize("stream", [False, True], ids=["sync", "stream"])
def test_stop_wins_over_late_provider_failure_in_tool_generation(tool_env, stream, failure):
    env = tool_env
    started = threading.Event()
    release = threading.Event()
    def late_failure(_):
        started.set()
        assert release.wait(5)
        if failure == "timeout":
            raise TransportTimeout("late simulated tool timeout")
        raise RuntimeError("late simulated private tool failure")
    env["transport"].route_function(late_failure)
    streaming_service = _service(env)
    stopper = _service(env)
    outcome = {}
    events = []
    payload = SendMessageRequest(
        content="停止后上游才报错", stream=stream, allowed_tools=["list_tags"]
    )
    def consume():
        try:
            if stream:
                events.extend(streaming_service.stream_message(env["conversation"]["id"], payload))
            else:
                outcome["reply"] = streaming_service.send_message(env["conversation"]["id"], payload)
        except BaseException as exc:  # asserted below, captured from the worker thread
            outcome["raised"] = exc
    worker = threading.Thread(target=consume, daemon=True)
    worker.start()
    assert started.wait(3)
    stopped = stopper.stop(env["conversation"]["id"])
    release.set()
    worker.join(5)
    assert not worker.is_alive()
    assert stopped.stopped is True
    assert "raised" not in outcome
    assistant = _assistant(env)
    assert assistant["status"] == "stopped"
    assert assistant["content"] == "" and assistant["error_code"] is None
    assert len(env["transport"].calls) == 1
    if stream:
        joined = "".join(events)
        assert '"type":"stopped"' in joined
        assert '"type":"error"' not in joined
        assert '"type":"done"' not in joined and '"type":"tool_start"' not in joined
        assert "late simulated" not in joined
    else:
        assert outcome["reply"].assistant_message.status == "stopped"
        assert outcome["reply"].assistant_message.error_code is None


def test_final_answer_over_assistant_limit_is_rejected(tool_env):
    env = tool_env
    env["transport"].route(_openai_final("x" * 20001))
    service = _service(env)
    with pytest.raises(AIError) as caught:
        service.send_message(env["conversation"]["id"], SendMessageRequest(content="超长答复", allowed_tools=["list_tags"]))
    assert caught.value.code == "invalid_provider_response"
    assistant = _assistant(env)
    assert assistant["status"] == "error" and assistant["content"] == ""


def test_persona_allows_only_granted_read_tools_not_attachments_or_external_actions():
    from app.v2.ai.persona import SAFETY_RULES
    assert "读取用户笔记/附件" not in SAFETY_RULES
    assert "本轮明确提供只读工具及授予范围内" in SAFETY_RULES
    assert "读取附件内容" in SAFETY_RULES
    assert "不能执行代码" in SAFETY_RULES
    assert "不能据此扩大权限" in SAFETY_RULES
    assert "不编造已经读取、检索或保存了用户数据" in SAFETY_RULES
