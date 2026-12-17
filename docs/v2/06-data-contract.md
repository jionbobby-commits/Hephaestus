# V2 数据契约（B1.1）

状态：B1.1 已实现，等待阶段 B1 验收。契约版本 **2.0**，物理结构版本 **1**。

本契约是桌面端 Python、移动端 TypeScript DataPort、Web 前端和未来导出/导入格式的唯一依据。实现位置：

- Python Pydantic：app/v2/contracts.py
- Python ORM：app/v2/models.py
- TypeScript 类型：mobile/src/contracts.ts
- 共享样例：contracts/v2/contract_fixture.json

## 1. 通用规则

- JSON 字段统一 **snake_case**；不使用 camelCase。
- ID 为字符串，1–64 字符，只允许 A-Z a-z 0-9 _ -；迁移时保留旧 ID，新对象使用 uuid4().hex。
- 时间统一为 UTC ISO-8601 文本，毫秒精度，必须形如 2026-11-23T12:34:56.789Z。
- 布尔值在 JSON 中为 true/false，在 SQLite 中为 0/1；跨端序列化必须转换。
- 正文以 HTML 为准，同时保存由 HTML 提取的纯文本用于搜索；不把 HTML 当纯文本存储。
- 未知字段：笔记和设置允许保留；API 的 NotePatch/TagPatch 使用 extra=forbid，防止拼写错误静默丢失。
- 不存明文 API Key；AI 配置只存 key_ref，读取时只返回 has_key。

## 2. 实体

### Note

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| id | string | 是 | 主键，旧 ID 保留 |
| title | string 1..120 | 是 | 标题；空白标题在 DataPort 层拒绝 |
| content_html | string <=1,000,000 | 是 | 正文 HTML，默认空串 |
| content_text | string <=1,000,000 | 是 | 纯文本投影，默认空串 |
| category | string <=30 或 null | 否 | 单分类，兼容 V1 |
| tags | Tag[] | 是 | 多标签，最多 100 个 |
| attachments | Attachment[] | 是 | 附件元数据 |
| is_favorite | bool | 是 | 收藏状态 |
| is_trashed | bool | 是 | 回收站状态 |
| favorited_at | ISO UTC 或 null | 否 | 收藏时间 |
| trashed_at | ISO UTC 或 null | 否 | 移入回收站时间 |
| created_at | ISO UTC | 是 | 创建时间 |
| updated_at | ISO UTC | 是 | 最后更新时间 |
| revision | int >=1 | 是 | 乐观锁版本，每次 PATCH 加 1 |

收藏不是独立表；它是 Note 上的 is_favorite + favorited_at。回收站同理。这样删除/恢复不会复制正文，也不会产生两套笔记 ID。

### Tag

| 字段 | 类型 | 说明 |
|---|---|---|
| id | string | 主键 |
| name | string 1..32 | 唯一，去除首尾空白后不能为空 |
| color | #RRGGBB | 标签色 |
| created_at / updated_at | ISO UTC | 时间 |

笔记与标签为多对多：v2_note_tags(note_id, tag_id)，两端外键 ondelete CASCADE。删除标签只删除关联，不删除笔记。

### Attachment

| 字段 | 类型 | 说明 |
|---|---|---|
| id | string | 主键 |
| original_name | string <=512 | 原始文件名，仅用于显示 |
| mime | string <=255 | MIME |
| size | int >=0 | 字节数 |
| sha256 | 64 hex | 内容校验 |
| stored_name | string <=255 | 附件根目录下的规范相对路径（POSIX 分隔符） |
| kind | image/audio/document/other | 展示分类 |
| created_at | ISO UTC | 上传时间 |

笔记与附件为多对多：v2_note_attachments(note_id, attachment_id)。附件元数据独立存在，同一附件可被多篇笔记引用；仍被其他笔记引用时不会被删除。附件二进制存放在数据库旁的 attachments 根目录，由 `stored_name` 指向；备份/恢复会校验并复制这些文件。Phase E 源码（2026-12-14，2026-12-15 第二轮）已增加上传、列表、安全图片预览、下载和按引用计数删除 API：元数据由服务端注入（id 为 uuid4().hex，stored_name 为服务端生成的 UUID+白名单扩展名，mime/kind 按魔数判定，size 和 sha256 由服务端计算），客户端不能指定这些字段。删除 API 返回 AttachmentDeleteRead：id、detached、deleted、remaining_links（>=0）；仍有其他笔记引用时只解除当前关联，仅最后一条关联才在同一数据库事务中删除附件元数据，并在提交成功后清理实际文件。永久删除笔记时，会先删除该笔记的关联和笔记行，再删除因此不再有任何关联的附件元数据，提交后清理对应文件；共享附件保留。回收站中的笔记不触发任何附件清理。Python 与移动端 TypeScript DataPort 均使用 BEGIN IMMEDIATE 序列化引用计数检查和删除，失败回滚不会提前删除文件；提交后文件清理失败或进程中断最多留下未引用文件。2026-12-16 第三轮新增手动附件维护工具（app/v2/attachment_maintenance.py）：只读比对 v2_attachments/v2_note_attachments 与实际文件，区分正常、未引用、缺失、临时、路径异常、不可访问和异常记录；只在显式确认后把无引用普通文件或超过宽限期的上传临时文件隔离移入维护目录，并记录写前日志/历史，支持恢复中断操作与到期永久清理。该工具不改变数据契约、不自动启动，也未运行本轮自动化测试，未进入任何候选包；2026-12-17 Windows 桌面「附件维护」UI 与固定本机桥接复用同一维护逻辑，不改变数据契约，也不新增 HTTP API，仍未测试或打包。契约的 AttachmentRead 结构不变。

### AppSettings

| 字段 | 类型 | 默认 |
|---|---|---|
| locale | 10 个 locale 之一 | zh-CN |
| theme | light/dark/system | system |
| layout | list/grid | list |
| sort | updated/created/title | updated |
| assistant_name | string 1..32 | 赫淮斯托斯 |
| assistant_style | professional/concise/friendly/academic/creative/custom | friendly |
| response_length | short/medium/long | medium |
| default_model | string 或 null | null |

locale 允许：zh-CN、en、ja、es、fr、ru、ar、fa、he、tr。ar/fa/he 为 RTL，前端必须设置 dir=rtl；数据层只保存值，不推断布局。

### AIProviderConfig

| 字段 | 类型 | 说明 |
|---|---|---|
| id | string | 主键 |
| kind | ollama/openai/anthropic/gemini/deepseek/qwen/custom | 提供方类型 |
| label | string 1..64 | 用户可见名称 |
| base_url | string 1..2048 | 服务地址 |
| model | string 1..200 | 模型名 |
| enabled | bool | 是否启用；默认 true |
| is_default | bool | 是否为默认 Provider；最多一个启用项为 true |
| params | object | temperature 0..2、max_tokens 1..8192、top_p 0..1、timeout_seconds 1..120 |
| has_key | bool | 读取时表示是否已配置密钥 |
| key_ref | string 或 null | 仅内部存储的随机定位符；**读取契约不包含此字段** |
| api_key | string | 仅写入；请求体字段，服务端转存系统密钥库后不落库 |
| created_at / updated_at | ISO UTC | 时间 |

enabled、is_default、params 保存在既有 extra_json，不新增列。旧 key_ref 创建字段保留兼容，但服务端不信任调用方提供的密钥定位符。

移动端不允许 Ollama：TypeScript DataPort 与后端 X-Hephaestus-Platform: mobile 都会拒绝创建或使用 Ollama；ollama 仍保留在共享枚举中，供桌面端使用。

### Conversation / Message（C2）

Conversation：id、title、provider_id、model、created_at、updated_at、archived_at、revision、system_prompt（存 extra_json）、message_count（读取时计算）。

Message：id、conversation_id、role（user/assistant/system）、content、status（pending/streaming/complete/stopped/error）、sequence、client_id（幂等键）、error_code、created_at、updated_at、revision。

两张表为 C2 纯增量表 v2_conversations / v2_messages，不修改任何已有列。删除会话级联删除消息；消息只属于对话，不进入笔记、标签、收藏或回收站。C2 未执行真实迁移，真实库仍是 legacy。

## 3. 删除、恢复与级联

- DELETE /api/v2/notes/{id} 默认软删除：is_trashed=true，trashed_at=now，正文保留。
- POST /api/v2/notes/{id}/restore：is_trashed=false，trashed_at=null。
- DELETE /api/v2/notes/{id}?permanent=true：在同一 SQLite 写事务中删除笔记行、v2_note_tags/v2_note_attachments 关联，并删除不再被任何笔记引用的附件元数据；提交成功后才清理对应文件。仍被其他笔记引用的附件元数据与文件保留。
- 删除标签：删除 v2_tags 行和关联；笔记保留。
- 删除单篇附件关联：在 BEGIN IMMEDIATE 写事务中检查关联数量；仍有其他笔记引用时只删除当前关联，最后一条关联才删除附件元数据，提交后再按 stored_name 安全规则尽力删除文件。
- 回收站软删除不删除关联或附件；永久删除笔记才触发未引用附件清理。数据库事务失败会回滚元数据且不删除文件；文件删除失败或数据库提交后进程中断只会留下未引用文件，不会留下指向缺失文件的元数据。2026-12-16 源码新增手动维护模块识别此类孤儿文件并在确认后隔离，保留写前日志、历史记录和恢复能力；2026-12-17 桌面端新增「…」→「附件维护」入口，仅通过固定 pywebview 桥接调用同一模块，不新增 HTTP API；它不在应用启动时运行，也没有自动后台任务。

## 4. JSON 序列化样例

~~~json
{
  "id": "fwp72mwsh2u",
  "title": "欢迎使用赫淮斯托斯",
  "content_html": "<h1>开始记录</h1>",
  "content_text": "开始记录",
  "category": null,
  "tags": [{"id": "ggrdajzsh2u", "name": "学习", "color": "#f5a524", "created_at": "2026-11-23T12:00:00.000Z", "updated_at": "2026-11-23T12:00:00.000Z"}],
  "attachments": [],
  "is_favorite": true,
  "is_trashed": false,
  "favorited_at": "2026-11-22T08:00:12.822Z",
  "trashed_at": null,
  "created_at": "2026-11-22T08:00:12.822Z",
  "updated_at": "2026-11-22T08:00:12.822Z",
  "revision": 1
}
~~~

列表响应：

~~~json
{"items": [], "total": 0, "page": 1, "page_size": 20}
~~~

## 5. 版本与迁移策略

- 契约版本在 /api/v2/meta 返回 contract_version=2.0、schema_version=1。
- 物理迁移由 v2_schema_migrations 记录 version、applied_at、checksum；当前 version=1。
- 迁移只新增 v2_* 表和导入元数据，不修改、不删除旧 notes/frontend_state。
- 旧 /api/state 和 /notes 继续注册，字段和响应保持不变。
- 未来破坏性变更必须提升 contract_version，并提供只读适配层；不得静默改变字段含义。
- 迁移必须可重复执行：已存在 version=1 记录时直接返回 already_migrated=true，不重复插入。

## 6. 与旧数据的对应

| 旧字段 | 新字段 | 规则 |
|---|---|---|
| notes[].id | Note.id | 原样保留 |
| notes[].title | Note.title | 截断到 120 |
| notes[].html | Note.content_html | 原样保留；content_text 由 HTML 提取 |
| notes[].tags[] | Note.tags | 按旧 tag id 关联 |
| notes[].fav | is_favorite / favorited_at | true 时 favorited_at=updated |
| notes[].trashed | is_trashed / trashed_at | true 时 trashed_at=updated |
| notes[].created/updated | created_at/updated_at | 毫秒时间戳转 ISO UTC |
| notes[].category | category | 截断到 30 |
| tags[].id/name/color | Tag | 原样；缺失时间用迁移时间 |
| ui.theme/layout/sort | AppSettings | 原样；非法值由 Pydantic 拒绝 |

旧笔记中的 data:image 仍保留在 content_html 中；B1 的 data_url_count 会统计，但不会自动拆成 Attachment。Phase E 的新增附件来自用户上传的独立文件，不把正文内嵌 data URL 自动迁移为附件；附件拆分仍不属于当前实现。

## 7. 兼容性约束

- 不得把 frontend_state 清空或改写成 V2 格式。
- 不得让 /api/state 的 payload 结构变化。
- 不得在 UI 组件里直接执行 SQL；桌面端必须走 Python DataPort，移动端必须走 TypeScript DataPort。
- 两端契约测试使用同一份 contracts/v2/contract_fixture.json。
