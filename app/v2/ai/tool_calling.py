"""Bounded, read-only model tool loop (no persistence, no write tools).

The ChatService supplies the conversation context and persists only the final
assistant message. This module owns per-request grants, provider tool rounds,
argument validation through NoteToolService and safe progress events. It never
sends provider secrets, raw exceptions or full note text in progress events.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, replace
from typing import Any, Iterable, Iterator

from app.v2.ai.adapters import ProviderMessage, ProviderToolCall, ResolvedProvider
from app.v2.ai.errors import AIError
from app.v2.ai.tools import (
    READ_ONLY_TOOL_NAMES, NoteToolService, ToolErrorInfo, ToolResult,
)
from app.v2.contracts import AIChatMessage, AIChatUsage

logger = logging.getLogger("hephaestus.ai.tools.loop")

# Hard limits cover every request. Tests inject a smaller ToolLoopBudget.
MAX_TOOL_ROUNDS = 4
MAX_TOOL_CALLS_PER_ROUND = 4
MAX_TOOL_RESULT_CHARS = 16_000
MAX_TOOL_CONTEXT_CHARS = 64_000
TOOL_TOTAL_TIMEOUT_SECONDS = 30.0


@dataclass(frozen=True)
class ToolLoopBudget:
    max_rounds: int = MAX_TOOL_ROUNDS
    max_calls_per_round: int = MAX_TOOL_CALLS_PER_ROUND
    max_result_chars: int = MAX_TOOL_RESULT_CHARS
    max_context_chars: int = MAX_TOOL_CONTEXT_CHARS
    timeout_seconds: float = TOOL_TOTAL_TIMEOUT_SECONDS

    def __post_init__(self) -> None:
        if min(self.max_rounds, self.max_calls_per_round, self.max_result_chars, self.max_context_chars) < 1 or self.timeout_seconds <= 0:
            raise ValueError("tool loop budget values must be positive")


@dataclass
class ToolLoopResult:
    content: str
    finish_reason: str | None
    usage: AIChatUsage | None
    rounds: int
    calls: int


class ToolLoopCancelled(Exception):
    """The registered generation was stopped at a loop boundary."""


_TOOL_LABELS = {
    "search_notes": "正在搜索笔记",
    "get_note": "正在读取笔记",
    "list_tags": "正在查看标签",
}
_SAFE_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def _failure(tool: str, code: str, message: str) -> ToolResult:
    return ToolResult(tool=tool, ok=False, error=ToolErrorInfo(code=code, message=message))


def _check_cancel(cancel_event) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise ToolLoopCancelled()


def _arguments_json(arguments: dict[str, Any]) -> str:
    return json.dumps(arguments, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _context_chars(messages: list[ProviderMessage], system_prompt: str | None, tools: list[dict[str, Any]]) -> int:
    total = len(system_prompt or "") + len(json.dumps(tools, ensure_ascii=False, separators=(",", ":")))
    for message in messages:
        total += len(message.role) + len(message.content) + len(message.tool_call_id or "") + len(message.tool_name or "")
        for call in message.tool_calls:
            total += len(call.id) + len(call.name) + len(_arguments_json(call.arguments))
    return total


def _combine_usage(total: AIChatUsage | None, addition: AIChatUsage | None) -> AIChatUsage | None:
    if addition is None:
        return total
    if total is None:
        return addition
    def add(left: int | None, right: int | None) -> int | None:
        if left is None and right is None:
            return None
        return (left or 0) + (right or 0)
    return AIChatUsage(
        prompt_tokens=add(total.prompt_tokens, addition.prompt_tokens),
        completion_tokens=add(total.completion_tokens, addition.completion_tokens),
        total_tokens=add(total.total_tokens, addition.total_tokens),
    )


def _safe_tool_name(name: str) -> str:
    return name if name in READ_ONLY_TOOL_NAMES else "unknown"


def _summary(result: ToolResult) -> str:
    if not result.ok:
        return result.error.message if result.error is not None else "工具执行失败"
    payload = result.result or {}
    if result.tool == "search_notes":
        total = payload.get("total", 0)
        returned = payload.get("returned", 0)
        if isinstance(total, int) and isinstance(returned, int) and total > returned:
            return f"找到 {total} 条笔记，本次返回 {returned} 条"
        return f"找到 {total} 条笔记"
    if result.tool == "get_note":
        title = " ".join(str(payload.get("title") or "").split())[:60]
        return f"已读取《{title}》" if title else "已读取笔记"
    if result.tool == "list_tags":
        return "找到 %s 个标签" % payload.get("total", 0)
    return "工具调用完成"


def _result_event(result: ToolResult) -> dict[str, Any]:
    event: dict[str, Any] = {
        "type": "tool_result", "tool": result.tool, "ok": result.ok,
        "summary": _summary(result),
    }
    if result.error is not None:
        event["error_code"] = result.error.code
    return event


def run_tool_loop(
    *,
    adapter,
    provider: ResolvedProvider,
    messages: Iterable[AIChatMessage | ProviderMessage],
    system_prompt: str | None,
    allowed_tools: Iterable[str],
    tool_service: NoteToolService,
    cancel_event=None,
    budget: ToolLoopBudget | None = None,
) -> Iterator[dict[str, Any]]:
    """Run until a final answer, raising AIError / ToolLoopCancelled on failure.

    Progress dictionaries contain only closed tool names, counts and bounded
    titles/safe messages. The last yielded event is internal type tool_answer.
    """
    if isinstance(allowed_tools, str):
        raise ValueError("allowed_tools must be a collection, not a string")
    grant = tuple(dict.fromkeys(allowed_tools))
    if not grant or any(name not in READ_ONLY_TOOL_NAMES for name in grant):
        raise ValueError("tool loop requires an explicit non-empty read-only grant")
    limits = budget or ToolLoopBudget()
    definitions = tool_service.definitions(allowed_tools=grant)
    schemas = [definition.for_openai() for definition in definitions]
    if not schemas:
        raise ValueError("no explicitly granted tool definitions are available")
    history: list[ProviderMessage] = []
    for message in messages:
        if isinstance(message, ProviderMessage):
            history.append(replace(message, tool_calls=tuple(message.tool_calls)))
        else:
            history.append(ProviderMessage(role=message.role, content=message.content))
    deadline = time.monotonic() + limits.timeout_seconds
    rounds = 0
    calls_attempted = 0
    usage_total: AIChatUsage | None = None
    seen: set[str] = set()

    while True:
        _check_cancel(cancel_event)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AIError(
                "timeout", f"AI 工具调用总超时（{limits.timeout_seconds:g} 秒）",
                status_code=504, provider_id=provider.id, retryable=True,
            )
        if _context_chars(history, system_prompt, schemas) > limits.max_context_chars:
            raise AIError(
                "context_budget_exceeded",
                "AI 工具调用的上下文超过长度上限，请缩小问题范围、减少读取的正文长度，或关闭只读工具后重试",
                status_code=422, provider_id=provider.id,
            )
        # A single round cannot outlive the overall loop deadline. Adapter
        # timeouts are mapped to the existing safe timeout error.
        per_call_timeout = min(float(provider.params.timeout_seconds), remaining)
        round_provider = replace(
            provider, params=provider.params.model_copy(update={"timeout_seconds": max(0.01, per_call_timeout)}),
        )
        outcome = adapter.chat_with_tools(round_provider, history, system_prompt, schemas)
        _check_cancel(cancel_event)
        # The adapter timeout bounds one HTTP call. Re-check the whole-loop
        # deadline before trusting its answer or executing proposed tools.
        if time.monotonic() >= deadline:
            raise AIError(
                "timeout", f"AI 工具调用总超时（{limits.timeout_seconds:g} 秒）",
                status_code=504, provider_id=provider.id, retryable=True,
            )
        usage_total = _combine_usage(usage_total, outcome.usage)
        if not outcome.tool_calls:
            if not outcome.content.strip():
                raise AIError("invalid_provider_response", "模型返回了空内容", status_code=502, provider_id=provider.id)
            yield {
                "type": "tool_answer",
                "result": ToolLoopResult(
                    content=outcome.content, finish_reason=outcome.finish_reason,
                    usage=usage_total, rounds=rounds, calls=calls_attempted,
                ),
            }
            return
        rounds += 1
        if rounds > limits.max_rounds:
            raise AIError(
                "tool_round_limit",
                f"AI 工具调用达到最大轮数（{limits.max_rounds} 轮），已停止；请缩小问题范围后重试",
                status_code=422, provider_id=provider.id,
            )
        pending: tuple[ProviderToolCall, ...] = tuple(outcome.tool_calls)
        if len(pending) > limits.max_calls_per_round:
            raise AIError(
                "tool_call_limit",
                f"模型单轮请求的工具数量超过上限（{limits.max_calls_per_round} 个），已停止且未执行本轮工具",
                status_code=422, provider_id=provider.id,
            )
        history.append(ProviderMessage(role="assistant", content=outcome.content, tool_calls=pending))
        for call in pending:
            _check_cancel(cancel_event)
            calls_attempted += 1
            safe_name = _safe_tool_name(call.name)
            result: ToolResult
            if call.name not in grant:
                # Never pass an ungranted name to NoteToolService.execute.
                result = (
                    _failure(safe_name, "tool_not_allowed", "当前授权范围不包含此工具。")
                    if call.name in READ_ONLY_TOOL_NAMES
                    else _failure("unknown", "tool_not_found", "没有这个工具。")
                )
            else:
                yield {"type": "tool_start", "tool": call.name, "label": _TOOL_LABELS.get(call.name, "正在调用工具")}
                try:
                    signature = json.dumps(
                        [call.name, call.arguments], ensure_ascii=False, sort_keys=True,
                        separators=(",", ":"), allow_nan=False,
                    )
                except (TypeError, ValueError):
                    signature = None
                if signature is not None and signature in seen:
                    result = _failure(call.name, "duplicate_tool_call", "相同工具和参数已调用过，请使用已有结果。")
                else:
                    if signature is not None:
                        seen.add(signature)
                    if not _SAFE_NAME.fullmatch(call.name):
                        result = _failure("unknown", "tool_not_found", "没有这个工具。")
                    else:
                        try:
                            result = tool_service.execute(call.name, call.arguments, allowed_tools=grant)
                        except Exception as exc:  # noqa: BLE001 - never expose storage errors to the model or UI
                            logger.warning("Read-only tool failed name=%s reason=%s", call.name, type(exc).__name__)
                            result = _failure(safe_name, "tool_execution_failed", "工具执行失败，请稍后重试。")
            content = result.to_model_content()
            if len(content) > limits.max_result_chars:
                result = _failure(
                    result.tool, "tool_result_too_large",
                    "工具结果超过长度上限；请减少查询数量，或缩小 get_note 的 text_limit 后重试。",
                )
                content = result.to_model_content()
            history.append(ProviderMessage(
                role="tool", content=content, tool_call_id=call.id,
                tool_name=call.name if call.name in grant else safe_name,
            ))
            yield _result_event(result)
        _check_cancel(cancel_event)
