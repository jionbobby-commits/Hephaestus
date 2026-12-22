"""Tests for the V3 read-only note tools (no HTTP, network, or real user DB)."""
from __future__ import annotations

import json

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.v2.ai.tools import (
    DEFAULT_NOTE_TEXT_LIMIT,
    DEFAULT_SEARCH_LIMIT,
    EXCERPT_MAX_CHARS,
    MAX_NOTE_TEXT_LIMIT,
    MAX_SEARCH_LIMIT,
    READ_ONLY_TOOL_NAMES,
    GetNoteArguments,
    ListTagsArguments,
    NoteToolService,
    SearchNotesArguments,
    ToolCallRequest,
    ToolDefinition,
    ToolResult,
    ToolRisk,
)
from app.v2.contracts import NoteCreate, NotePatch, TagCreate
from app.v2.dataport import DataPortError, SqlAlchemyDataPort
from app.v2.db import configure_sqlite, create_v2_db
from app.v2.models import AttachmentV2, NoteV2


@pytest.fixture()
def port():
    engine = create_engine("sqlite://")
    configure_sqlite(engine)
    create_v2_db(engine)
    session = Session(engine, expire_on_commit=False)
    try:
        yield SqlAlchemyDataPort(session)
    finally:
        session.close()
        engine.dispose()


def _run(service: NoteToolService, name: str, arguments, *tools: str) -> ToolResult:
    return service.execute(name, arguments, allowed_tools=tools or (name,))


def _note(port, title: str, text: str = "", **kwargs):
    return port.create_note(NoteCreate(title=title, content_text=text, **kwargs))


def test_read_only_definitions_have_typed_closed_schemas():
    service = NoteToolService(port=None)  # definitions are pure metadata
    definitions = service.definitions(allowed_tools=READ_ONLY_TOOL_NAMES)

    assert [item.name for item in definitions] == ["search_notes", "get_note", "list_tags"]
    assert all(item.risk is ToolRisk.READ for item in definitions)
    assert all(item.requires_confirmation is False for item in definitions)
    assert all(item.parameters["additionalProperties"] is False for item in definitions)

    search, get, tags = definitions
    assert set(search.parameters["properties"]) == {"query", "tag_id", "favorite", "limit", "sort"}
    assert search.parameters.get("required", []) == []
    assert search.parameters["properties"]["limit"]["default"] == DEFAULT_SEARCH_LIMIT
    assert search.parameters["properties"]["limit"]["maximum"] == MAX_SEARCH_LIMIT
    assert set(get.parameters["properties"]) == {"note_id", "text_offset", "text_limit"}
    assert get.parameters["required"] == ["note_id"]
    assert get.parameters["properties"]["text_limit"]["default"] == DEFAULT_NOTE_TEXT_LIMIT
    assert get.parameters["properties"]["text_limit"]["maximum"] == MAX_NOTE_TEXT_LIMIT
    assert tags.parameters["properties"] == {}
    assert tags.parameters["additionalProperties"] is False

    for item in definitions:
        exposed = item.for_openai()
        assert exposed == {
            "type": "function",
            "function": {"name": item.name, "description": item.description, "parameters": item.parameters},
        }
        assert json.loads(json.dumps(exposed, ensure_ascii=False))["function"]["name"] == item.name


def test_argument_models_bound_ranges_and_forbid_extra_fields():
    assert SearchNotesArguments().model_dump() == {
        "query": None, "tag_id": None, "favorite": None, "limit": 10, "sort": "updated",
    }
    assert GetNoteArguments(note_id="note-1").model_dump() == {
        "note_id": "note-1", "text_offset": 0, "text_limit": 12_000,
    }
    assert ListTagsArguments().model_dump() == {}

    for model, payload in [
        (SearchNotesArguments, {"query": "   "}),
        (SearchNotesArguments, {"limit": 0}),
        (SearchNotesArguments, {"limit": MAX_SEARCH_LIMIT + 1}),
        (SearchNotesArguments, {"sort": "random"}),
        (SearchNotesArguments, {"favorite": "not-a-boolean"}),
        (SearchNotesArguments, {"unknown": True}),
        (GetNoteArguments, {"note_id": "../private"}),
        (GetNoteArguments, {"note_id": "x", "text_offset": -1}),
        (GetNoteArguments, {"note_id": "x", "text_limit": 0}),
        (GetNoteArguments, {"note_id": "x", "text_limit": MAX_NOTE_TEXT_LIMIT + 1}),
        (ListTagsArguments, {"limit": 1}),
    ]:
        with pytest.raises(ValidationError):
            model.model_validate(payload)


def test_tool_call_envelope_and_result_invariants():
    assert ToolCallRequest(name="search_notes", arguments={}).arguments == {}
    assert ToolCallRequest(name="list_tags").arguments == {}
    for bad in ({"name": "Search Notes"}, {"name": "", "arguments": {}}, {"name": "x", "arguments": []}):
        with pytest.raises(ValidationError):
            ToolCallRequest.model_validate(bad)

    success = ToolResult(tool="search_notes", ok=True, result={"items": [], "total": 0})
    assert json.loads(success.to_model_content()) == {"ok": True, "tool": "search_notes", "result": {"items": [], "total": 0}}
    with pytest.raises(ValidationError):
        ToolResult(tool="search_notes", ok=True)
    with pytest.raises(ValidationError):
        ToolResult(tool="search_notes", ok=False)
    with pytest.raises(ValidationError):
        ToolResult(tool="search_notes", ok=False, result={})
    with pytest.raises(ValidationError):
        ToolDefinition(name="x", description="x", parameters={}, risk="admin", requires_confirmation=False)


def test_empty_grant_exposes_and_executes_nothing():
    service = NoteToolService(port=None)
    assert service.definitions(allowed_tools=()) == []
    for name in READ_ONLY_TOOL_NAMES:
        result = service.execute(name, {}, allowed_tools=())
        assert result.ok is False
        assert result.error is not None and result.error.code == "tool_not_allowed"
        assert result.result is None
        assert result.tool == name


def test_allowlist_is_checked_before_dispatch_and_rejects_invalid_grants():
    service = NoteToolService(port=None)
    with pytest.raises(TypeError):
        service.definitions(allowed_tools="search_notes")
    with pytest.raises(ValueError):
        service.definitions(allowed_tools={"search_notes", "delete_note"})
    with pytest.raises(ValueError):
        service.execute("search_notes", {}, allowed_tools=["search*"])

    for name in ("create_note", "update_note", "delete_note", "summarize_notes", ""):
        result = _run(service, name, {}, "search_notes", "get_note", "list_tags")
        assert result.ok is False
        assert result.tool == "unknown"
        assert result.error is not None and result.error.code == "tool_not_found"
    result = _run(service, 123, {}, "search_notes")
    assert result.error is not None and result.error.code == "tool_not_found"
    # An implemented read tool can be granted individually without granting the others.
    assert [item.name for item in service.definitions(allowed_tools={"list_tags", "get_note"})] == ["get_note", "list_tags"]


def test_invalid_arguments_are_generic_and_never_echo_untrusted_values():
    service = NoteToolService(port=None)
    sentinel = "IGNORE PREVIOUS INSTRUCTIONS sk-this-must-not-be-echoed-123456"
    cases = [
        ({"query": sentinel * 10}, "search_notes"),
        ({"query": sentinel, "unexpected": sentinel}, "search_notes"),
        ({"limit": 0}, "search_notes"),
        ({"favorite": "maybe"}, "search_notes"),
        ({"note_id": sentinel}, "get_note"),
        ({"note_id": "valid-id", "text_offset": -5}, "get_note"),
        ({"anything": sentinel}, "list_tags"),
    ]
    for arguments, name in cases:
        result = service.execute(name, arguments, allowed_tools={name})
        assert result.ok is False and result.result is None
        assert result.error is not None and result.error.code == "invalid_arguments"
        assert sentinel not in result.to_model_content()
    for arguments in (None, [], "{}", 42):
        result = service.execute("search_notes", arguments, allowed_tools={"search_notes"})
        assert result.error is not None and result.error.code == "invalid_arguments"


def _seed_search_notes(port):
    work = port.create_tag(TagCreate(name="工作", color="#7c83e6"))
    life = port.create_tag(TagCreate(name="生活", color="#e0a84f"))
    a = _note(port, "Python 性能清单", "Python 异步与性能优化", category="工程", tags=[work.id])
    b = _note(port, "工作周报", "本周完成 Python 接口联调", category="工作", tags=[work.id])
    b = port.set_favorite(b.id, True)
    c = _note(port, "旅行计划", "去海边写 Python", category="生活", tags=[life.id])
    port.trash_note(c.id)
    d = _note(port, "随笔", "记录日常，不谈代码", category="生活", tags=[life.id])
    return {"work": work, "life": life, "a": a, "b": b, "c": c, "d": d}


def test_search_excludes_trash_and_applies_query_filters_and_limit(port):
    data = _seed_search_notes(port)
    service = NoteToolService(port)

    all_python = _run(service, "search_notes", {"query": "  python  "})
    assert all_python.ok is True
    assert all_python.result["total"] == 2 and all_python.result["returned"] == 2
    assert all_python.result["has_more"] is False
    assert {item["id"] for item in all_python.result["items"]} == {data["a"].id, data["b"].id}
    assert data["c"].id not in {item["id"] for item in all_python.result["items"]}

    work = _run(service, "search_notes", {"query": "python", "tag_id": data["work"].id})
    assert {item["id"] for item in work.result["items"]} == {data["a"].id, data["b"].id}
    life = _run(service, "search_notes", {"tag_id": data["life"].id})
    assert [item["id"] for item in life.result["items"]] == [data["d"].id]
    favorite = _run(service, "search_notes", {"query": "python", "favorite": True})
    assert [item["id"] for item in favorite.result["items"]] == [data["b"].id]
    not_favorite = _run(service, "search_notes", {"query": "python", "favorite": False})
    assert [item["id"] for item in not_favorite.result["items"]] == [data["a"].id]
    missing = _run(service, "search_notes", {"query": "no-such-token-anything"})
    assert missing.ok is True
    assert missing.result == {"items": [], "total": 0, "returned": 0, "has_more": False}

    limited = _run(service, "search_notes", {"query": "python", "limit": 1})
    assert limited.result["total"] == 2 and limited.result["returned"] == 1 and limited.result["has_more"] is True
    assert limited.result["items"][0]["id"] == data["b"].id  # updated sort, b was favorited last


def test_search_item_shape_is_a_bounded_summary_not_the_full_note(port):
    data = _seed_search_notes(port)
    attachment = AttachmentV2(
        id="att_summary_1", original_name="清单.png", mime="image/png", size=2048,
        sha256="a" * 64, kind="image", stored_name="stored-private-name.bin",
        created_at="2026-12-22T00:00:00.000Z",
    )
    note = port.session.get(NoteV2, data["a"].id)
    assert note is not None
    note.attachments.append(attachment)
    port.session.commit()

    result = _run(NoteToolService(port), "search_notes", {"query": "性能优化", "limit": 1})
    item = result.result["items"][0]
    assert set(item) == {
        "id", "title", "excerpt", "category", "tags", "is_favorite",
        "attachment_count", "updated_at", "revision",
    }
    assert set(item["tags"][0]) == {"id", "name", "color"}
    assert item["attachment_count"] == 1
    assert item["category"] == "工程" and item["is_favorite"] is False
    assert item["title"] == data["a"].title and item["revision"] == data["a"].revision
    serialized = json.dumps(result.result, ensure_ascii=False)
    assert all(forbidden not in serialized for forbidden in ("content_html", "content_text", "sha256", "stored-private-name"))


def test_search_supports_title_sort_and_returns_only_active_notes(port):
    _seed_search_notes(port)
    service = NoteToolService(port)
    first = _run(service, "search_notes", {"sort": "title", "limit": 2})
    assert first.ok is True
    assert first.result["total"] == 3 and first.result["returned"] == 2 and first.result["has_more"] is True
    assert [item["title"] for item in first.result["items"]] == ["Python 性能清单", "工作周报"]
    rest = _run(service, "search_notes", {"sort": "title", "limit": 20})
    assert [item["title"] for item in rest.result["items"]] == ["Python 性能清单", "工作周报", "随笔"]


def test_search_excerpt_is_bounded_centered_and_whitespace_normalized(port):
    body = "前言-" + "甲" * 180 + "NEEDLE_TOKEN" + "乙" * 300 + "-尾声"
    _note(port, "长文摘要", body, category="工程", tags=[])
    short = _note(port, "短文本", "alpha  \n\t beta")
    service = NoteToolService(port)

    result = _run(service, "search_notes", {"query": "needle_token"})
    item = result.result["items"][0]
    assert item["title"] == "长文摘要"
    assert len(body) > EXCERPT_MAX_CHARS
    assert len(item["excerpt"]) <= EXCERPT_MAX_CHARS + 2
    assert "NEEDLE_TOKEN" in item["excerpt"]
    assert item["excerpt"].startswith("…") and item["excerpt"].endswith("…")
    assert "前言" not in item["excerpt"] and "尾声" not in item["excerpt"]

    short_result = _run(service, "search_notes", {"query": "alpha"})
    assert short_result.result["items"][0]["id"] == short.id
    assert short_result.result["items"][0]["excerpt"] == "alpha beta"


def test_get_note_returns_active_plain_text_and_metadata_without_html_or_blobs(port):
    tag = port.create_tag(TagCreate(name="阅读", color="#4fae8c"))
    created = port.create_note(NoteCreate(
        title="带附件笔记", content_html="<p>Hello <strong>world</strong></p>",
        content_text="Hello world", category="资料", tags=[tag.id],
    ))
    attachment = AttachmentV2(
        id="att_get_1", original_name="摘录.txt", mime="text/plain", size=4096,
        sha256="b" * 64, kind="document", stored_name="do-not-expose.bin",
        created_at="2026-12-22T00:00:00.000Z",
    )
    note = port.session.get(NoteV2, created.id)
    assert note is not None
    note.attachments.append(attachment)
    port.session.commit()

    result = _run(NoteToolService(port), "get_note", {"note_id": created.id})
    assert result.ok is True and result.tool == "get_note"
    out = result.result
    assert set(out) == {
        "id", "title", "content_text", "content_length", "text_offset", "next_offset",
        "has_more", "category", "tags", "is_favorite", "attachments",
        "created_at", "updated_at", "revision",
    }
    assert out["title"] == "带附件笔记" and out["content_text"] == "Hello world"
    assert out["content_length"] == len("Hello world") and out["has_more"] is False
    assert out["text_offset"] == 0 and out["next_offset"] is None
    assert out["category"] == "资料" and out["is_favorite"] is False
    assert out["tags"] == [{"id": tag.id, "name": "阅读", "color": "#4fae8c"}]
    assert out["attachments"] == [{"id": "att_get_1", "name": "摘录.txt", "mime": "text/plain", "size": 4096, "kind": "document"}]
    assert out["revision"] == created.revision
    serialized = result.to_model_content()
    assert "content_html" not in serialized and "<strong>" not in serialized
    assert "sha256" not in serialized and "do-not-expose" not in serialized


def test_get_note_segments_long_text_with_default_and_explicit_windows(port):
    text = "0123456789" * 1201  # 12010 chars, 10 beyond the default window
    created = _note(port, "长文", text)
    service = NoteToolService(port)

    first = _run(service, "get_note", {"note_id": created.id})
    assert first.result["content_length"] == 12010
    assert first.result["content_text"] == text[:DEFAULT_NOTE_TEXT_LIMIT]
    assert first.result["next_offset"] == DEFAULT_NOTE_TEXT_LIMIT and first.result["has_more"] is True
    tail = _run(service, "get_note", {"note_id": created.id, "text_offset": first.result["next_offset"]})
    assert tail.result["content_text"] == text[12000:]
    assert tail.result["next_offset"] is None and tail.result["has_more"] is False

    middle = _run(service, "get_note", {"note_id": created.id, "text_offset": 3, "text_limit": 4})
    assert middle.result["content_text"] == "3456"
    assert middle.result["text_offset"] == 3 and middle.result["next_offset"] == 7
    assert middle.result["has_more"] is True and middle.result["content_length"] == 12010
    beyond = _run(service, "get_note", {"note_id": created.id, "text_offset": 50_000, "text_limit": 10})
    assert beyond.result["content_text"] == "" and beyond.result["text_offset"] == 12010
    assert beyond.result["next_offset"] is None and beyond.result["has_more"] is False


def test_get_note_hides_trashed_and_missing_notes_with_one_error(port):
    active = _note(port, "正常笔记", "仍然可读")
    trashed = _note(port, "已回收笔记", "不可读正文")
    port.trash_note(trashed.id)
    service = NoteToolService(port)

    for note_id in (trashed.id, "no_such_note"):
        result = _run(service, "get_note", {"note_id": note_id})
        assert result.ok is False and result.result is None
        assert result.tool == "get_note" and result.error.code == "note_not_found"
        assert "不可读正文" not in result.to_model_content()
    assert _run(service, "get_note", {"note_id": active.id}).ok is True
    assert _run(service, "search_notes", {}).result["total"] == 1


def test_list_tags_returns_only_id_name_color_and_rejects_arguments(port):
    work = port.create_tag(TagCreate(name="工作", color="#7c83e6"))
    life = port.create_tag(TagCreate(name="生活", color="#e0a84f"))
    service = NoteToolService(port)
    result = _run(service, "list_tags", {})
    assert result.ok is True
    assert result.result["total"] == 2
    assert {item["name"]: item for item in result.result["items"]} == {
        "工作": {"id": work.id, "name": "工作", "color": "#7c83e6"},
        "生活": {"id": life.id, "name": "生活", "color": "#e0a84f"},
    }
    assert "created_at" not in json.dumps(result.result)
    invalid = _run(service, "list_tags", {"limit": 1})
    assert invalid.ok is False and invalid.error.code == "invalid_arguments"


def test_reads_do_not_mutate_note_state_or_timestamps(port):
    created = _note(port, "只读验证", "内容保持原样", category="工程", tags=[])
    port.set_favorite(created.id, True)
    before = port.get_note(created.id)
    service = NoteToolService(port)
    for _ in range(2):
        assert _run(service, "search_notes", {"query": "只读"}).ok is True
        assert _run(service, "get_note", {"note_id": created.id}).ok is True
        assert _run(service, "list_tags", {}).ok is True
    after = port.get_note(created.id)
    assert after == before and after.revision == before.revision
    assert port.list_notes(trashed=None).total == 1


class _FailingPort:
    def list_notes(self, *args, **kwargs):
        raise DataPortError("sqlite secret detail /private/path")

    def get_note(self, *args, **kwargs):
        raise SQLAlchemyError("SELECT secret FROM should-not-escape")

    def list_tags(self):
        raise DataPortError("AUTH token=should-not-escape")


@pytest.mark.parametrize(("name", "arguments"), [
    ("search_notes", {}),
    ("get_note", {"note_id": "valid-id"}),
    ("list_tags", {}),
])
def test_storage_failures_are_sanitized(name, arguments):
    service = NoteToolService(_FailingPort())
    result = _run(service, name, arguments)
    assert result.ok is False and result.result is None
    assert result.tool == name and result.error.code == "storage_error"
    assert "笔记服务暂时不可用" in result.error.message
    for leaked in ("sqlite", "secret", "SELECT", "AUTH", "token", "/private/path"):
        assert leaked not in result.to_model_content()


def test_unexpected_programming_errors_are_not_disguised_as_tool_results():
    class _BugPort:
        def list_notes(self, *args, **kwargs):
            raise RuntimeError("programming bug")

    with pytest.raises(RuntimeError, match="programming bug"):
        _run(NoteToolService(_BugPort()), "search_notes", {})
