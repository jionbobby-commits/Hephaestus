"""Provider adapters.

Only this module knows provider URLs/payload shapes. The service layer passes a
ResolvedProvider and a transport; adapters never read the database or secret
store, and they never include request headers in errors.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from app.v2.ai.errors import AIError
from app.v2.ai.security import OPENAI_COMPATIBLE_KINDS, safe_endpoint
from app.v2.ai.transport import (
    HttpResponse,
    HttpResponseStream,
    HttpTransport,
    ResponseTooLarge,
    TransportConnectionError,
    TransportTimeout,
)
from app.v2.contracts import AIChatMessage, AIChatUsage, AIModelInfo, AIProviderParams

DEFAULT_MAX_BYTES = 2_000_000


@dataclass
class ResolvedProvider:
    id: str
    kind: str
    label: str
    base_url: str
    model: str
    params: AIProviderParams
    api_key: str | None = field(default=None, repr=False)
    # Exact addresses resolved during validation; the transport pins to these.
    resolved_ips: tuple[str, ...] = ()


@dataclass
class ChatOutcome:
    content: str
    finish_reason: str | None = None
    usage: AIChatUsage | None = None


@dataclass
class StreamDelta:
    """One incremental model fragment. Empty text may carry finish/usage only."""

    text: str = ""
    finish_reason: str | None = None
    usage: AIChatUsage | None = None
    done: bool = False


@dataclass(frozen=True)
class ProviderToolCall:
    """A validated, provider-native tool request (arguments are already a mapping)."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ProviderMessage:
    """Canonical tool-aware turn history, rendered differently by each adapter."""

    role: str
    content: str = ""
    tool_calls: tuple[ProviderToolCall, ...] = ()
    tool_call_id: str | None = None
    tool_name: str | None = None


@dataclass
class ToolChatOutcome:
    content: str
    tool_calls: tuple[ProviderToolCall, ...] = ()
    finish_reason: str | None = None
    usage: AIChatUsage | None = None


def _reject_json_constant(value: str):
    raise ValueError(f"non-finite JSON constant: {value}")


def _tool_arguments_object(raw: Any, *, provider: ResolvedProvider) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw, parse_constant=_reject_json_constant)
        except (TypeError, ValueError) as exc:
            raise AIError(
                "invalid_tool_call",
                "模型返回的工具参数不是有效的 JSON 对象",
                status_code=502,
                provider_id=provider.id,
            ) from exc
    if not isinstance(raw, dict):
        raise AIError(
            "invalid_tool_call",
            "模型返回的工具参数必须是 JSON 对象",
            status_code=502,
            provider_id=provider.id,
        )
    # Reject values that cannot be represented as strict JSON (e.g. NaN).
    try:
        json.dumps(raw, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise AIError(
            "invalid_tool_call",
            "模型返回的工具参数包含无效数值",
            status_code=502,
            provider_id=provider.id,
        ) from exc
    return raw



class _AdapterBase:
    def __init__(self, transport: HttpTransport, *, max_bytes: int = DEFAULT_MAX_BYTES) -> None:
        self.transport = transport
        self.max_bytes = max_bytes

    def _request_json(
        self,
        provider: ResolvedProvider,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            response = self.transport.request(
                method,
                url,
                headers=headers,
                json_body=payload,
                timeout=float(provider.params.timeout_seconds),
                max_bytes=self.max_bytes,
                resolved_ips=provider.resolved_ips or None,
            )
        except TransportTimeout as exc:
            raise AIError(
                "timeout",
                f"{provider.label} 请求超时（{provider.params.timeout_seconds:g} 秒）",
                status_code=504,
                provider_id=provider.id,
                retryable=True,
                details={"reason": type(exc).__name__},
            ) from exc
        except ResponseTooLarge as exc:
            raise AIError(
                "response_too_large",
                "模型服务返回内容过大，已中止",
                status_code=502,
                provider_id=provider.id,
                details={"limit_bytes": self.max_bytes},
            ) from exc
        except TransportConnectionError as exc:
            hint = "请确认 Ollama 已启动" if provider.kind == "ollama" else "请检查网络和 Base URL"
            raise AIError(
                "provider_unavailable",
                f"无法连接 {provider.label}：{hint}",
                status_code=503,
                provider_id=provider.id,
                retryable=True,
                details={"reason": type(exc).__name__},
            ) from exc
        except OSError as exc:
            raise AIError(
                "provider_unavailable",
                f"无法连接 {provider.label}",
                status_code=503,
                provider_id=provider.id,
                retryable=True,
                details={"reason": type(exc).__name__},
            ) from exc
        if not 200 <= response.status < 300:
            raise self._http_error(provider, response, url)
        return self._decode(provider, response)

    def _open_stream(
        self,
        provider: ResolvedProvider,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, Any],
    ) -> HttpResponseStream:
        try:
            response = self.transport.stream(
                method,
                url,
                headers=headers,
                json_body=payload,
                timeout=float(provider.params.timeout_seconds),
                max_bytes=self.max_bytes,
                resolved_ips=provider.resolved_ips or None,
            )
        except TransportTimeout as exc:
            raise self._transport_error(provider, exc) from exc
        except ResponseTooLarge as exc:
            raise self._transport_error(provider, exc) from exc
        except (TransportConnectionError, OSError) as exc:
            raise self._transport_error(provider, exc) from exc
        if not 200 <= response.status < 300:
            try:
                body = b"".join(response.lines)
            finally:
                response.close()
            raise self._http_error(
                provider,
                HttpResponse(status=response.status, headers=response.headers, body=body),
                url,
            )
        return response

    @staticmethod
    def _transport_error(provider: ResolvedProvider, exc: Exception) -> AIError:
        if isinstance(exc, TransportTimeout):
            return AIError(
                "timeout",
                f"{provider.label} 请求超时（{provider.params.timeout_seconds:g} 秒）",
                status_code=504,
                provider_id=provider.id,
                retryable=True,
                details={"reason": type(exc).__name__},
            )
        if isinstance(exc, ResponseTooLarge):
            return AIError(
                "response_too_large",
                "模型服务返回内容过大，已中止",
                status_code=502,
                provider_id=provider.id,
                details={"limit_bytes": DEFAULT_MAX_BYTES},
            )
        hint = "请确认 Ollama 已启动" if provider.kind == "ollama" else "请检查网络和 Base URL"
        return AIError(
            "provider_unavailable",
            f"无法连接 {provider.label}：{hint}",
            status_code=503,
            provider_id=provider.id,
            retryable=True,
            details={"reason": type(exc).__name__},
        )

    def _iter_stream(self, provider: ResolvedProvider, response: HttpResponseStream):
        try:
            for line in response:
                yield line
        except TransportTimeout as exc:
            raise self._transport_error(provider, exc) from exc
        except ResponseTooLarge as exc:
            raise self._transport_error(provider, exc) from exc
        except (TransportConnectionError, OSError) as exc:
            raise self._transport_error(provider, exc) from exc
        finally:
            response.close()

    def _decode(self, provider: ResolvedProvider, response: HttpResponse) -> dict[str, Any]:
        raw = response.body.decode("utf-8", errors="replace")
        try:
            data = json.loads(raw) if raw.strip() else {}
        except ValueError as exc:
            raise AIError(
                "invalid_provider_response",
                f"{provider.label} 返回了无法解析的响应",
                status_code=502,
                provider_id=provider.id,
                # Upstream bodies are untrusted transport diagnostics.  Even a
                # redacted excerpt can retain opaque credentials or local paths.
                details={"status": response.status},
            ) from exc
        if not isinstance(data, dict):
            raise AIError(
                "invalid_provider_response",
                f"{provider.label} 返回结构不符合预期",
                status_code=502,
                provider_id=provider.id,
                details={"status": response.status},
            )
        return data

    def _http_error(self, provider: ResolvedProvider, response: HttpResponse, url: str) -> AIError:
        body = response.body.decode("utf-8", errors="replace")
        lowered = body.lower()
        # Keep only stable, locally generated diagnostics.  Never echo an
        # upstream error body: regex redaction is not a trustworthy boundary.
        details = {"status": response.status, "endpoint": safe_endpoint(url)}
        if response.status in (401, 403):
            return AIError("auth_failed", f"{provider.label} 鉴权失败，请检查 API Key", status_code=401, provider_id=provider.id, details=details)
        if response.status == 404 and "model" in lowered and ("not found" in lowered or "does not exist" in lowered or "unknown" in lowered):
            return AIError("model_not_found", f"模型 {provider.model} 不存在或未安装", status_code=404, provider_id=provider.id, details=details)
        if response.status == 404:
            return AIError("invalid_base_url", f"{provider.label} 的接口地址不正确", status_code=404, provider_id=provider.id, details=details)
        if response.status == 429:
            return AIError("rate_limited", f"{provider.label} 请求过于频繁，请稍后再试", status_code=429, provider_id=provider.id, retryable=True, details=details)
        if response.status in (400, 422):
            tool_error_markers = (
                "does not support tools", "doesn't support tools", "does not support tool",
                "doesn't support tool", "tools are not supported", "tool calls are not supported",
                "tool calling is not supported", "function calling is not supported",
                "tool use is not supported", "tools is not supported", "tool_choice",
                "tool choice", "function calling", "tool calling",
            )
            if any(marker in lowered for marker in tool_error_markers) and (
                "not support" in lowered or "unsupported" in lowered
                or "not available" in lowered or "not enabled" in lowered
            ):
                return AIError(
                    "tools_not_supported",
                    f"{provider.label} 当前模型或接口不支持工具调用；请更换支持工具调用的模型，或关闭只读工具后重试",
                    status_code=422,
                    provider_id=provider.id,
                    details={"status": response.status, "endpoint": safe_endpoint(url)},
                )
            return AIError("invalid_request", f"{provider.label} 拒绝了请求参数", status_code=422, provider_id=provider.id, details=details)
        if response.status >= 500:
            return AIError("provider_unavailable", f"{provider.label} 服务暂时不可用", status_code=503, provider_id=provider.id, retryable=True, details=details)
        return AIError("provider_http_error", f"{provider.label} 返回错误（HTTP {response.status}）", status_code=502, provider_id=provider.id, details=details)

    def list_models(self, provider: ResolvedProvider) -> list[AIModelInfo]:
        raise NotImplementedError

    def chat(
        self,
        provider: ResolvedProvider,
        messages: list[AIChatMessage],
        system_prompt: str | None,
    ) -> ChatOutcome:
        raise NotImplementedError

    def chat_stream(
        self,
        provider: ResolvedProvider,
        messages: list[AIChatMessage],
        system_prompt: str | None,
        cancel_event=None,
    ):
        raise NotImplementedError

    def chat_with_tools(
        self,
        provider: ResolvedProvider,
        messages: list[ProviderMessage],
        system_prompt: str | None,
        tools: list[dict[str, Any]],
    ) -> ToolChatOutcome:
        raise NotImplementedError


class OpenAICompatibleAdapter(_AdapterBase):
    """Standard /v1/models and /v1/chat/completions, not vendor-specific."""

    def _root(self, provider: ResolvedProvider) -> str:
        base = provider.base_url.rstrip("/")
        for suffix in ("/chat/completions", "/models"):
            if base.endswith(suffix):
                base = base[: -len(suffix)]
        return base.rstrip("/")

    def _headers(self, provider: ResolvedProvider) -> dict[str, str]:
        if not provider.api_key:
            raise AIError("missing_api_key", "尚未配置 API Key", status_code=400, provider_id=provider.id)
        return {
            "Authorization": f"Bearer {provider.api_key}",
            "Accept": "application/json",
            "User-Agent": "Hephaestus/2.0",
        }

    def _models_url(self, provider: ResolvedProvider) -> str:
        return f"{self._root(provider)}/models"

    def _chat_url(self, provider: ResolvedProvider) -> str:
        return f"{self._root(provider)}/chat/completions"

    def list_models(self, provider: ResolvedProvider) -> list[AIModelInfo]:
        data = self._request_json(provider, "GET", self._models_url(provider), headers=self._headers(provider))
        items = data.get("data")
        if not isinstance(items, list):
            raise AIError("invalid_provider_response", "模型列表缺少 data 字段", status_code=502, provider_id=provider.id)
        models: list[AIModelInfo] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            model_id = str(item.get("id") or "").strip()
            if not model_id:
                continue
            details: dict[str, str] = {}
            if item.get("owned_by"):
                details["owned_by"] = str(item["owned_by"])
            models.append(AIModelInfo(id=model_id, name=model_id, details=details))
        return models

    def chat(
        self,
        provider: ResolvedProvider,
        messages: list[AIChatMessage],
        system_prompt: str | None,
    ) -> ChatOutcome:
        outgoing: list[dict[str, str]] = []
        if system_prompt:
            outgoing.append({"role": "system", "content": system_prompt})
        outgoing.extend({"role": message.role, "content": message.content} for message in messages)
        payload = {
            "model": provider.model,
            "messages": outgoing,
            "temperature": provider.params.temperature,
            "max_tokens": provider.params.max_tokens,
            "top_p": provider.params.top_p,
            "stream": False,
        }
        data = self._request_json(provider, "POST", self._chat_url(provider), headers=self._headers(provider), payload=payload)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise AIError("invalid_provider_response", "模型响应缺少 choices", status_code=502, provider_id=provider.id)
        message = choices[0].get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
        if not isinstance(content, str) or not content.strip():
            raise AIError("invalid_provider_response", "模型返回了空内容", status_code=502, provider_id=provider.id)
        usage_data = data.get("usage")
        usage = None
        if isinstance(usage_data, dict):
            usage = AIChatUsage(
                prompt_tokens=usage_data.get("prompt_tokens"),
                completion_tokens=usage_data.get("completion_tokens"),
                total_tokens=usage_data.get("total_tokens"),
            )
        return ChatOutcome(content=content, finish_reason=choices[0].get("finish_reason"), usage=usage)

    def _tool_messages(
        self, messages: list[ProviderMessage], system_prompt: str | None
    ) -> list[dict[str, Any]]:
        outgoing: list[dict[str, Any]] = []
        if system_prompt:
            outgoing.append({"role": "system", "content": system_prompt})
        for message in messages:
            if message.role == "assistant" and message.tool_calls:
                outgoing.append({
                    "role": "assistant",
                    "content": message.content or None,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(
                                    call.arguments, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False,
                                ),
                            },
                        }
                        for call in message.tool_calls
                    ],
                })
            elif message.role == "tool":
                if not message.tool_call_id:
                    raise ValueError("tool history is missing a tool_call_id")
                outgoing.append({
                    "role": "tool",
                    "tool_call_id": message.tool_call_id,
                    "content": message.content,
                })
            else:
                outgoing.append({"role": message.role, "content": message.content})
        return outgoing

    def chat_with_tools(
        self,
        provider: ResolvedProvider,
        messages: list[ProviderMessage],
        system_prompt: str | None,
        tools: list[dict[str, Any]],
    ) -> ToolChatOutcome:
        """One standard OpenAI-compatible tool-aware completion, without streaming."""
        if not tools:
            raise ValueError("chat_with_tools requires at least one explicit tool definition")
        payload: dict[str, Any] = {
            "model": provider.model,
            "messages": self._tool_messages(messages, system_prompt),
            "temperature": provider.params.temperature,
            "max_tokens": provider.params.max_tokens,
            "top_p": provider.params.top_p,
            "tools": tools,
            "stream": False,
        }
        data = self._request_json(provider, "POST", self._chat_url(provider), headers=self._headers(provider), payload=payload)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise AIError("invalid_provider_response", "模型响应缺少 choices", status_code=502, provider_id=provider.id)
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise AIError("invalid_provider_response", "模型响应缺少 message", status_code=502, provider_id=provider.id)
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
        if content is None:
            content = ""
        if not isinstance(content, str):
            raise AIError("invalid_provider_response", "模型返回了无法识别的回答内容", status_code=502, provider_id=provider.id)
        raw_calls = message.get("tool_calls")
        calls: list[ProviderToolCall] = []
        if raw_calls is not None:
            if not isinstance(raw_calls, list):
                raise AIError("invalid_tool_call", "模型返回的工具调用列表格式不正确", status_code=502, provider_id=provider.id)
            seen_ids: set[str] = set()
            for index, raw in enumerate(raw_calls):
                if not isinstance(raw, dict):
                    raise AIError("invalid_tool_call", "模型返回了不完整的工具调用", status_code=502, provider_id=provider.id)
                call_type = raw.get("type", "function")
                if call_type != "function":
                    raise AIError("invalid_tool_call", "模型返回了不支持的工具调用类型", status_code=502, provider_id=provider.id)
                call_id = raw.get("id")
                function = raw.get("function")
                if not isinstance(call_id, str) or not call_id.strip() or not isinstance(function, dict):
                    raise AIError("invalid_tool_call", "模型返回的工具调用缺少标识或函数名", status_code=502, provider_id=provider.id)
                call_id = call_id.strip()
                if call_id in seen_ids:
                    raise AIError("invalid_tool_call", "模型返回了重复的工具调用标识", status_code=502, provider_id=provider.id)
                seen_ids.add(call_id)
                name = function.get("name")
                if not isinstance(name, str) or not name.strip():
                    raise AIError("invalid_tool_call", "模型返回的工具调用缺少函数名", status_code=502, provider_id=provider.id)
                arguments = _tool_arguments_object(function.get("arguments"), provider=provider)
                calls.append(ProviderToolCall(id=call_id, name=name.strip(), arguments=arguments))
        if raw_calls and not calls:
            raise AIError("invalid_tool_call", "模型返回了空的工具调用列表", status_code=502, provider_id=provider.id)
        if not calls and not content.strip():
            raise AIError("invalid_provider_response", "模型返回了空内容", status_code=502, provider_id=provider.id)
        usage_data = data.get("usage")
        usage = None
        if isinstance(usage_data, dict):
            usage = AIChatUsage(
                prompt_tokens=usage_data.get("prompt_tokens"),
                completion_tokens=usage_data.get("completion_tokens"),
                total_tokens=usage_data.get("total_tokens"),
            )
        return ToolChatOutcome(
            content=content, tool_calls=tuple(calls),
            finish_reason=choices[0].get("finish_reason"), usage=usage,
        )

    def chat_stream(
        self,
        provider: ResolvedProvider,
        messages: list[AIChatMessage],
        system_prompt: str | None,
        cancel_event=None,
    ):
        outgoing: list[dict[str, str]] = []
        if system_prompt:
            outgoing.append({"role": "system", "content": system_prompt})
        outgoing.extend({"role": message.role, "content": message.content} for message in messages)
        payload = {
            "model": provider.model,
            "messages": outgoing,
            "temperature": provider.params.temperature,
            "max_tokens": provider.params.max_tokens,
            "top_p": provider.params.top_p,
            "stream": True,
        }
        headers = {**self._headers(provider), "Accept": "text/event-stream"}
        response = self._open_stream(provider, "POST", self._chat_url(provider), headers=headers, payload=payload)
        usage: AIChatUsage | None = None
        finish_reason: str | None = None
        received = False
        try:
            for raw in self._iter_stream(provider, response):
                if cancel_event is not None and cancel_event.is_set():
                    return
                line = raw.decode("utf-8", errors="replace").strip()
                if not line or line.startswith(":"):
                    continue
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                raw_usage = event.get("usage")
                if isinstance(raw_usage, dict):
                    usage = AIChatUsage(
                        prompt_tokens=raw_usage.get("prompt_tokens"),
                        completion_tokens=raw_usage.get("completion_tokens"),
                        total_tokens=raw_usage.get("total_tokens"),
                    )
                choices = event.get("choices")
                if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                    continue
                choice = choices[0]
                delta = choice.get("delta")
                text = delta.get("content") if isinstance(delta, dict) else None
                if isinstance(text, list):
                    text = "".join(str(part.get("text", "")) for part in text if isinstance(part, dict))
                if isinstance(text, str) and text:
                    received = True
                    yield StreamDelta(text=text)
                if choice.get("finish_reason"):
                    finish_reason = str(choice["finish_reason"])
        finally:
            response.close()
        if not received:
            raise AIError("invalid_provider_response", "模型返回了空内容", status_code=502, provider_id=provider.id)
        yield StreamDelta(finish_reason=finish_reason, usage=usage, done=True)


class OllamaAdapter(_AdapterBase):
    """Local Ollama: /api/tags and /api/chat, desktop/web only."""

    def _root(self, provider: ResolvedProvider) -> str:
        base = provider.base_url.rstrip("/")
        for suffix in ("/api/tags", "/api/chat", "/api"):
            if base.endswith(suffix):
                base = base[: -len(suffix)]
        return base.rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {"Accept": "application/json", "User-Agent": "Hephaestus/2.0"}

    def list_models(self, provider: ResolvedProvider) -> list[AIModelInfo]:
        data = self._request_json(provider, "GET", f"{self._root(provider)}/api/tags", headers=self._headers())
        items = data.get("models")
        if not isinstance(items, list):
            raise AIError("invalid_provider_response", "Ollama 模型列表缺少 models 字段", status_code=502, provider_id=provider.id)
        models: list[AIModelInfo] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("model") or "").strip()
            if not name:
                continue
            size = item.get("size")
            details: dict[str, str] = {}
            for key in ("family", "parameter_size", "quantization_level"):
                if item.get(key):
                    details[key] = str(item[key])
            models.append(
                AIModelInfo(
                    id=name,
                    name=name,
                    size_bytes=int(size) if isinstance(size, int) and size >= 0 else None,
                    modified_at=str(item["modified_at"]) if item.get("modified_at") else None,
                    details=details,
                )
            )
        return models

    def chat(
        self,
        provider: ResolvedProvider,
        messages: list[AIChatMessage],
        system_prompt: str | None,
    ) -> ChatOutcome:
        installed = self.list_models(provider)
        if not any(model.id == provider.model for model in installed):
            raise AIError(
                "model_not_found",
                f"Ollama 未安装模型 {provider.model}",
                status_code=404,
                provider_id=provider.id,
                details={"available_models": [model.id for model in installed][:50]},
            )
        outgoing: list[dict[str, str]] = []
        if system_prompt:
            outgoing.append({"role": "system", "content": system_prompt})
        outgoing.extend({"role": message.role, "content": message.content} for message in messages)
        payload = {
            "model": provider.model,
            "messages": outgoing,
            "stream": False,
            "options": {
                "temperature": provider.params.temperature,
                "top_p": provider.params.top_p,
                "num_predict": provider.params.max_tokens,
            },
        }
        data = self._request_json(provider, "POST", f"{self._root(provider)}/api/chat", headers=self._headers(), payload=payload)
        message = data.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise AIError("invalid_provider_response", "Ollama 返回了空内容", status_code=502, provider_id=provider.id)
        usage = None
        prompt_count = data.get("prompt_eval_count")
        eval_count = data.get("eval_count")
        if isinstance(prompt_count, int) or isinstance(eval_count, int):
            prompt_tokens = prompt_count if isinstance(prompt_count, int) else None
            completion_tokens = eval_count if isinstance(eval_count, int) else None
            total = None
            if prompt_tokens is not None and completion_tokens is not None:
                total = prompt_tokens + completion_tokens
            usage = AIChatUsage(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, total_tokens=total)
        return ChatOutcome(content=content, finish_reason=data.get("done_reason"), usage=usage)

    def _tool_messages(
        self, messages: list[ProviderMessage], system_prompt: str | None
    ) -> list[dict[str, Any]]:
        outgoing: list[dict[str, Any]] = []
        if system_prompt:
            outgoing.append({"role": "system", "content": system_prompt})
        for message in messages:
            if message.role == "assistant" and message.tool_calls:
                # Native Ollama history: typed function calls with positional
                # function.index values and parsed (object) arguments.  Tool
                # results carry tool_name rather than OpenAI call IDs.
                outgoing.append({
                    "role": "assistant",
                    "content": message.content,
                    "tool_calls": [
                        {"type": "function", "function": {
                            "index": index, "name": call.name,
                            "arguments": call.arguments,
                        }}
                        for index, call in enumerate(message.tool_calls)
                    ],
                })
            elif message.role == "tool":
                if not message.tool_name:
                    raise ValueError("tool history is missing a tool_name")
                outgoing.append({
                    "role": "tool", "content": message.content,
                    "tool_name": message.tool_name,
                })
            else:
                outgoing.append({"role": message.role, "content": message.content})
        return outgoing

    def chat_with_tools(
        self,
        provider: ResolvedProvider,
        messages: list[ProviderMessage],
        system_prompt: str | None,
        tools: list[dict[str, Any]],
    ) -> ToolChatOutcome:
        """One Ollama native /api/chat completion with tools (non-streaming)."""
        if not tools:
            raise ValueError("chat_with_tools requires at least one explicit tool definition")
        installed = self.list_models(provider)
        if not any(model.id == provider.model for model in installed):
            raise AIError(
                "model_not_found",
                f"Ollama 未安装模型 {provider.model}",
                status_code=404,
                provider_id=provider.id,
                details={"available_models": [model.id for model in installed][:50]},
            )
        payload: dict[str, Any] = {
            "model": provider.model,
            "messages": self._tool_messages(messages, system_prompt),
            "tools": tools,
            "stream": False,
            "options": {
                "temperature": provider.params.temperature,
                "top_p": provider.params.top_p,
                "num_predict": provider.params.max_tokens,
            },
        }
        data = self._request_json(
            provider, "POST", f"{self._root(provider)}/api/chat",
            headers=self._headers(), payload=payload,
        )
        message = data.get("message")
        if not isinstance(message, dict):
            raise AIError("invalid_provider_response", "Ollama 响应缺少 message", status_code=502, provider_id=provider.id)
        content = message.get("content")
        if content is None:
            content = ""
        if not isinstance(content, str):
            raise AIError("invalid_provider_response", "Ollama 返回了无法识别的回答内容", status_code=502, provider_id=provider.id)
        raw_calls = message.get("tool_calls")
        calls: list[ProviderToolCall] = []
        if raw_calls is not None:
            if not isinstance(raw_calls, list):
                raise AIError("invalid_tool_call", "Ollama 返回的工具调用列表格式不正确", status_code=502, provider_id=provider.id)
            seen_ids: set[str] = set()
            for index, raw in enumerate(raw_calls):
                if not isinstance(raw, dict):
                    raise AIError("invalid_tool_call", "Ollama 返回了不完整的工具调用", status_code=502, provider_id=provider.id)
                call_type = raw.get("type", "function")
                if call_type != "function":
                    raise AIError("invalid_tool_call", "Ollama 返回了不支持的工具调用类型", status_code=502, provider_id=provider.id)
                function = raw.get("function")
                if not isinstance(function, dict):
                    raise AIError("invalid_tool_call", "Ollama 返回的工具调用缺少函数名", status_code=502, provider_id=provider.id)
                name = function.get("name")
                if not isinstance(name, str) or not name.strip():
                    raise AIError("invalid_tool_call", "Ollama 返回的工具调用缺少函数名", status_code=502, provider_id=provider.id)
                raw_id = raw.get("id")
                call_id = raw_id.strip() if isinstance(raw_id, str) and raw_id.strip() else f"ollama-call-{index + 1}"
                if call_id in seen_ids:
                    raise AIError("invalid_tool_call", "Ollama 返回了重复的工具调用标识", status_code=502, provider_id=provider.id)
                seen_ids.add(call_id)
                arguments = _tool_arguments_object(function.get("arguments"), provider=provider)
                calls.append(ProviderToolCall(id=call_id, name=name.strip(), arguments=arguments))
        if raw_calls and not calls:
            raise AIError("invalid_tool_call", "Ollama 返回了空的工具调用列表", status_code=502, provider_id=provider.id)
        if not calls and not content.strip():
            raise AIError("invalid_provider_response", "Ollama 返回了空内容", status_code=502, provider_id=provider.id)
        prompt_count = data.get("prompt_eval_count")
        eval_count = data.get("eval_count")
        usage = None
        if isinstance(prompt_count, int) or isinstance(eval_count, int):
            prompt_tokens = prompt_count if isinstance(prompt_count, int) else None
            completion_tokens = eval_count if isinstance(eval_count, int) else None
            total = prompt_tokens + completion_tokens if prompt_tokens is not None and completion_tokens is not None else None
            usage = AIChatUsage(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, total_tokens=total)
        return ToolChatOutcome(
            content=content, tool_calls=tuple(calls),
            finish_reason=data.get("done_reason"), usage=usage,
        )

    def chat_stream(
        self,
        provider: ResolvedProvider,
        messages: list[AIChatMessage],
        system_prompt: str | None,
        cancel_event=None,
    ):
        installed = self.list_models(provider)
        if not any(model.id == provider.model for model in installed):
            raise AIError(
                "model_not_found",
                f"Ollama 未安装模型 {provider.model}",
                status_code=404,
                provider_id=provider.id,
                details={"available_models": [model.id for model in installed][:50]},
            )
        outgoing: list[dict[str, str]] = []
        if system_prompt:
            outgoing.append({"role": "system", "content": system_prompt})
        outgoing.extend({"role": message.role, "content": message.content} for message in messages)
        payload = {
            "model": provider.model,
            "messages": outgoing,
            "stream": True,
            "options": {
                "temperature": provider.params.temperature,
                "top_p": provider.params.top_p,
                "num_predict": provider.params.max_tokens,
            },
        }
        headers = {**self._headers(), "Accept": "application/x-ndjson"}
        response = self._open_stream(provider, "POST", f"{self._root(provider)}/api/chat", headers=headers, payload=payload)
        received = False
        try:
            for raw in self._iter_stream(provider, response):
                if cancel_event is not None and cancel_event.is_set():
                    return
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                message = event.get("message")
                text = message.get("content") if isinstance(message, dict) else None
                if isinstance(text, str) and text:
                    received = True
                    yield StreamDelta(text=text)
                if event.get("done"):
                    prompt_count = event.get("prompt_eval_count")
                    eval_count = event.get("eval_count")
                    usage = None
                    if isinstance(prompt_count, int) or isinstance(eval_count, int):
                        prompt_tokens = prompt_count if isinstance(prompt_count, int) else None
                        completion_tokens = eval_count if isinstance(eval_count, int) else None
                        total = (
                            prompt_tokens + completion_tokens
                            if prompt_tokens is not None and completion_tokens is not None
                            else None
                        )
                        usage = AIChatUsage(
                            prompt_tokens=prompt_tokens,
                            completion_tokens=completion_tokens,
                            total_tokens=total,
                        )
                    yield StreamDelta(
                        finish_reason=str(event.get("done_reason") or "stop"),
                        usage=usage,
                        done=True,
                    )
                    return
        finally:
            response.close()
        if not received:
            raise AIError("invalid_provider_response", "Ollama 返回了空内容", status_code=502, provider_id=provider.id)


def adapter_for(kind: str, transport: HttpTransport) -> _AdapterBase:
    if kind == "ollama":
        return OllamaAdapter(transport)
    if kind in OPENAI_COMPATIBLE_KINDS:
        return OpenAICompatibleAdapter(transport)
    raise AIError("unsupported_provider", f"暂不支持 {kind} 类型的 AI Provider", status_code=422)
