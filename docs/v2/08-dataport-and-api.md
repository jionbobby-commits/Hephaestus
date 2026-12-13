# DataPort 与 /api/v2（B1.3 / B1.4 / B2）

状态：Python 与 TypeScript DataPort 已实现；/api/v2 已注册；B2 已完成前端 DataPort 接入、四态检测与安全回退；旧 /api/state 和 /notes 未修改。

## 1. 分层

~~~text
UI / API 路由
    -> DataPort（唯一数据访问入口）
        -> SQLAlchemy（桌面/Web）或 node:sqlite（移动端测试适配器）
            -> SQLite（v2_* 表 + 旧表）
~~~

禁止在 UI 组件或路由处理函数里直接执行 SQL。Python 端由 app/v2/dataport.py 提供 SqlAlchemyDataPort；移动端由 mobile/src/dataport.ts 提供 SqliteDataPort。两端共享同一份 JSON 契约和 fixture。

## 2. Python DataPort

构造：SqlAlchemyDataPort(session)

笔记：

- list_notes(query=None, tag_id=None, favorite=None, trashed=False, page=1, page_size=20, sort="updated")
- get_note(note_id)
- create_note(NoteCreate)
- update_note(note_id, NotePatch)
- set_favorite(note_id, favorite)
- trash_note(note_id)
- restore_note(note_id)
- delete_note(note_id, permanent=False)
- list_attachments(note_id)

标签：

- list_tags()
- create_tag(TagCreate)
- update_tag(tag_id, TagUpdate)
- delete_tag(tag_id)

设置与 AI 配置：

- get_settings() / update_settings(AppSettingsPatch)
- list_ai_providers() / get_ai_provider_row(id) / create_ai_provider(AIProviderConfigCreate) / update_ai_provider(id, AIProviderConfigUpdate) / delete_ai_provider(id)
- set_ai_defaults(default_id)：切换默认 Provider，并同步 settings.default_model

错误类型：

- NotFoundError -> HTTP 404
- ConflictError -> HTTP 409（revision 冲突、标签重名）
- InvalidReferenceError / ValueError -> HTTP 422（标签不存在、标题空白）
- OperationalError（缺 V2 表）-> HTTP 503，中文提示“V2 数据库尚未迁移；旧 /api/state 不受影响”

更新语义：

- update_note 是 PATCH 语义，只改 model_fields_set 中出现的字段。
- 若传 revision 且不等于当前值，抛 ConflictError，不覆盖他人修改。
- 每次成功更新（包括收藏、回收站、恢复）revision 加 1，updated_at 刷新。
- 收藏用 PATCH /notes/{id}/favorite；回收站用 DELETE 默认软删除；恢复用 POST /restore。

## 3. TypeScript DataPort

文件：mobile/src/dataport.ts。构造：new SqliteDataPort(client: SqliteClient)。

方法与 Python 对齐：listNotes、getNote、createNote、updateNote、setFavorite、trash、restore、deleteNote(permanent)、listTags、createTag、updateTag、deleteTag、getSettings、updateSettings、listAiProviders、createAiProvider、deleteAiProvider、listAttachments。

实现细节：

- 事务使用 BEGIN IMMEDIATE，失败 ROLLBACK。
- 布尔值在读写时转换 0/1。
- revision 冲突抛 ConflictError；不存在抛 NotFoundError；无效标签引用抛 InvalidReferenceError。
- createAiProvider 返回对象显式构造，不包含 key_ref，避免 spread 泄漏。
- 分页、排序、搜索、标签/收藏/回收站过滤语义与 Python 一致。
- 当前生产移动端使用 node:sqlite 适配器做契约测试；Capacitor 原生 SQLite 适配器在阶段 G 接入，接口不变。

## 4. /api/v2

前缀 /api/v2；OpenAPI 中可见。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /status | 只读数据模式检测：legacy / migration_pending / v2_ready / migration_failed |
| GET | /meta | contract_version、schema_version、server_time |
| GET | /notes | q、tag_id、favorite、trashed、page、page_size、sort |
| POST | /notes | 创建，201 |
| GET | /notes/{id} | 详情 |
| PATCH | /notes/{id} | 局部更新，可带 revision |
| DELETE | /notes/{id} | 默认软删除；permanent=true 永久删除，204 |
| PATCH | /notes/{id}/favorite | 收藏/取消收藏 |
| POST | /notes/{id}/restore | 从回收站恢复 |
| GET | /notes/{id}/attachments | 附件元数据列表 |
| GET/POST | /tags | 标签列表/创建 |
| PATCH/DELETE | /tags/{id} | 更新/删除标签 |
| GET/PATCH | /settings | 设置读取/局部更新 |
| GET/POST | /ai/providers | AI 配置列表/创建（不返回 key_ref 或 api_key） |
| PATCH/DELETE | /ai/providers/{id} | 更新/删除 AI 配置；支持密钥轮换与清除 |
| GET | /ai/providers/{id}/models | 列出该 Provider 可用模型 |
| POST | /ai/providers/{id}/test | 连接测试，返回模型数量与耗时 |
| POST | /ai/chat | 显式文本聊天；不自动读取笔记或附件 |
| GET/POST | /ai/conversations | 会话列表/创建 |
| GET/PATCH/DELETE | /ai/conversations/{id} | 详情+消息/重命名、换模型、归档/删除 |
| GET | /ai/conversations/{id}/messages | 消息历史 |
| POST | /ai/conversations/{id}/messages | 发送消息；stream=true 返回 SSE |
| POST | /ai/conversations/{id}/messages/{message_id}/regenerate | 重新生成 |
| POST | /ai/conversations/{id}/stop | 停止当前生成 |
| POST | /ai/conversations/{id}/messages/{message_id}/stop | 停止指定消息 |

兼容性：

- app/main.py 同时 include 旧 notes/state router 和新 v2 router；旧路径、旧响应不变。
- /api/state 继续读写 frontend_state，不经过 V2 表。
- 应用启动不会创建 v2_* 表；未迁移时 /api/v2 返回 503，旧接口仍可用。
- /api/v2/status 只读，不创建表、不迁移、不写 frontend_state。

### 4.0 AI Provider 服务

AI 端点由 app/v2/ai/api.py 的子路由承接，前缀仍是 /api/v2/ai。服务层是 app/v2/ai/service.py，适配器是 app/v2/ai/adapters.py，密钥存储是 app/v2/ai/secrets.py。

- 配置读取只返回 has_key；明文密钥只在创建/更新请求体中出现一次，随后存系统密钥库。
- enabled、is_default、params 存 v2_ai_providers.extra_json，不改表结构。
- 默认 Provider 被删除或禁用时，自动选择第一个 enabled 项，并同步 settings.default_model。
- /ai/* 默认只允许本机客户端；移动端请求头 X-Hephaestus-Platform: mobile 会拒绝 Ollama。
- Base URL 在创建和使用前都做 SSRF 校验；传输层禁用代理与重定向并限制响应大小。
- 统一错误为 {"error": {...}}，包含 code、message、retryable，不含密钥或请求头。
- C1 只做文本、非流式调用；不自动发送任何用户内容。
- C2 新增本机 Capability Token：所有 /api/v2/ai/* 请求必须带 X-Hephaestus-Capability；本机回环地址和平台头都不是鉴权。桌面端通过 pywebview 桥取得 token；Web 浏览器无法安全取得，不能声称可用。
- C2 会话与消息走 /ai/conversations/*；流式响应为 text/event-stream，事件含 start/delta/done/stopped/error。
- 对话上下文硬上限 24,000 字符、30 条消息；不自动读取笔记或附件。

### 4.1 前端如何选择接口

前端唯一网络层是 static/dataport.js，Store 只通过它读写：

| 状态 | 数据接口 | 说明 |
|---|---|---|
| legacy | GET/PUT /api/state | 没有 v2_* 表 |
| migration_pending | GET/PUT /api/state | v2 表不完整或缺迁移标记 |
| migration_failed | GET/PUT /api/state | 显式失败标记 |
| v2_ready | /api/v2/* | 完整 v2 表 + 迁移标记 |

只有状态接口返回 404/405 才视为旧服务端并回退 /api/state。网络错误、超时、5xx 或未知响应会停止写入并提示，避免把已迁移的库重新写回旧快照；此时编辑写入 localStorage 恢复日志，下一次成功初始化后合并。详见 [12-frontend-dataport.md](12-frontend-dataport.md)。

## 5. 契约测试

- Python：tests/test_v2_dataport.py 6 项、test_v2_api.py 3 项、test_v2_contract_fixture.py 1 项、test_v2_status.py 5 项、test_v2_ui.py 5 项（真实 WebView2，含初始化失败恢复）。
- 前端 DataPort：tests/frontend/dataport.test.cjs 8 项（Node 内置测试，无 npm 依赖）。
- 移动端：mobile/tests/contract.test.ts 6 项；命令见 10-contract-tests.md。
- 共享 fixture：contracts/v2/contract_fixture.json；Python 和 TypeScript 都按它校验字段和精确 key 集合。

## 6. 未完成 / 后续

- 附件上传、下载、前端附件管理和引用计数属于阶段 E；已有附件文件可按 v2_attachments.stored_name 被备份/恢复处理。
- Capacitor 原生 SQLite 适配器、真实 Android/iOS 壳属于阶段 G。
- C1 已完成 AI Provider 配置、密钥托管、模型列表、连接测试和非流式文本聊天。
- C2 已完成对话数据契约、本机 Capability Token、流式引擎、停止/重新生成和 /ai/conversations/* API；聊天 UI、人格、RAG、语音仍属于 C3 及后续阶段。
- 前端已接入 /api/v2（B2）；真实用户库仍未迁移，因此当前真实运行仍走 /api/state。C2 AI 端点未接入现有界面。
- 真实库迁移、冲突中心、附件与移动端壳分别属于后续阶段，需单独授权。
