"""First executable V3 AI tool slice: read-only tools over the existing DataPort.

This module deliberately has no database schema, provider adapter or HTTP route.
Callers must pass an explicit per-call allowlist; an empty grant allows nothing.
Write tools, approvals, persisted audit records and undo belong to the next
design slice and are not pretended to exist here.
"""
from __future__ import annotations

from collections.abc import Iterable
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy.exc import SQLAlchemyError

from app.v2.contracts import NoteId, NoteRead, Sort, TagRead
from app.v2.dataport import DataPortError, InvalidReferenceError, NotFoundError, SqlAlchemyDataPort

DEFAULT_SEARCH_LIMIT = 10
MAX_SEARCH_LIMIT = 20
DEFAULT_NOTE_TEXT_LIMIT = 12_000
MAX_NOTE_TEXT_LIMIT = 20_000
EXCERPT_MAX_CHARS = 240

READ_ONLY_TOOL_NAMES: frozenset[str] = frozenset({"search_notes", "get_note", "list_tags"})
_TOOL_ORDER = ("search_notes", "get_note", "list_tags")


class ToolRisk(str, Enum):
    READ = "read"
    WRITE = "write"
    DESTRUCTIVE = "destructive"


class _Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class SearchNotesArguments(_Arguments):
    query: str | None = Field(default=None, min_length=1, max_length=200)
    tag_id: NoteId | None = None
    favorite: bool | None = None
    limit: int = Field(default=DEFAULT_SEARCH_LIMIT, ge=1, le=MAX_SEARCH_LIMIT)
    sort: Sort = "updated"


class GetNoteArguments(_Arguments):
    note_id: NoteId
    text_offset: int = Field(default=0, ge=0, le=1_000_000)
    text_limit: int = Field(default=DEFAULT_NOTE_TEXT_LIMIT, ge=1, le=MAX_NOTE_TEXT_LIMIT)


class ListTagsArguments(_Arguments):
    pass


_ARGUMENT_MODELS: dict[str, type[BaseModel]] = {
    "search_notes": SearchNotesArguments,
    "get_note": GetNoteArguments,
    "list_tags": ListTagsArguments,
}


class ToolDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=600)
    parameters: dict[str, Any]
    risk: ToolRisk
    requires_confirmation: bool

    def for_openai(self) -> dict[str, Any]:
        """Return an OpenAI-compatible function-tool definition."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolCallRequest(BaseModel):
    """Shape of one model-proposed tool call; arguments are never trusted."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolErrorInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=300)


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    tool: str = Field(min_length=1, max_length=64)
    result: dict[str, Any] | None = None
    error: ToolErrorInfo | None = None

    @model_validator(mode="after")
    def _consistent_outcome(self) -> "ToolResult":
        if self.ok and (self.result is None or self.error is not None):
            raise ValueError("success requires only result")
        if not self.ok and (self.result is not None or self.error is None):
            raise ValueError("failure requires only error")
        return self

    def to_model_content(self) -> str:
        """Serialize the safe result for a future tool-role model message."""
        return self.model_dump_json(exclude_none=True)


def _definition(name: str, description: str, risk: ToolRisk = ToolRisk.READ) -> ToolDefinition:
    return ToolDefinition(
        name=name,
        description=description,
        parameters=_ARGUMENT_MODELS[name].model_json_schema(),
        risk=risk,
        requires_confirmation=False,
    )


_DEFINITIONS: dict[str, ToolDefinition] = {
    "search_notes": _definition(
        "search_notes",
        "在当前用户未移入回收站的笔记中搜索标题与正文。无 query 时返回最近更新笔记；只返回摘要和元数据，读取正文请调用 get_note。",
    ),
    "get_note": _definition(
        "get_note",
        "按笔记 ID 读取元数据与正文纯文本分段。默认最多 12000 字符；长文可用 text_offset/text_limit 续读。只读正常笔记，不返回回收站、HTML 或附件二进制。",
    ),
    "list_tags": _definition(
        "list_tags",
        "列出全部标签的 id、名称和颜色，用于 search_notes 的 tag_id 过滤。",
    ),
}


def _grant(allowed_tools: Iterable[str]) -> frozenset[str]:
    if isinstance(allowed_tools, str):
        raise TypeError("allowed_tools must be a collection of tool names, not a string")
    grant = frozenset(allowed_tools)
    unknown = grant.difference(_DEFINITIONS)
    if unknown:
        raise ValueError("unknown tool in allowlist: " + ", ".join(sorted(unknown)))
    return grant


def _failure(tool: str, code: str, message: str) -> ToolResult:
    return ToolResult(tool=tool, ok=False, error=ToolErrorInfo(code=code, message=message))


def _tag_summary(tag: TagRead) -> dict[str, str]:
    return {"id": tag.id, "name": tag.name, "color": tag.color}


def _excerpt(content_text: str, query: str | None) -> str:
    compact = " ".join(content_text.split())
    if len(compact) <= EXCERPT_MAX_CHARS:
        return compact
    start = 0
    if query:
        hit = compact.casefold().find(query.casefold())
        if hit >= 0:
            start = max(0, hit - EXCERPT_MAX_CHARS // 3)
            start = min(start, max(0, len(compact) - EXCERPT_MAX_CHARS))
    end = min(len(compact), start + EXCERPT_MAX_CHARS)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(compact) else ""
    return prefix + compact[start:end] + suffix


class NoteToolService:
    """Execute explicitly granted note tools through SqlAlchemyDataPort."""

    def __init__(self, port: SqlAlchemyDataPort) -> None:
        self._port = port

    def definitions(self, *, allowed_tools: Iterable[str]) -> list[ToolDefinition]:
        grant = _grant(allowed_tools)
        return [
            _DEFINITIONS[name].model_copy(deep=True)
            for name in _TOOL_ORDER
            if name in grant
        ]

    def execute(self, name: str, arguments: Any, *, allowed_tools: Iterable[str]) -> ToolResult:
        grant = _grant(allowed_tools)
        if not isinstance(name, str) or name not in _DEFINITIONS:
            return _failure("unknown", "tool_not_found", "没有这个工具。")
        if name not in grant:
            return _failure(name, "tool_not_allowed", "当前授权范围不包含此工具。")
        if not isinstance(arguments, dict):
            return _failure(name, "invalid_arguments", "工具参数必须是 JSON 对象。")
        try:
            payload = _ARGUMENT_MODELS[name].model_validate(arguments)
        except ValidationError:
            return _failure(name, "invalid_arguments", "工具参数不符合 schema，请检查字段名、类型和范围。")
        try:
            if name == "search_notes":
                result = self._search(payload)
            elif name == "get_note":
                result = self._get_note(payload)
            else:
                result = self._list_tags()
        except NotFoundError:
            return _failure(name, "note_not_found", "未找到可读取的有效笔记。")
        except InvalidReferenceError:
            return _failure(name, "invalid_reference", "引用的标签不存在。")
        except DataPortError:
            return _failure(name, "storage_error", "笔记服务暂时不可用，请稍后重试。")
        except SQLAlchemyError:
            return _failure(name, "storage_error", "笔记服务暂时不可用，请稍后重试。")
        return ToolResult(tool=name, ok=True, result=result)

    def _search(self, payload: SearchNotesArguments) -> dict[str, Any]:
        page = self._port.list_notes(
            query=payload.query,
            tag_id=payload.tag_id,
            favorite=payload.favorite,
            trashed=False,
            page=1,
            page_size=payload.limit,
            sort=payload.sort,
        )
        items = [
            {
                "id": note.id,
                "title": note.title,
                "excerpt": _excerpt(note.content_text, payload.query),
                "category": note.category,
                "tags": [_tag_summary(tag) for tag in note.tags],
                "is_favorite": note.is_favorite,
                "attachment_count": len(note.attachments),
                "updated_at": note.updated_at,
                "revision": note.revision,
            }
            for note in page.items
        ]
        return {
            "items": items,
            "total": page.total,
            "returned": len(items),
            "has_more": page.total > len(items),
        }

    def _get_note(self, payload: GetNoteArguments) -> dict[str, Any]:
        note: NoteRead = self._port.get_note(payload.note_id)
        if note.is_trashed:
            raise NotFoundError("trashed notes are outside active read scope")
        content = note.content_text
        total = len(content)
        start = min(payload.text_offset, total)
        end = min(total, start + payload.text_limit)
        return {
            "id": note.id,
            "title": note.title,
            "content_text": content[start:end],
            "content_length": total,
            "text_offset": start,
            "next_offset": end if end < total else None,
            "has_more": end < total,
            "category": note.category,
            "tags": [_tag_summary(tag) for tag in note.tags],
            "is_favorite": note.is_favorite,
            "attachments": [
                {
                    "id": attachment.id,
                    "name": attachment.original_name,
                    "mime": attachment.mime,
                    "size": attachment.size,
                    "kind": attachment.kind,
                }
                for attachment in note.attachments
            ],
            "created_at": note.created_at,
            "updated_at": note.updated_at,
            "revision": note.revision,
        }

    def _list_tags(self) -> dict[str, Any]:
        tags = self._port.list_tags()
        return {"items": [_tag_summary(tag) for tag in tags], "total": len(tags)}
