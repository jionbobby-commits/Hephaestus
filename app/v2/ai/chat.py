"""C2 conversation engine: bounded context, streaming, stop and regenerate.

The engine never talks provider protocols itself. It resolves a provider through
AIProviderService once per turn, then consumes the adapter's unified stream.
"""
from __future__ import annotations

import json
import logging
import threading
import weakref
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Callable, Iterator

from sqlalchemy.orm import Session

from app.v2.ai.adapters import ProviderMessage, ResolvedProvider
from app.v2.ai.errors import AIError
from app.v2.ai.persona import compose_system_prompt
from app.v2.ai.service import AIProviderService
from app.v2.ai.tool_calling import (
    ToolLoopBudget, ToolLoopCancelled, ToolLoopResult, run_tool_loop,
)
from app.v2.ai.tools import NoteToolService
from app.v2.contracts import (
    AIChatMessage,
    AIChatUsage,
    ChatReply,
    ConversationRead,
    MessageRead,
    RegenerateRequest,
    SendMessageRequest,
    StopGenerationResult,
)
from app.v2.dataport import NotFoundError, SqlAlchemyDataPort

logger = logging.getLogger("hephaestus.ai.chat")

MAX_ASSISTANT_CHARS = 20_000
MAX_CONTEXT_CHARS = 24_000
MAX_CONTEXT_MESSAGES = 30

# Process-wide registries shared by every request-scoped ChatService instance.
# A lock registry entry is reference-counted by the turns that reserved or
# acquired it. The last release removes the entry, so deleting conversations no
# longer leaves one Lock per conversation alive for the whole process lifetime.
@dataclass
class _LockEntry:
    lock: threading.Lock
    refs: int = 0


_SHARED_LOCKS: dict[str, _LockEntry] = {}
_SHARED_LOCKS_GUARD = threading.Lock()
_SHARED_ACTIVE: dict[str, tuple[str, threading.Event]] = {}
_SHARED_ACTIVE_GUARD = threading.Lock()


@dataclass
class _Turn:
    conversation_id: str
    user_message: MessageRead
    assistant_message: MessageRead
    provider: ResolvedProvider | None
    adapter: object | None
    system_prompt: str | None
    lock: threading.Lock
    idempotent: bool = False
    # A stream can release twice (generator finally + weakref finalizer) and
    # both may run on different threads. Guard the release so the reference
    # count is decremented exactly once.
    release_guard: threading.Lock = field(default_factory=threading.Lock, repr=False)
    released: bool = field(default=False, repr=False)
    # Per-request read-only grant. Empty keeps the original streaming path and
    # exposes no tool definitions to the provider at all.
    allowed_tools: tuple[str, ...] = ()


class ChatService:
    def __init__(
        self,
        port: SqlAlchemyDataPort,
        providers: AIProviderService,
        *,
        session_factory: Callable[[], Session] | None = None,
        platform: str = "web",
        tool_budget: ToolLoopBudget | None = None,
    ) -> None:
        self.port = port
        self.providers = providers
        self.session_factory = session_factory
        self.platform = platform
        self.tool_budget = tool_budget or ToolLoopBudget()
        # FastAPI builds ChatService per request, while a generation is driven
        # from the streaming request's thread and stopped from a separate
        # request. Cancellation events and conversation locks therefore have to
        # be shared by every instance in this process; instance-level state
        # would let /stop miss the live event (generation finished as
        # "complete") and would let two sends race past "conversation_busy".
        self._locks = _SHARED_LOCKS
        self._locks_guard = _SHARED_LOCKS_GUARD
        self._active = _SHARED_ACTIVE
        self._active_guard = _SHARED_ACTIVE_GUARD

    # ---------- conversations ----------

    def create_conversation(self, payload) -> ConversationRead:
        return self.port.create_conversation(payload, model=payload.model or "")

    def list_conversations(self, page: int, page_size: int, include_archived: bool):
        return self.port.list_conversations(
            page=page, page_size=page_size, include_archived=include_archived
        )

    def get_conversation(self, conversation_id: str) -> ConversationRead:
        return self.port.get_conversation(conversation_id)

    def detail(self, conversation_id: str, page: int, page_size: int):
        conversation = self.port.get_conversation(conversation_id)
        self.port.recover_stale_messages(conversation_id)
        messages = self.port.list_messages(conversation_id, page=page, page_size=page_size)
        return conversation, messages

    def list_messages(self, conversation_id: str, page: int, page_size: int):
        self.port.get_conversation(conversation_id)
        self.port.recover_stale_messages(conversation_id)
        return self.port.list_messages(conversation_id, page=page, page_size=page_size)

    def update_conversation(self, conversation_id: str, payload):
        return self.port.update_conversation(conversation_id, payload)

    def delete_conversation(self, conversation_id: str) -> None:
        self.port.delete_conversation(conversation_id)
        # The lock may still be held by an in-flight generation. In that case
        # the turn's final release performs the cleanup instead.
        self._retire_lock(conversation_id)

    # ---------- send / regenerate ----------

    def send_message(self, conversation_id: str, payload: SendMessageRequest) -> ChatReply:
        turn = self._begin_send(conversation_id, payload)
        try:
            if turn.idempotent:
                return self._reply(self.port, turn, turn.assistant_message)
            return self._run_sync(turn)
        finally:
            self._release(turn)

    def stream_message(self, conversation_id: str, payload: SendMessageRequest) -> Iterator[str]:
        turn = self._begin_send(conversation_id, payload)
        result = self._stream(turn)
        weakref.finalize(result, self._release, turn)
        return result

    def regenerate(self, conversation_id: str, payload: RegenerateRequest) -> ChatReply:
        turn = self._begin_regenerate(conversation_id, payload.message_id, tuple(payload.allowed_tools))
        try:
            return self._run_sync(turn)
        finally:
            self._release(turn)

    def stream_regenerate(self, conversation_id: str, payload: RegenerateRequest) -> Iterator[str]:
        turn = self._begin_regenerate(conversation_id, payload.message_id, tuple(payload.allowed_tools))
        result = self._stream(turn)
        weakref.finalize(result, self._release, turn)
        return result

    def stop(self, conversation_id: str, message_id: str | None = None) -> StopGenerationResult:
        conversation = self.port.get_conversation(conversation_id)
        target: MessageRead | None = None
        if message_id:
            target = self.port.get_message(message_id)
            if target.conversation_id != conversation.id:
                raise NotFoundError(f"消息不存在: {message_id}")
        else:
            with self._active_guard:
                for active_id, (active_conversation, _event) in self._active.items():
                    if active_conversation == conversation.id:
                        target = self.port.get_message(active_id)
                        break
            if target is None:
                messages = self.port.list_messages(conversation.id, page=1, page_size=200)
                for item in reversed(messages.items):
                    if item.role == "assistant" and item.status in {"pending", "streaming"}:
                        target = item
                        break
        if target is None or target.role != "assistant":
            return StopGenerationResult(stopped=False, message=target)
        event = self._event_for(target.id)
        if event is not None:
            event.set()
        if target.status in {"pending", "streaming"}:
            updated = self.port.update_message(target.id, status="stopped")
            return StopGenerationResult(stopped=True, message=updated)
        return StopGenerationResult(stopped=False, message=target)

    # ---------- turn setup ----------

    def _begin_send(self, conversation_id: str, payload: SendMessageRequest) -> _Turn:
        lock = self._acquire_or_busy(conversation_id)
        try:
            conversation = self.port.get_conversation(conversation_id)
            if conversation.archived_at:
                raise AIError("conversation_archived", "对话已归档，无法发送消息", status_code=409)
            client_id = payload.client_message_id
            if client_id:
                existing = self.port.find_message_by_client_id(conversation_id, client_id)
                if existing is not None:
                    assistant = self.port.next_message(conversation_id, existing.sequence + 1)
                    if assistant is not None and assistant.role == "assistant" and assistant.status in {
                        "complete",
                        "stopped",
                        "error",
                    }:
                        return _Turn(
                            conversation_id=conversation_id,
                            user_message=existing,
                            assistant_message=assistant,
                            provider=None,
                            adapter=None,
                            system_prompt=conversation.system_prompt,
                            lock=lock,
                            idempotent=True,
                            allowed_tools=tuple(payload.allowed_tools),
                        )
                    if assistant is None or assistant.role != "assistant":
                        assistant = self.port.append_message(
                            conversation_id, role="assistant", content="", status="pending"
                        )
                    provider, adapter, system_prompt = self._resolve(conversation)
                    return _Turn(
                        conversation_id=conversation_id,
                        user_message=existing,
                        assistant_message=assistant,
                        provider=provider,
                        adapter=adapter,
                        system_prompt=system_prompt,
                        lock=lock,
                        allowed_tools=tuple(payload.allowed_tools),
                    )
            user = self.port.append_message(
                conversation_id,
                role="user",
                content=payload.content.strip(),
                client_id=client_id,
            )
            assistant = self.port.append_message(
                conversation_id, role="assistant", content="", status="pending"
            )
            try:
                provider, adapter, system_prompt = self._resolve(conversation)
            except AIError as exc:
                self.port.update_message(
                    assistant.id, status="error", error_code=exc.code
                )
                raise
            return _Turn(
                conversation_id=conversation_id,
                user_message=user,
                assistant_message=assistant,
                provider=provider,
                adapter=adapter,
                system_prompt=system_prompt,
                lock=lock,
                allowed_tools=tuple(payload.allowed_tools),
            )
        except Exception:
            self._release_lock(conversation_id, lock)
            raise

    def _begin_regenerate(self, conversation_id: str, message_id: str, allowed_tools: tuple[str, ...] = ()) -> _Turn:
        lock = self._acquire_or_busy(conversation_id)
        try:
            conversation = self.port.get_conversation(conversation_id)
            if conversation.archived_at:
                raise AIError("conversation_archived", "对话已归档，无法重新生成", status_code=409)
            target = self.port.get_message(message_id)
            if target.conversation_id != conversation.id:
                raise NotFoundError(f"消息不存在: {message_id}")
            if target.role != "assistant":
                raise AIError("invalid_message", "只能重新生成 AI 回复", status_code=422)
            if target.status in {"pending", "streaming"}:
                raise AIError("message_busy", "该回复仍在生成中", status_code=409)
            user = self.port.last_user_before(conversation.id, target.sequence)
            if user is None:
                raise AIError("invalid_message", "找不到对应的用户消息", status_code=422)
            reset = self.port.update_message(
                target.id, content="", status="pending", error_code=None
            )
            try:
                provider, adapter, system_prompt = self._resolve(conversation)
            except AIError as exc:
                self.port.update_message(reset.id, status="error", error_code=exc.code)
                raise
            return _Turn(
                conversation_id=conversation_id,
                user_message=user,
                assistant_message=reset,
                provider=provider,
                adapter=adapter,
                system_prompt=system_prompt,
                lock=lock,
                allowed_tools=allowed_tools,
            )
        except Exception:
            self._release_lock(conversation_id, lock)
            raise

    def _resolve(self, conversation: ConversationRead):
        if not conversation.provider_id:
            raise AIError("provider_not_found", "对话未绑定 AI 配置", status_code=422)
        row, provider, adapter = self.providers.resolve_for_chat(
            conversation.provider_id, conversation.model or None
        )
        # C3 persona: settings are the source of truth, and the fixed safety
        # block is appended inside compose_system_prompt. A conversation-level
        # prompt is an additional instruction, never a replacement.
        settings = self.port.get_settings()
        return provider, adapter, compose_system_prompt(settings, conversation.system_prompt)

    # ---------- generation ----------

    def _run_sync(self, turn: _Turn) -> ChatReply:
        if turn.provider is None or turn.adapter is None:
            return self._reply(self.port, turn, turn.assistant_message)
        with self._port_scope() as port:
            assistant = port.get_message(turn.assistant_message.id)
            if assistant.status == "stopped" or assistant.id in self._active_ids():
                return self._reply(port, turn, assistant)
            context = self._context(port, turn)
            if turn.allowed_tools:
                return self._run_tools_sync(port, turn, context)
            assistant = port.update_message(assistant.id, status="streaming")
            content: list[str] = []
            total_chars = 0
            finish_reason = None
            usage: AIChatUsage | None = None
            cancel = self._register(turn)
            try:
                with self.providers.call_slot():
                    for delta in turn.adapter.chat_stream(
                        turn.provider, context, turn.system_prompt, cancel_event=cancel
                    ):
                        if cancel.is_set():
                            break
                        if delta.text:
                            content.append(delta.text)
                            total_chars += len(delta.text)
                            if total_chars > MAX_ASSISTANT_CHARS:
                                raise AIError(
                                    "invalid_provider_response",
                                    "模型响应超过长度上限",
                                    status_code=502,
                                    provider_id=turn.provider.id,
                                )
                            assistant = port.update_message(
                                assistant.id, content="".join(content)
                            )
                        if delta.finish_reason:
                            finish_reason = delta.finish_reason
                        if delta.usage:
                            usage = delta.usage
                final_status = "stopped" if cancel.is_set() else "complete"
                assistant = port.update_message(assistant.id, status=final_status)
                return self._reply(
                    port, turn, assistant, finish_reason=finish_reason, usage=usage
                )
            except AIError as exc:
                if cancel.is_set():
                    # stop() may win the race while the provider is blocking.
                    # A late transport failure is a cancelled turn, not an error.
                    assistant = port.update_message(
                        assistant.id, status="stopped", error_code=None
                    )
                    return self._reply(port, turn, assistant)
                assistant = port.update_message(
                    assistant.id,
                    content="".join(content),
                    status="error",
                    error_code=exc.code,
                )
                raise
            except Exception as exc:  # noqa: BLE001 - provider boundary
                if cancel.is_set():
                    assistant = port.update_message(
                        assistant.id, status="stopped", error_code=None
                    )
                    return self._reply(port, turn, assistant)
                logger.exception(
                    "AI chat failed conversation=%s message=%s",
                    turn.conversation_id,
                    turn.assistant_message.id,
                )
                error = AIError(
                    "provider_unavailable",
                    "生成回复失败，请稍后重试",
                    status_code=503,
                    provider_id=turn.provider.id,
                    retryable=True,
                    details={"reason": type(exc).__name__},
                )
                port.update_message(
                    assistant.id,
                    content="".join(content),
                    status="error",
                    error_code=error.code,
                )
                raise error from exc
            finally:
                self._unregister(turn)

    def _run_tools_sync(self, port, turn: _Turn, context) -> ChatReply:
        """Bounded sync tool loop. The assistant row only receives the final answer."""
        assistant = port.update_message(turn.assistant_message.id, status="streaming")
        cancel = self._register(turn)
        try:
            with self.providers.call_slot():
                result = self._collect_tool_result(port, turn, context, cancel)
            if cancel.is_set():
                assistant = port.update_message(
                    assistant.id, content="", status="stopped", error_code=None
                )
                return self._reply(port, turn, assistant)
            assistant = port.update_message(
                assistant.id, content=result.content, status="complete"
            )
            return self._reply(
                port, turn, assistant,
                finish_reason=result.finish_reason, usage=result.usage,
            )
        except ToolLoopCancelled:
            assistant = port.update_message(
                assistant.id, content="", status="stopped", error_code=None
            )
            return self._reply(port, turn, assistant)
        except AIError as exc:
            if cancel.is_set():
                assistant = port.update_message(
                    assistant.id, content="", status="stopped", error_code=None
                )
                return self._reply(port, turn, assistant)
            port.update_message(
                assistant.id, content="", status="error", error_code=exc.code
            )
            raise
        except Exception as exc:  # noqa: BLE001 - provider/tool boundary
            if cancel.is_set():
                assistant = port.update_message(
                    assistant.id, content="", status="stopped", error_code=None
                )
                return self._reply(port, turn, assistant)
            # Deliberately no traceback: nested HTTP/JSON exceptions can contain
            # provider bodies. Persist only an allow-listed error code.
            logger.warning(
                "AI tool loop failed conversation=%s message=%s reason=%s",
                turn.conversation_id, assistant.id, type(exc).__name__,
            )
            error = AIError(
                "provider_unavailable", "生成回复失败，请稍后重试",
                status_code=503, provider_id=turn.provider.id, retryable=True,
                details={"reason": type(exc).__name__},
            )
            port.update_message(
                assistant.id, content="", status="error", error_code=error.code
            )
            raise error from exc
        finally:
            self._unregister(turn)

    def _collect_tool_result(self, port, turn: _Turn, context, cancel) -> ToolLoopResult:
        for event in run_tool_loop(
            adapter=turn.adapter,
            provider=turn.provider,
            messages=context,
            system_prompt=turn.system_prompt,
            allowed_tools=turn.allowed_tools,
            tool_service=NoteToolService(port),
            cancel_event=cancel,
            budget=self.tool_budget,
        ):
            if cancel.is_set():
                raise ToolLoopCancelled()
            if event.get("type") == "tool_answer":
                result = event.get("result")
                if not isinstance(result, ToolLoopResult):
                    break
                if len(result.content) > MAX_ASSISTANT_CHARS:
                    raise AIError(
                        "invalid_provider_response", "模型响应超过长度上限",
                        status_code=502, provider_id=turn.provider.id,
                    )
                return result
        raise AIError(
            "invalid_provider_response", "模型响应格式无效",
            status_code=502, provider_id=turn.provider.id,
        )

    def _stream_tool_events(self, port, turn: _Turn, assistant, context) -> Iterator[str]:
        cancel = self._register(turn)
        try:
            result: ToolLoopResult | None = None
            with self.providers.call_slot():
                for event in run_tool_loop(
                    adapter=turn.adapter,
                    provider=turn.provider,
                    messages=context,
                    system_prompt=turn.system_prompt,
                    allowed_tools=turn.allowed_tools,
                    tool_service=NoteToolService(port),
                    cancel_event=cancel,
                    budget=self.tool_budget,
                ):
                    if cancel.is_set():
                        raise ToolLoopCancelled()
                    if event.get("type") == "tool_answer":
                        candidate = event.get("result")
                        if isinstance(candidate, ToolLoopResult):
                            result = candidate
                        break
                    # Only stable progress labels/counts leave this boundary.
                    yield _sse({**event, "message_id": assistant.id})
            if result is None:
                raise AIError(
                    "invalid_provider_response", "模型响应格式无效",
                    status_code=502, provider_id=turn.provider.id,
                )
            if len(result.content) > MAX_ASSISTANT_CHARS:
                raise AIError(
                    "invalid_provider_response", "模型响应超过长度上限",
                    status_code=502, provider_id=turn.provider.id,
                )
            if cancel.is_set():
                assistant = port.update_message(assistant.id, content="", status="stopped")
                yield _sse({"type": "stopped", "message": assistant.model_dump(mode="json")})
                return
            assistant = port.update_message(
                assistant.id, content=result.content, status="complete"
            )
            yield _sse({"type": "delta", "message_id": assistant.id, "text": result.content})
            reply = self._reply(
                port, turn, assistant,
                finish_reason=result.finish_reason, usage=result.usage,
            )
            yield _sse({"type": "done", "reply": reply.model_dump(mode="json")})
        except ToolLoopCancelled:
            assistant = port.update_message(
                assistant.id, content="", status="stopped", error_code=None
            )
            yield _sse({"type": "stopped", "message": assistant.model_dump(mode="json")})
        except AIError as exc:
            if cancel.is_set():
                assistant = port.update_message(
                    assistant.id, content="", status="stopped", error_code=None
                )
                yield _sse({"type": "stopped", "message": assistant.model_dump(mode="json")})
            else:
                assistant = port.update_message(
                    assistant.id, content="", status="error", error_code=exc.code
                )
                yield _sse({
                    "type": "error",
                    "error": exc.to_response().model_dump(mode="json")["error"],
                    "message": assistant.model_dump(mode="json"),
                    "retryable": exc.retryable,
                })
        except GeneratorExit:
            try:
                port.update_message(assistant.id, content="", status="stopped", error_code=None)
            except NotFoundError:
                pass
            raise
        except Exception as exc:  # noqa: BLE001 - provider/tool boundary
            if cancel.is_set():
                assistant = port.update_message(
                    assistant.id, content="", status="stopped", error_code=None
                )
                yield _sse({"type": "stopped", "message": assistant.model_dump(mode="json")})
            else:
                logger.warning(
                    "AI tool stream failed conversation=%s message=%s reason=%s",
                    turn.conversation_id, assistant.id, type(exc).__name__,
                )
                error = AIError(
                    "provider_unavailable", "生成回复失败，请稍后重试",
                    status_code=503, provider_id=turn.provider.id, retryable=True,
                    details={"reason": type(exc).__name__},
                )
                assistant = port.update_message(
                    assistant.id, content="", status="error", error_code=error.code
                )
                yield _sse({
                    "type": "error",
                    "error": error.to_response().model_dump(mode="json")["error"],
                    "message": assistant.model_dump(mode="json"),
                    "retryable": True,
                })
        finally:
            self._unregister(turn)

    def _stream(self, turn: _Turn) -> Iterator[str]:
        def events() -> Iterator[str]:
            try:
                with self._port_scope() as port:
                    if turn.provider is None or turn.adapter is None:
                        yield _sse(
                            {
                                "type": "done",
                                "reply": self._reply(
                                    port, turn, turn.assistant_message
                                ).model_dump(mode="json"),
                            }
                        )
                        return
                    assistant = port.get_message(turn.assistant_message.id)
                    if assistant.status == "stopped":
                        yield _sse(
                            {
                                "type": "stopped",
                                "message": assistant.model_dump(mode="json"),
                            }
                        )
                        return
                    context = self._context(port, turn)
                    assistant = port.update_message(assistant.id, status="streaming")
                    yield _sse(
                        {
                            "type": "start",
                            "conversation_id": turn.conversation_id,
                            "user_message": turn.user_message.model_dump(mode="json"),
                            "assistant_message": assistant.model_dump(mode="json"),
                        }
                    )
                    if turn.allowed_tools:
                        yield from self._stream_tool_events(port, turn, assistant, context)
                        return
                    content: list[str] = []
                    total_chars = 0
                    finish_reason = None
                    usage: AIChatUsage | None = None
                    cancel = self._register(turn)
                    try:
                        with self.providers.call_slot():
                            for delta in turn.adapter.chat_stream(
                                turn.provider, context, turn.system_prompt, cancel_event=cancel
                            ):
                                if cancel.is_set():
                                    break
                                if delta.text:
                                    content.append(delta.text)
                                    total_chars += len(delta.text)
                                    if total_chars > MAX_ASSISTANT_CHARS:
                                        raise AIError(
                                            "invalid_provider_response",
                                            "模型响应超过长度上限",
                                            status_code=502,
                                            provider_id=turn.provider.id,
                                        )
                                    assistant = port.update_message(
                                        assistant.id, content="".join(content)
                                    )
                                    yield _sse(
                                        {
                                            "type": "delta",
                                            "message_id": assistant.id,
                                            "text": delta.text,
                                        }
                                    )
                                if delta.finish_reason:
                                    finish_reason = delta.finish_reason
                                if delta.usage:
                                    usage = delta.usage
                        if cancel.is_set():
                            assistant = port.update_message(
                                assistant.id, content="".join(content), status="stopped"
                            )
                            yield _sse(
                                {
                                    "type": "stopped",
                                    "message": assistant.model_dump(mode="json"),
                                }
                            )
                            return
                        assistant = port.update_message(
                            assistant.id, content="".join(content), status="complete"
                        )
                        reply = self._reply(
                            port,
                            turn,
                            assistant,
                            finish_reason=finish_reason,
                            usage=usage,
                        )
                        yield _sse({"type": "done", "reply": reply.model_dump(mode="json")})
                    except NotFoundError:
                        # The conversation was deleted while the provider was
                        # still streaming. There is no row left to update, and
                        # the client has already lost the conversation, so end
                        # the stream quietly instead of surfacing a write error.
                        return
                    except AIError as exc:
                        if cancel.is_set():
                            # Stop and error can race. The persisted terminal
                            # state and SSE event must agree with stop winning.
                            assistant = port.update_message(
                                assistant.id, status="stopped", error_code=None
                            )
                            yield _sse(
                                {
                                    "type": "stopped",
                                    "message": assistant.model_dump(mode="json"),
                                }
                            )
                        else:
                            assistant = port.update_message(
                                assistant.id,
                                content="".join(content),
                                status="error",
                                error_code=exc.code,
                            )
                            yield _sse(
                                {
                                    "type": "error",
                                    "error": exc.to_response().model_dump(mode="json")["error"],
                                    "message": assistant.model_dump(mode="json"),
                                    "retryable": exc.retryable,
                                }
                            )
                    except GeneratorExit:
                        try:
                            port.update_message(
                                assistant.id, content="".join(content), status="stopped", error_code=None
                            )
                        except NotFoundError:
                            pass
                        raise
                    except Exception as exc:  # noqa: BLE001
                        if cancel.is_set():
                            assistant = port.update_message(
                                assistant.id, status="stopped", error_code=None
                            )
                            yield _sse(
                                {
                                    "type": "stopped",
                                    "message": assistant.model_dump(mode="json"),
                                }
                            )
                        else:
                            logger.exception(
                                "AI chat stream failed conversation=%s message=%s",
                                turn.conversation_id,
                                turn.assistant_message.id,
                            )
                            error = AIError(
                                "provider_unavailable",
                                "生成回复失败，请稍后重试",
                                status_code=503,
                                provider_id=turn.provider.id,
                                retryable=True,
                                details={"reason": type(exc).__name__},
                            )
                            assistant = port.update_message(
                                assistant.id,
                                content="".join(content),
                                status="error",
                                error_code=error.code,
                            )
                            yield _sse(
                                {
                                    "type": "error",
                                    "error": error.to_response().model_dump(mode="json")["error"],
                                    "message": assistant.model_dump(mode="json"),
                                    "retryable": True,
                                }
                            )
                    finally:
                        self._unregister(turn)
            except NotFoundError:
                # Deleted before the stream emitted its first event.
                return
            finally:
                self._release(turn)

        return events()

    def _context(self, port: SqlAlchemyDataPort, turn: _Turn) -> list[AIChatMessage]:
        system_chars = len(turn.system_prompt or "")
        budget = max(2_000, MAX_CONTEXT_CHARS - system_chars)
        history = port.context_messages(
            turn.conversation_id,
            before_sequence=turn.assistant_message.sequence,
            limit=MAX_CONTEXT_MESSAGES,
            char_budget=budget,
        )
        return [
            AIChatMessage(role=item.role, content=item.content)
            for item in history
            if item.role in {"user", "assistant"} and item.content
        ]

    def _reply(
        self,
        port: SqlAlchemyDataPort,
        turn: _Turn,
        assistant: MessageRead,
        *,
        finish_reason: str | None = None,
        usage: AIChatUsage | None = None,
    ) -> ChatReply:
        return ChatReply(
            conversation=port.get_conversation(turn.conversation_id),
            user_message=turn.user_message,
            assistant_message=assistant,
            finish_reason=finish_reason,
            usage=usage,
        )

    # ---------- active generation registry ----------

    def _reserve_lock(self, conversation_id: str) -> _LockEntry:
        """Reserve a reference to the conversation lock before acquiring it.

        Reserving first closes the race where a concurrent delete could remove
        the registry entry between lookup and acquire, leaving a new caller on a
        stale Lock object.
        """
        with self._locks_guard:
            entry = self._locks.get(conversation_id)
            if entry is None:
                entry = _LockEntry(lock=threading.Lock())
                self._locks[conversation_id] = entry
            entry.refs += 1
            return entry

    def _acquire_or_busy(self, conversation_id: str) -> threading.Lock:
        entry = self._reserve_lock(conversation_id)
        if not entry.lock.acquire(blocking=False):
            # Never call release() here: an unowned primitive Lock would unlock
            # the generation that currently owns it.
            self._drop_reservation(conversation_id, entry)
            raise AIError(
                "conversation_busy",
                "该对话正在生成回复，请等待完成或先停止生成",
                status_code=409,
                retryable=True,
            )
        return entry.lock

    def _drop_reservation(self, conversation_id: str, entry: _LockEntry) -> None:
        with self._locks_guard:
            current = self._locks.get(conversation_id)
            if current is not entry:
                return
            entry.refs -= 1
            if entry.refs <= 0:
                self._locks.pop(conversation_id, None)

    def _release_lock(self, conversation_id: str, lock: threading.Lock) -> None:
        # Release before decrementing: the registry entry must not disappear
        # while the primitive lock is still held, or a new caller could create
        # a second lock for the same conversation and run concurrently.
        try:
            lock.release()
        except RuntimeError:
            pass
        with self._locks_guard:
            entry = self._locks.get(conversation_id)
            if entry is None or entry.lock is not lock:
                return
            entry.refs -= 1
            if entry.refs <= 0:
                self._locks.pop(conversation_id, None)

    def _retire_lock(self, conversation_id: str) -> None:
        with self._locks_guard:
            entry = self._locks.get(conversation_id)
            if entry is None:
                return
            if entry.refs <= 0 and not entry.lock.locked():
                self._locks.pop(conversation_id, None)

    def _register(self, turn: _Turn) -> threading.Event:
        event = threading.Event()
        with self._active_guard:
            self._active[turn.assistant_message.id] = (turn.conversation_id, event)
        return event

    def _unregister(self, turn: _Turn) -> None:
        with self._active_guard:
            self._active.pop(turn.assistant_message.id, None)

    def _event_for(self, message_id: str) -> threading.Event | None:
        with self._active_guard:
            found = self._active.get(message_id)
            return found[1] if found else None

    def _active_ids(self) -> set[str]:
        with self._active_guard:
            return set(self._active.keys())

    def _release(self, turn: _Turn) -> None:
        with turn.release_guard:
            if turn.released:
                return
            turn.released = True
        self._release_lock(turn.conversation_id, turn.lock)

    @contextmanager
    def _port_scope(self):
        if self.session_factory is None:
            yield self.port
            return
        session = self.session_factory()
        try:
            yield SqlAlchemyDataPort(session)
        finally:
            session.close()


def _sse(payload: dict) -> str:
    return "data: " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n\n"