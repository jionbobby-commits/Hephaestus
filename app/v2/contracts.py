"""Hephaestus V2 data contracts (B1.1).

These models are the single source of truth for JSON exchanged by the
desktop Python backend, the web frontend and the mobile TypeScript DataPort.
Physical table names live in app/v2/models.py; they are deliberately v2_-prefixed
so the legacy tables and /api/state keep working during migration.
"""
from __future__ import annotations

import html as html_lib
import re
from html.parser import HTMLParser
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)

Locale = Literal["zh-CN", "en", "ja", "es", "fr", "ru", "ar", "fa", "he", "tr"]
Theme = Literal["light", "dark", "system"]
Layout = Literal["list", "grid"]
Sort = Literal["updated", "created", "title"]

NoteId = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]
HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
IsoUtc = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")]


def _contains_persona_secret(value: str) -> bool:
    return bool(
        re.search(r"sk-[A-Za-z0-9_-]{8,}", value)
        or re.search(r"Bearer\s+[A-Za-z0-9._~+/-]{8,}", value, re.IGNORECASE)
        or re.search(r"X-Hephaestus-Capability", value, re.IGNORECASE)
        or re.search(r"-----BEGIN [A-Z ]*PRIVATE KEY-----", value)
    )


# Ordinary settings are not a credential store. These are normalized key
# *names*, including nested forward-compatible settings, never secret values.
_SENSITIVE_SETTING_NAMES = frozenset({
    "apikey", "apisecret", "apisecretkey", "apikeyid", "clientsecret", "secret",
    "secrets", "secretkey", "privatekey", "keyref", "password", "passwd",
    "authorization", "authorizationheader", "authtoken", "accesstoken",
    "refreshtoken", "idtoken", "apitoken", "sessiontoken", "bearertoken",
    "authheader", "accesskey", "accesskeyid", "secretaccesskey", "credential",
    "credentials", "cookie", "cookies", "apitoken", "token",
})
_SENSITIVE_SETTING_SUFFIXES = (
    "apikey", "apisecret", "clientsecret", "secretkey", "privatekey", "keyref",
    "password", "passwd", "accesstoken", "refreshtoken", "authtoken", "idtoken",
    "apitoken", "sessiontoken", "bearertoken", "authheader", "authorizationheader",
    "accesskey", "accesskeyid", "secretaccesskey", "credential", "credentials",
    "cookie", "cookies", "secret",
)


def _normalize_setting_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def is_sensitive_setting_key(value: object) -> bool:
    if not isinstance(value, str):
        return False
    compact = _normalize_setting_name(value)
    return compact in _SENSITIVE_SETTING_NAMES or compact.endswith(_SENSITIVE_SETTING_SUFFIXES)


def contains_setting_secret(value: object, key: str | None = None) -> bool:
    """Detect credential names/shapes anywhere in an ordinary settings value."""
    if key is not None and is_sensitive_setting_key(key):
        return True
    if isinstance(value, str):
        return _contains_persona_secret(value)
    if isinstance(value, dict):
        return any(contains_setting_secret(item, str(item_key)) for item_key, item in value.items())
    if isinstance(value, (list, tuple)):
        return any(contains_setting_secret(item) for item in value)
    return False


def _reject_ordinary_settings_secrets(value: Any) -> Any:
    if isinstance(value, dict) and contains_setting_secret(value):
        raise ValueError("普通设置不保存 API Key、访问令牌、密码或其他凭据；请使用专用的 Provider 密钥管理")
    return value


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def epoch_ms_to_iso(value: int | float) -> str:
    return datetime.fromtimestamp(float(value) / 1000.0, tz=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())


def html_to_text(value: str) -> str:
    """Best-effort plain text for search/accessibility; HTML remains authoritative."""
    if not value:
        return ""
    parser = _TextExtractor()
    try:
        parser.feed(value)
        text = " ".join(parser.parts)
    except Exception:
        text = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


class TagCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=32)
    color: HexColor = "#8b8f94"


class TagUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=32)
    color: HexColor | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> "TagUpdate":
        if not self.model_fields_set:
            raise ValueError("至少需要修改一个字段")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name 不能为 null")
        return self


class TagRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: NoteId
    name: str
    color: str
    created_at: IsoUtc
    updated_at: IsoUtc


class AttachmentRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: NoteId
    original_name: str
    mime: str
    size: int = Field(ge=0)
    sha256: str
    kind: Literal["image", "audio", "document", "other"]
    created_at: IsoUtc


class AttachmentDeleteRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: NoteId
    detached: bool
    deleted: bool
    remaining_links: int = Field(ge=0)


class NoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=120)
    content_html: str = Field(default="", max_length=1_000_000)
    content_text: str = Field(default="", max_length=1_000_000)
    category: str | None = Field(default=None, max_length=30)
    tags: list[NoteId] = Field(default_factory=list, max_length=100)


class NotePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=120)
    content_html: str | None = Field(default=None, max_length=1_000_000)
    content_text: str | None = Field(default=None, max_length=1_000_000)
    category: str | None = Field(default=None, max_length=30)
    tags: list[NoteId] | None = Field(default=None, max_length=100)
    is_favorite: bool | None = None
    revision: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _check(self) -> "NotePatch":
        if not self.model_fields_set:
            raise ValueError("至少需要修改一个字段")
        for name in ("title", "content_html", "content_text"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} 不能为 null")
        return self


class NoteRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: NoteId
    title: str
    content_html: str
    content_text: str
    category: str | None = None
    tags: list[TagRead]
    attachments: list[AttachmentRead]
    is_favorite: bool
    is_trashed: bool
    favorited_at: IsoUtc | None = None
    trashed_at: IsoUtc | None = None
    created_at: IsoUtc
    updated_at: IsoUtc
    revision: int


class NotePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[NoteRead]
    total: int
    page: int
    page_size: int


class FavoriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    favorite: bool


class AppSettings(BaseModel):
    """Public settings object. Extra keys are preserved for forward compatibility."""
    model_config = ConfigDict(extra="allow")
    locale: Locale = "zh-CN"
    theme: Theme = "system"
    layout: Layout = "list"
    sort: Sort = "updated"
    assistant_name: str = Field(default="赫淮斯托斯", min_length=1, max_length=32)
    assistant_style: Literal["professional", "concise", "friendly", "academic", "creative", "custom"] = "friendly"
    response_length: Literal["short", "medium", "long"] = "medium"
    default_model: str | None = Field(default=None, max_length=200)
    assistant_custom_prompt: str | None = Field(default=None, max_length=4_000)

    @model_validator(mode="before")
    @classmethod
    def _no_credentials(cls, value: Any) -> Any:
        return _reject_ordinary_settings_secrets(value)

    @field_validator("assistant_name")
    @classmethod
    def _persona_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("助手名称不能为空")
        if _contains_persona_secret(value):
            raise ValueError("助手名称不能包含秘密信息")
        return value

    @field_validator("assistant_custom_prompt")
    @classmethod
    def _persona_prompt(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if _contains_persona_secret(value):
            raise ValueError("人格提示词不能包含 API Key、Capability Token 或私钥")
        return value


class AppSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="allow")
    locale: Locale | None = None
    theme: Theme | None = None
    layout: Layout | None = None
    sort: Sort | None = None
    assistant_name: str | None = Field(default=None, min_length=1, max_length=32)
    assistant_style: Literal["professional", "concise", "friendly", "academic", "creative", "custom"] | None = None
    response_length: Literal["short", "medium", "long"] | None = None
    default_model: str | None = Field(default=None, max_length=200)
    assistant_custom_prompt: str | None = Field(default=None, max_length=4_000)

    @model_validator(mode="before")
    @classmethod
    def _no_credentials(cls, value: Any) -> Any:
        return _reject_ordinary_settings_secrets(value)

    @field_validator("assistant_name")
    @classmethod
    def _patch_persona_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("助手名称不能为空")
        if _contains_persona_secret(value):
            raise ValueError("助手名称不能包含秘密信息")
        return value

    @field_validator("assistant_custom_prompt")
    @classmethod
    def _patch_persona_prompt(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if _contains_persona_secret(value):
            raise ValueError("人格提示词不能包含 API Key、Capability Token 或私钥")
        return value


AIProviderKind = Literal["ollama", "openai", "anthropic", "gemini", "deepseek", "qwen", "custom"]


class AIProviderParams(BaseModel):
    """Generation limits shared by every provider adapter.

    They are deliberately small and provider-neutral. Adapter-specific knobs
    belong in the adapter, not in the shared JSON contract.
    """
    model_config = ConfigDict(extra="forbid")
    temperature: float = Field(default=0.7, ge=0, le=2)
    max_tokens: int = Field(default=1024, ge=1, le=8192)
    top_p: float = Field(default=1.0, ge=0, le=1)
    timeout_seconds: float = Field(default=30.0, ge=1, le=120)


class AIProviderConfigCreate(BaseModel):
    """Provider configuration; secrets travel only in the create/update body.

    key_ref is accepted for old F2 clients but is ignored: the server owns key
    references and never accepts a caller-supplied secret locator.
    """
    model_config = ConfigDict(extra="forbid")
    kind: AIProviderKind
    label: str = Field(min_length=1, max_length=64)
    base_url: str = Field(min_length=1, max_length=2048)
    model: str = Field(min_length=1, max_length=200)
    key_ref: str | None = Field(default=None, min_length=1, max_length=255, deprecated=True)
    api_key: SecretStr | None = None
    enabled: bool = True
    is_default: bool = False
    params: AIProviderParams = Field(default_factory=AIProviderParams)


class AIProviderConfigUpdate(BaseModel):
    """Partial provider update. Omitted fields stay unchanged."""
    model_config = ConfigDict(extra="forbid")
    kind: AIProviderKind | None = None
    label: str | None = Field(default=None, min_length=1, max_length=64)
    base_url: str | None = Field(default=None, min_length=1, max_length=2048)
    model: str | None = Field(default=None, min_length=1, max_length=200)
    api_key: SecretStr | None = None
    clear_api_key: bool = False
    enabled: bool | None = None
    is_default: bool | None = None
    params: AIProviderParams | None = None

    @model_validator(mode="after")
    def _check(self) -> "AIProviderConfigUpdate":
        if not self.model_fields_set:
            raise ValueError("至少需要修改一个字段")
        if self.api_key is not None and self.clear_api_key:
            raise ValueError("api_key 与 clear_api_key 不能同时使用")
        for name in ("kind", "label", "base_url", "model", "enabled", "is_default", "params"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} 不能为 null")
        return self


class AIProviderConfigRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: NoteId
    kind: AIProviderKind
    label: str
    base_url: str
    model: str
    enabled: bool
    is_default: bool
    params: AIProviderParams
    has_key: bool
    created_at: IsoUtc
    updated_at: IsoUtc


class AIModelInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    size_bytes: int | None = Field(default=None, ge=0)
    modified_at: str | None = None
    details: dict[str, str] = Field(default_factory=dict)


class AIModelList(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: NoteId
    kind: AIProviderKind
    models: list[AIModelInfo]


class AIConnectionTest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    provider_id: NoteId
    kind: AIProviderKind
    model: str
    model_count: int = Field(ge=0)
    latency_ms: int = Field(ge=0)
    message: str


class AIChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)


class AIChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: NoteId
    messages: list[AIChatMessage] = Field(min_length=1, max_length=50)
    system_prompt: str | None = Field(default=None, max_length=20_000)


class AIChatUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class AIChatResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: NoteId
    model: str
    message: AIChatMessage
    finish_reason: str | None = None
    usage: AIChatUsage | None = None
    latency_ms: int = Field(ge=0)


class AIErrorInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    message: str
    provider_id: str | None = None
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class AIErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    error: AIErrorInfo


# ---------- C2 conversations ----------

MessageStatus = Literal["pending", "streaming", "complete", "stopped", "error"]
MessageRole = Literal["user", "assistant", "system"]


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: NoteId
    model: str | None = Field(default=None, min_length=1, max_length=200)
    title: str = Field(default="新对话", min_length=1, max_length=200)
    system_prompt: str | None = Field(default=None, max_length=20_000)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("标题不能为空")
        return value.strip()


class ConversationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    provider_id: NoteId | None = None
    model: str | None = Field(default=None, min_length=1, max_length=200)
    system_prompt: str | None = Field(default=None, max_length=20_000)
    archived: bool | None = None
    revision: int | None = Field(default=None, ge=1)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("标题不能为空")
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def _check(self) -> "ConversationPatch":
        fields = self.model_fields_set - {"revision"}
        if not fields:
            raise ValueError("至少需要修改一个字段")
        for name in ("title", "provider_id", "model", "archived"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} 不能为 null")
        return self


class ConversationRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: NoteId
    title: str
    provider_id: str | None = None
    model: str
    system_prompt: str | None = None
    created_at: IsoUtc
    updated_at: IsoUtc
    archived_at: IsoUtc | None = None
    revision: int = Field(ge=1)
    message_count: int = Field(default=0, ge=0)


class ConversationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ConversationRead]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)


class MessageRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: NoteId
    conversation_id: NoteId
    role: MessageRole
    content: str = Field(default="", max_length=20_000)
    status: MessageStatus
    sequence: int = Field(ge=1)
    client_id: str | None = None
    error_code: str | None = None
    created_at: IsoUtc
    updated_at: IsoUtc
    revision: int = Field(ge=1)


class MessagePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[MessageRead]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)


class ConversationDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation: ConversationRead
    messages: list[MessageRead]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)


ReadOnlyToolName = Literal["search_notes", "get_note", "list_tags"]


class SendMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=20_000)
    client_message_id: str | None = Field(default=None, min_length=1, max_length=64)
    stream: bool = False
    # Per-request authorization. Omission means no tool is exposed or executable.
    allowed_tools: list[ReadOnlyToolName] = Field(default_factory=list, max_length=3)

    @field_validator("content")
    @classmethod
    def _content_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("消息内容不能为空")
        return stripped

    @field_validator("allowed_tools")
    @classmethod
    def _tools_unique(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("allowed_tools 不能包含重复工具")
        return value


class RegenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: NoteId
    stream: bool = False
    allowed_tools: list[ReadOnlyToolName] = Field(default_factory=list, max_length=3)

    @field_validator("allowed_tools")
    @classmethod
    def _tools_unique(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("allowed_tools 不能包含重复工具")
        return value


class StopGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: NoteId | None = None


class StopGenerationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stopped: bool
    message: MessageRead | None = None


class ChatReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation: ConversationRead
    user_message: MessageRead
    assistant_message: MessageRead
    finish_reason: str | None = None
    usage: AIChatUsage | None = None



class SnapshotSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note_count: int
    tag_count: int
    favorite_count: int
    trashed_count: int
    note_tags_count: int
    data_url_count: int
    unknown_note_fields: list[str]
    unknown_tag_fields: list[str]
    source_sha256: str
    source_size: int


def note_to_public(note: Any) -> NoteRead:
    """Map a SQLAlchemy NoteV2 row to its public JSON contract."""
    return NoteRead(
        id=note.id,
        title=note.title,
        content_html=note.content_html or "",
        content_text=note.content_text or "",
        category=note.category,
        tags=[TagRead.model_validate({
            "id": t.id, "name": t.name, "color": t.color,
            "created_at": t.created_at, "updated_at": t.updated_at,
        }) for t in note.tags],
        attachments=[AttachmentRead.model_validate({
            "id": a.id, "original_name": a.original_name, "mime": a.mime,
            "size": a.size, "sha256": a.sha256, "kind": a.kind,
            "created_at": a.created_at,
        }) for a in note.attachments],
        is_favorite=bool(note.is_favorite),
        is_trashed=bool(note.is_trashed),
        favorited_at=note.favorited_at,
        trashed_at=note.trashed_at,
        created_at=note.created_at,
        updated_at=note.updated_at,
        revision=note.revision,
    )