"""V3.0 R-02/03/04 release checks: provider, validation and settings canaries.

Every key here is synthetic and deliberately inert. The provider transport is
an in-process fake; the SQLite schema lives in memory. No user data is read.
"""
from __future__ import annotations

import json
import logging
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.v2.ai.adapters import (
    OllamaAdapter,
    OpenAICompatibleAdapter,
    ProviderMessage,
    ResolvedProvider,
)
from app.v2.ai.api import get_ai_secret_store, get_ai_transport
from app.v2.ai.capability import (
    CAPABILITY_HEADER,
    configure_capability_token,
    current_token,
    reset_for_tests,
)
from app.v2.ai.chat import ChatService
from app.v2.ai.errors import AIError
from app.v2.ai.secrets import InMemorySecretStore
from app.v2.ai.service import AIProviderService
from app.v2.ai.transport import HttpResponse, HttpResponseStream
from app.v2.contracts import (
    AIChatMessage,
    AIProviderParams,
    SendMessageRequest,
    utc_now_iso,
)
from app.v2.dataport import SqlAlchemyDataPort
from app.v2.db import configure_sqlite, create_v2_db, get_v2_session
from app.v2.models import AppSettingV2

OPENAI_BASE = "http://127.0.0.1:8080/v1"
OLLAMA_BASE = "http://127.0.0.1:11434"
TOKEN = "v3-canary-test-capability-token-0123456789abcdef"
PROVIDER_CANARY = "sk-heph-r02-provider-never-real-0123456789"
SETTINGS_CANARY = "sk-heph-r04-settings-never-real-0123456789"
LEGACY_CANARY = "sk-heph-legacy-setting-never-real-0123456789"


def _response(payload: dict, status: int = 200) -> HttpResponse:
    return HttpResponse(status=status, headers={}, body=json.dumps(payload).encode())


def _stream_response(lines: list[bytes], status: int = 200) -> HttpResponseStream:
    return HttpResponseStream(status=status, headers={}, lines=iter(lines), close=lambda: None)


def _sse(events: list[dict]) -> list[bytes]:
    return [b"data: " + json.dumps(event).encode() + b"\n" for event in events] + [b"data: [DONE]\n"]


class FakeTransport:
    def __init__(self) -> None:
        self.request_calls: list[dict] = []
        self.stream_calls: list[dict] = []
        self.request_handler = lambda method, url, body: _response({"error": "not found"}, 404)
        self.stream_handler = lambda method, url, body: _stream_response([b'{"error":"not found"}'], 404)

    @staticmethod
    def _value(value):
        if isinstance(value, Exception):
            raise value
        return value

    def request(self, method, url, *, headers, json_body, timeout, max_bytes, resolved_ips=None):
        self.request_calls.append({"method": method, "url": url, "json": json_body, "headers": headers})
        return self._value(self.request_handler(method, url, json_body))

    def stream(self, method, url, *, headers, json_body, timeout, max_bytes, resolved_ips=None):
        self.stream_calls.append({"method": method, "url": url, "json": json_body, "headers": headers})
        return self._value(self.stream_handler(method, url, json_body))


@pytest.fixture()
def env():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    configure_sqlite(engine)
    create_v2_db(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    store = InMemorySecretStore()
    transport = FakeTransport()

    def override_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_v2_session] = override_session
    app.dependency_overrides[get_ai_secret_store] = lambda: store
    app.dependency_overrides[get_ai_transport] = lambda: transport
    configure_capability_token(TOKEN)
    headers = {CAPABILITY_HEADER: current_token()}
    try:
        with TestClient(app, headers=headers) as client:
            created = client.post("/api/v2/ai/providers", json={
                "kind": "openai", "label": "安全联调模拟端点", "base_url": OPENAI_BASE,
                "model": "gpt-test", "api_key": PROVIDER_CANARY,
                "params": {"temperature": 0.2, "max_tokens": 64, "timeout_seconds": 5},
            })
            assert created.status_code == 201, created.text
            provider = created.json()
            conversation = client.post("/api/v2/ai/conversations", json={
                "provider_id": provider["id"], "title": "虚构安全回归对话",
            })
            assert conversation.status_code == 201, conversation.text
            yield {"client": client, "provider": provider, "conversation": conversation.json(),
                   "transport": transport, "factory": factory, "engine": engine, "store": store}
    finally:
        app.dependency_overrides.pop(get_v2_session, None)
        app.dependency_overrides.pop(get_ai_secret_store, None)
        app.dependency_overrides.pop(get_ai_transport, None)
        reset_for_tests()
        engine.dispose()


def _db_text(engine) -> str:
    with engine.connect() as conn:
        tables = [row[0] for row in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'")]
        return "\n".join(repr(tuple(row)) for table in tables for row in conn.exec_driver_sql(f'SELECT * FROM "{table}"'))


def _assert_detached(exc: BaseException) -> None:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        assert PROVIDER_CANARY not in f"{type(current).__name__} {str(current)} {current.args!r}"
        if isinstance(current, AIError):
            assert PROVIDER_CANARY not in repr(current.details)
        current = current.__cause__ or current.__context__
    assert exc.__cause__ is None and exc.__context__ is None


def _service(env) -> ChatService:
    port = SqlAlchemyDataPort(env["factory"]())
    providers = AIProviderService(port, secret_store=env["store"], transport=env["transport"], platform="desktop")
    return ChatService(port, providers, session_factory=env["factory"], platform="desktop")


def _resolved(kind: str) -> ResolvedProvider:
    return ResolvedProvider(
        id="fake-provider", kind=kind, label="虚构 Provider", base_url=OPENAI_BASE if kind == "openai" else OLLAMA_BASE,
        model="gpt-test" if kind == "openai" else "ollama-test", params=AIProviderParams(), api_key=PROVIDER_CANARY,
    )


def _ollama_tags() -> HttpResponse:
    return _response({"models": [
        {"name": "ollama-test", "details": {"family": "llama", "quantization_level": "Q4"}},
        {"name": {"leak": PROVIDER_CANARY}, "owner": PROVIDER_CANARY, "modified_at": {"leak": PROVIDER_CANARY}},
    ]})


@pytest.mark.parametrize("method", ["chat", "chat_with_tools", "chat_stream"])
def test_openai_malformed_usage_is_safe_ai_error_without_exception_chain(method):
    transport = FakeTransport()
    adapter = OpenAICompatibleAdapter(transport)
    provider = _resolved("openai")
    if method == "chat_stream":
        transport.stream_handler = lambda m, u, b: _stream_response(_sse([
            {"choices": [{"delta": {"content": "部分"}, "finish_reason": None}]},
            {"choices": [{"delta": {}, "finish_reason": "stop"}],
             "usage": {"prompt_tokens": PROVIDER_CANARY, "completion_tokens": 1, "total_tokens": 2}},
        ]))
        with pytest.raises(AIError) as caught:
            list(adapter.chat_stream(provider, [AIChatMessage(role="user", content="测试")], None))
    elif method == "chat_with_tools":
        transport.request_handler = lambda m, u, b: _response({
            "choices": [{"message": {"content": None, "tool_calls": [{
                "id": "call-1", "type": "function", "function": {"name": "list_tags", "arguments": "{}"},
            }]}, "finish_reason": "tool_calls"}],
            "usage": {"prompt_tokens": PROVIDER_CANARY},
        })
        tools = [{"type": "function", "function": {"name": "list_tags", "description": "虚构测试", "parameters": {"type": "object"}}}]
        with pytest.raises(AIError) as caught:
            adapter.chat_with_tools(provider, [ProviderMessage(role="user", content="测试")], None, tools)
    else:
        transport.request_handler = lambda m, u, b: _response({
            "choices": [{"message": {"content": "回复"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": PROVIDER_CANARY, "completion_tokens": 1, "total_tokens": 2},
        })
        with pytest.raises(AIError) as caught:
            adapter.chat(provider, [AIChatMessage(role="user", content="测试")], None)
    assert caught.value.code == "invalid_provider_response"
    assert caught.value.status_code == 502
    _assert_detached(caught.value)


@pytest.mark.parametrize("method", ["chat", "chat_with_tools", "chat_stream"])
@pytest.mark.parametrize("bad_usage", [PROVIDER_CANARY, -1, True, {"leak": PROVIDER_CANARY}])
def test_ollama_malformed_usage_is_safe_ai_error_for_every_chat_mode(method, bad_usage):
    transport = FakeTransport()
    adapter = OllamaAdapter(transport)
    provider = _resolved("ollama")

    def answer(m, url, body):
        if url.endswith("/api/tags"):
            return _ollama_tags()
        return _response({"message": {"role": "assistant", "content": "回复"},
                          "prompt_eval_count": bad_usage, "eval_count": 2, "done_reason": "stop"})

    transport.request_handler = answer
    if method == "chat_stream":
        transport.stream_handler = lambda m, u, b: _stream_response([
            json.dumps({"message": {"content": "回复"}, "done": True,
                        "prompt_eval_count": bad_usage, "eval_count": 2, "done_reason": "stop"}).encode() + b"\n",
        ])
        with pytest.raises(AIError) as caught:
            list(adapter.chat_stream(provider, [AIChatMessage(role="user", content="测试")], None))
    elif method == "chat_with_tools":
        tools = [{"type": "function", "function": {"name": "list_tags", "description": "虚构测试", "parameters": {"type": "object"}}}]
        with pytest.raises(AIError) as caught:
            adapter.chat_with_tools(provider, [ProviderMessage(role="user", content="测试")], None, tools)
    else:
        with pytest.raises(AIError) as caught:
            adapter.chat(provider, [AIChatMessage(role="user", content="测试")], None)
    assert caught.value.code == "invalid_provider_response"
    _assert_detached(caught.value)


@pytest.mark.parametrize("method", ["chat", "chat_with_tools", "chat_stream"])
def test_provider_malformed_finish_and_content_parts_do_not_echo_payload(method):
    transport = FakeTransport()
    if method == "chat_stream":
        adapter = OpenAICompatibleAdapter(transport)
        provider = _resolved("openai")
        malformed_parts = [{"type": "text", "text": "安全的文本"}, {"type": "text", "text": {"leak": PROVIDER_CANARY}}]
        transport.stream_handler = lambda m, u, b: _stream_response(_sse([
            {"choices": [{"delta": {"content": malformed_parts}, "finish_reason": {"leak": PROVIDER_CANARY}}]},
        ]))
        deltas = list(adapter.chat_stream(provider, [AIChatMessage(role="user", content="测试")], None))
        assert PROVIDER_CANARY not in repr(deltas)
        assert "".join(delta.text for delta in deltas) == "安全的文本"
        assert deltas[-1].finish_reason is None
        return
    if method == "chat_with_tools":
        adapter = OllamaAdapter(transport)
        provider = _resolved("ollama")
        transport.request_handler = lambda m, u, b: _ollama_tags() if u.endswith("/api/tags") else _response({
            "message": {"role": "assistant", "content": "回复"}, "prompt_eval_count": 2, "eval_count": 1,
            "done_reason": {"leak": PROVIDER_CANARY},
        })
        tools = [{"type": "function", "function": {"name": "list_tags", "description": "虚构测试", "parameters": {"type": "object"}}}]
        outcome = adapter.chat_with_tools(provider, [ProviderMessage(role="user", content="测试")], None, tools)
        assert outcome.finish_reason is None and PROVIDER_CANARY not in repr(outcome)
        return
    adapter = OpenAICompatibleAdapter(transport)
    provider = _resolved("openai")
    malformed_parts = [{"type": "text", "text": "安全的文本"}, {"type": "text", "text": {"leak": PROVIDER_CANARY}}]
    transport.request_handler = lambda m, u, b: _response({
        "choices": [{"message": {"content": malformed_parts}, "finish_reason": {"leak": PROVIDER_CANARY}}],
    })
    outcome = adapter.chat(provider, [AIChatMessage(role="user", content="测试")], None)
    assert outcome.content == "安全的文本" and outcome.finish_reason is None
    assert PROVIDER_CANARY not in repr(outcome)


def test_malformed_model_listing_and_tool_arguments_do_not_leak_canary():
    transport = FakeTransport()
    adapter = OllamaAdapter(transport)
    transport.request_handler = lambda m, u, b: _ollama_tags()
    models = adapter.list_models(_resolved("ollama"))
    assert [model.id for model in models] == ["ollama-test"]
    assert PROVIDER_CANARY not in repr(models)

    openai = OpenAICompatibleAdapter(transport)
    transport.request_handler = lambda m, u, b: _response({"data": [{"id": {"leak": PROVIDER_CANARY}, "owned_by": {"leak": PROVIDER_CANARY}}]})
    listed = openai.list_models(_resolved("openai"))
    assert listed == []

    transport.request_handler = lambda m, u, b: _response({"choices": [{"message": {"content": None, "tool_calls": [{
        "id": "call-bad-json", "type": "function",
        "function": {"name": "list_tags", "arguments": '{"x":"' + PROVIDER_CANARY + '"'},
    }]}}]})
    tools = [{"type": "function", "function": {"name": "list_tags", "description": "虚构测试", "parameters": {"type": "object"}}}]
    with pytest.raises(AIError) as caught:
        openai.chat_with_tools(_resolved("openai"), [ProviderMessage(role="user", content="测试")], None, tools)
    _assert_detached(caught.value)


@pytest.mark.parametrize("mode", ["usage-sync", "usage-stream", "usage-tools", "unexpected-sync", "unexpected-stream", "unexpected-tools"])
def test_provider_canary_never_reaches_api_sse_logs_or_sqlite(env, caplog, mode):
    transport = env["transport"]
    if mode.startswith("usage"):
        payload = {"choices": [{"message": {"content": "正常回复"}, "finish_reason": "stop"}],
                   "usage": {"prompt_tokens": PROVIDER_CANARY}}
        if "tools" in mode:
            payload["choices"][0]["message"] = {"content": None, "tool_calls": [{
                "id": "call-tags", "type": "function", "function": {"name": "list_tags", "arguments": "{}"},
            }]}
        transport.request_handler = lambda m, u, b: _response(payload)
        transport.stream_handler = lambda m, u, b: _stream_response(_sse([
            {"choices": [{"delta": {"content": "部分"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": PROVIDER_CANARY}},
        ]))
    else:
        transport.request_handler = lambda m, u, b: (_ for _ in ()).throw(RuntimeError(PROVIDER_CANARY))
        transport.stream_handler = lambda m, u, b: (_ for _ in ()).throw(RuntimeError(PROVIDER_CANARY))
    streaming = mode.endswith("stream")
    tools = mode.endswith("tools")
    request = {"content": "只做虚构只读测试", "stream": streaming, "allowed_tools": ["list_tags"] if tools else []}
    with caplog.at_level(logging.DEBUG):
        response = env["client"].post(f"/api/v2/ai/conversations/{env['conversation']['id']}/messages", json=request)
    assert PROVIDER_CANARY not in response.text
    assert PROVIDER_CANARY not in caplog.text
    assert PROVIDER_CANARY not in _db_text(env["engine"])
    if streaming:
        assert response.status_code == 200
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        assert any(event["type"] == "error" for event in events)
    else:
        assert response.status_code == (502 if mode.startswith("usage") else 503)
        assert response.json()["error"]["code"] == ("invalid_provider_response" if mode.startswith("usage") else "provider_unavailable")


@pytest.mark.parametrize("with_tools", [False, True])
def test_direct_service_unexpected_exception_is_detached_and_not_logged(env, caplog, with_tools):
    transport = env["transport"]
    transport.request_handler = lambda m, u, b: (_ for _ in ()).throw(RuntimeError(PROVIDER_CANARY))
    transport.stream_handler = lambda m, u, b: (_ for _ in ()).throw(RuntimeError(PROVIDER_CANARY))
    service = _service(env)
    request = SendMessageRequest(content="虚构异常测试", allowed_tools=["list_tags"] if with_tools else [])
    with caplog.at_level(logging.DEBUG), pytest.raises(AIError) as caught:
        service.send_message(env["conversation"]["id"], request)
    error = caught.value
    assert error.code == "provider_unavailable"
    assert error.details == {"reason": "RuntimeError"}
    _assert_detached(error)
    assert PROVIDER_CANARY not in caplog.text
    assert PROVIDER_CANARY not in _db_text(env["engine"])


@pytest.mark.parametrize("request_kwargs,expected_type,expected_last", [
    ({"json": {"api_key": PROVIDER_CANARY, "clear_api_key": True}}, "value_error", "body"),
    ({"content": json.dumps(PROVIDER_CANARY), "headers": {"content-type": "application/json"}}, "model_attributes_type", "body"),
    ({"content": json.dumps({"x-api-key": PROVIDER_CANARY}), "headers": {"content-type": "text/plain"}}, "model_attributes_type", "body"),
    ({"json": {"openai_api_key": PROVIDER_CANARY}}, "extra_forbidden", "openai_api_key"),
])
def test_validation_errors_return_only_allowed_diagnostics(env, caplog, request_kwargs, expected_type, expected_last):
    url = f"/api/v2/ai/providers/{env['provider']['id']}" if "json" in request_kwargs else "/api/v2/ai/providers"
    method = "patch" if "json" in request_kwargs else "post"
    with caplog.at_level(logging.DEBUG):
        response = getattr(env["client"], method)(url, **request_kwargs)
    assert response.status_code == 422
    assert PROVIDER_CANARY not in response.text and PROVIDER_CANARY not in caplog.text
    errors = response.json()["error"]["details"]["errors"]
    assert errors
    for item in errors:
        assert set(item) == {"loc", "type", "msg"}
        assert isinstance(item["loc"], list) and all(isinstance(part, (str, int)) for part in item["loc"])
    if expected_type:
        assert errors[0]["type"] == expected_type
    if expected_last:
        assert errors[0]["loc"][-1] == expected_last
    assert PROVIDER_CANARY not in _db_text(env["engine"])


def test_known_field_validation_keeps_location_and_static_reason(env):
    response = env["client"].post("/api/v2/ai/providers", json={
        "kind": PROVIDER_CANARY, "label": "虚构", "base_url": OPENAI_BASE, "model": "gpt-test",
    })
    assert response.status_code == 422
    assert PROVIDER_CANARY not in response.text
    error = response.json()["error"]["details"]["errors"][0]
    assert set(error) == {"loc", "type", "msg"}
    assert error["loc"][-1] == "kind" and error["type"] == "literal_error"
    assert isinstance(error["msg"], str) and "Input should be" in error["msg"]


@pytest.mark.parametrize("payload", [
    {"api_key": SETTINGS_CANARY}, {"apiKey": SETTINGS_CANARY}, {"openai_api_key": SETTINGS_CANARY},
    {"x-api-key": SETTINGS_CANARY}, {"provider": {"api_key": SETTINGS_CANARY}},
    {"provider_credentials": [{"access_token": SETTINGS_CANARY}]},
    {"custom_badge": SETTINGS_CANARY},
])
def test_settings_patch_rejects_sensitive_keys_and_values_without_storage(env, caplog, payload):
    with caplog.at_level(logging.DEBUG):
        response = env["client"].patch("/api/v2/settings", json=payload)
    assert response.status_code == 422
    assert SETTINGS_CANARY not in response.text and SETTINGS_CANARY not in caplog.text
    assert SETTINGS_CANARY not in _db_text(env["engine"])


def test_ordinary_settings_still_round_trip_with_safe_forward_compatible_extra(env):
    original = env["client"].get("/api/v2/settings")
    assert original.status_code == 200
    assert not any(key in original.json() for key in ("api_key", "apiKey", "token"))
    patch = env["client"].patch("/api/v2/settings", json={
        "theme": "dark", "locale": "en", "assistant_name": "虚构助手",
        "future_display": {"compact": True},
    })
    assert patch.status_code == 200, patch.text
    body = patch.json()
    assert body["theme"] == "dark" and body["locale"] == "en" and body["assistant_name"] == "虚构助手"
    assert body["future_display"] == {"compact": True}
    assert env["client"].get("/api/v2/settings").json()["future_display"] == {"compact": True}


def test_legacy_sensitive_setting_rows_are_hidden_without_deleting_rows(env):
    with env["factory"]() as session:
        for key, value in {
            "api_key": LEGACY_CANARY,
            "provider_profile": {"nested": {"access_token": LEGACY_CANARY}},
            "custom_badge": "safe-extra",
        }.items():
            session.add(AppSettingV2(key=key, value_json=json.dumps(value), updated_at=utc_now_iso()))
        session.commit()
    response = env["client"].get("/api/v2/settings")
    assert response.status_code == 200, response.text
    assert LEGACY_CANARY not in response.text
    assert response.json()["custom_badge"] == "safe-extra"
    assert "api_key" not in response.json() and "provider_profile" not in response.json()
    with env["factory"]() as session:
        # No implicit migration or destructive cleanup: a later approved
        # remediation can address rows left by older builds.
        assert session.get(AppSettingV2, "api_key") is not None
