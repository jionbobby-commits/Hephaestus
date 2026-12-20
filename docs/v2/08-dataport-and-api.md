# DataPort 与 /api/v2（B1.3 / B1.4 / B2）

## 批量笔记导出

`GET /api/v2/exports/notes` 返回 ZIP 下载。默认导出正常笔记。可重复传入 `ids` 选择笔记，也可使用 `q`、`tag_id`、`favorite` 筛选。`trashed=true` 单独导出回收站。导出读取已保存的 V2 数据。`HEAD` 使用相同参数返回预检统计，会生成并关闭临时归档。浏览器随后重新请求下载，期间数据可能变化。

归档包含 `manifest.json`、`notes/*.md`、`attachments/*` 和 `metadata/notes.json`。元数据记录笔记及附件 ID、相对路径和引用关系。附件读取失败会写入 manifest 的 warnings。响应头 `X-Export-Notes`、`X-Export-Attachments`、`X-Export-Warnings` 提供结果数量。

桌面端通过 `DesktopBridge.export_notes` 打开原生保存对话框。Web 端使用浏览器保存能力，缺少流式保存接口时采用浏览器下载。桌面和浏览器交互验收仍待完成。

状态：Python 与 TypeScript DataPort 已实现；/api/v2 已注册；B2 已完成前端 DataPort 接入、四态检测与安全回退；旧 /api/state 和 /notes 未修改。2026-12-14 Phase E 源码新增附件上传/预览/下载/删除 API 与前端 DataPort 附件方法（仅 V2 模式）；2026-12-15 第二轮补齐永久删除笔记的未引用附件清理、SQLite 写事务并发保护和移动端 TypeScript DataPort 附件上传/列表/下载/内容读取/删除方法。移动端使用可注入的 AttachmentBlobStore（NodeAttachmentStore 仅为开发适配器），仍没有原生壳或移动 UI。2026-12-16 第三轮源码新增 app/v2/attachment_maintenance.py 手动维护 CLI（scan/clean/recover/restore/purge），不新增 HTTP 路由；2026-12-17 第四轮源码将其接入 Windows 桌面「…」→「附件维护」，通过固定 pywebview js_api 方法调用（定义在 desktop/maintenance.py），仍不新增 HTTP 路由，Web 模式不提供入口；2026-12-18 第五轮源码将桌面维护改为单后台工作线程执行，桥接立即返回任务快照并新增 attachment_maintenance_job_status 固定方法供前端轮询，任务状态由后端维护，失败/部分成功不伪装为全部成功；上述 Phase E 增量尚未运行自动化/回归/安装包测试或 tsc，也未进入 2.0.2-rc.1 候选包。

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

附件管理（Phase E 源码，2026-12-14）：由 app/v2/attachments.py 提供，不新增 SqlAlchemyDataPort 方法：

- upload_attachment(session, note_id, upload, ...) -> AttachmentRead：multipart 流式写入附件根目录，校验 20 MiB 默认上限（HEPHAESTUS_ATTACHMENT_MAX_BYTES 可调）、文件名、魔数类型、大小和 SHA256；事务写 v2_attachments 与 v2_note_attachments，失败清理临时/已发布文件。
- prepare_attachment_content(session, note_id, attachment_id, allow_inline) -> AttachmentFile：校验笔记-附件关联、stored_name 路径、实际文件大小和 SHA256；仅安全栅格图片可内联，其余强制附件下载。
- delete_attachment(session, note_id, attachment_id) -> AttachmentDeleteRead：SQLite 下先执行 BEGIN IMMEDIATE，序列化引用计数检查与删除；优先解除当前关联；仅当无其他关联时在同一事务删除元数据，提交成功后才清理文件，提交失败回滚且不触碰文件。
- delete_note(note_id, permanent=True)：同样先 BEGIN IMMEDIATE；在删除笔记与关联的同一事务中，只删除不再被任何笔记引用的附件元数据，提交后再尽力清理对应文件；共享附件保留，回收站软删除不清理附件。
- 配套纯 ASGI 中间件 app/v2/attachment_middleware.py 在 multipart 解析前限制上传请求体（默认 20 MiB + 64 KiB multipart 余量），超限返回 413。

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

文件：mobile/src/dataport.ts。构造：new SqliteDataPort(client: SqliteClient, options?: SqliteDataPortOptions)，其中 options 可传入 attachments: AttachmentBlobStore 与 maxAttachmentBytes；静态 open(client, options?) 兼容原调用。

方法与 Python 对齐：listNotes、getNote、createNote、updateNote、setFavorite、trash、restore、deleteNote(permanent)、listTags、createTag、updateTag、deleteTag、getSettings、updateSettings、listAiProviders、createAiProvider、deleteAiProvider、listAttachments。Phase E 第二轮新增 uploadAttachment(noteId, input)、downloadAttachment(noteId, attachmentId)、readAttachmentContent(noteId, attachmentId)、deleteAttachment(noteId, attachmentId)，并让永久 deleteNote 清理无其他引用的附件元数据与文件；listAttachments 复用原有实现。mobile/src/attachment-format.ts 对齐后端文件名、魔数类型、20 MiB 默认上限、SHA256 和响应头规则；mobile/src/node-attachment-store.ts 提供 Node 文件系统开发适配器，但不是原生移动壳或 UI。

实现细节：

- 事务使用 BEGIN IMMEDIATE，失败 ROLLBACK；附件上传、解除关联和永久删除笔记的引用计数判断与元数据删除在同一写事务内完成，SQLite 写锁使并发删除串行化。
- 附件读取会校验文件大小和 SHA256；仅安全位图图片允许 content 内联，其余返回 download 语义。文件物理删除只发生在数据库提交成功之后，失败或中断最多留下未引用文件，不会留下指向缺失文件的元数据。上传、读取附件字节、删除最后一条引用以及带无引用附件的永久删除需要注入 AttachmentBlobStore；未注入时抛出 DataPortError 且不修改数据库。stored_name 接受附件根目录下的规范相对 POSIX 路径（可含子目录），NodeAttachmentStore 会拒绝符号链接路径。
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
| DELETE | /notes/{id} | 默认软删除（不清理附件）；permanent=true 永久删除，删除不再被引用的附件元数据并在提交后清理文件，204 |
| PATCH | /notes/{id}/favorite | 收藏/取消收藏 |
| POST | /notes/{id}/restore | 从回收站恢复 |
| GET | /notes/{id}/attachments | 附件元数据列表（V2） |
| POST | /notes/{id}/attachments | multipart（字段 file）上传，201 返回 AttachmentRead；默认单文件 20 MiB；笔记不存在 404，回收站 409，超限 413 |
| GET | /notes/{id}/attachments/{attachment_id}/content | 校验关联/文件大小/SHA256 后返回内容；仅 PNG/JPEG/GIF/WebP/BMP 内联，其余强制 attachment；失败 404/409 |
| GET | /notes/{id}/attachments/{attachment_id}/download | 同样校验后始终以 Content-Disposition: attachment 下载；中文文件名使用 RFC 5987 |
| DELETE | /notes/{id}/attachments/{attachment_id} | 在 BEGIN IMMEDIATE 写事务中解除当前笔记关联；仍有其他引用时只解除，否则删除元数据并在提交后清理文件；返回 AttachmentDeleteRead {id, detached, deleted, remaining_links} |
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

前端唯一网络层是 static/dataport.js，Store 只通过它读写。Phase E 附件管理仅在 v2_ready 模式可用，legacy/migration_pending/migration_failed 回退 /api/state 且编辑区附件区显示不可用提示：

| 状态 | 数据接口 | 说明 |
|---|---|---|
| legacy | GET/PUT /api/state | 没有 v2_* 表 |
| migration_pending | GET/PUT /api/state | v2 表不完整或缺迁移标记 |
| migration_failed | GET/PUT /api/state | 显式失败标记 |
| v2_ready | /api/v2/* | 完整 v2 表 + 迁移标记 |

只有状态接口返回 404/405 才视为旧服务端并回退 /api/state。网络错误、超时、5xx 或未知响应会停止写入并提示，避免把已迁移的库重新写回旧快照；此时编辑写入 localStorage 恢复日志，下一次成功初始化后合并。详见 [12-frontend-dataport.md](12-frontend-dataport.md)。
- Phase E 前端 DataPort 方法：listAttachments(noteId)、uploadAttachment(noteId, file)（multipart/form-data，字段 file，不设置 JSON Content-Type）、deleteAttachment(noteId, attachmentId)、downloadAttachment(noteId, attachmentId)（返回 Blob）、attachmentContentUrl(noteId, attachmentId)（仅供安全图片预览的 /content 地址）。上传/下载不走 JSON body 封装，但保留同源、AI Capability 头解析和既有错误结构；附件删除/上传不修改笔记 revision。

## 5. 契约测试

以下为既有记录；2026-12-14 Phase E 源码、2026-12-15 第二轮源码、2026-12-16 第三轮源码、2026-12-17 第四轮源码和 2026-12-18 第五轮源码均未运行任何 pytest、专项、回归、tsc 或安装包测试。第二轮仅更新 tests/test_v2_dataport.py 中共享附件在最后一次永久删除后元数据应为 None 的旧断言；移动端未新增测试。第三轮仅新增源码与文档并做静态检查；第四轮新增桌面 UI/桥接并做 py_compile、node --check、git diff --check 静态检查；第五轮新增后台任务状态与轮询 UI，仅做静态检查。

- Python：tests/test_v2_dataport.py 6 项、test_v2_api.py 3 项、test_v2_contract_fixture.py 1 项、test_v2_status.py 5 项、test_v2_ui.py 5 项（真实 WebView2，含初始化失败恢复）。
- 前端 DataPort：tests/frontend/dataport.test.cjs 8 项（Node 内置测试，无 npm 依赖）。
- 移动端：mobile/tests/contract.test.ts 6 项；命令见 10-contract-tests.md。
- 共享 fixture：contracts/v2/contract_fixture.json；Python 和 TypeScript 都按它校验字段和精确 key 集合。

## 6. 未完成 / 后续

- Phase E 源码已实现附件上传、列表、安全图片预览、下载、按引用计数删除及前端编辑区管理，并接入 DataPort；2026-12-15 第二轮补齐永久删除笔记时清理无引用附件、BEGIN IMMEDIATE 并发串行化，以及移动端 TypeScript DataPort 的附件上传/列表/下载/内容读取/删除方法。该增量未运行测试、tsc 或打包，未进入 2.0.2-rc.1 候选包。仍没有自动后台孤立清理任务、原生移动壳或移动 UI；数据库提交后文件清理失败或进程中断只留下未引用文件。2026-12-16 源码新增手动维护 CLI app/v2/attachment_maintenance.py：scan 只读识别孤儿/缺失/临时/异常文件，clean 需确认令牌并在独占数据库锁内隔离未引用文件，recover/restore 处理中断记录，purge 清理到期隔离文件；2026-12-17 第四轮源码将其接入 Windows 桌面「…」→「附件维护」，经固定 pywebview js_api 桥接调用（不接受路径参数），Web 模式不提供入口；2026-12-18 第五轮源码改为单后台工作线程执行，桥接立即返回任务快照，前端轮询 attachment_maintenance_job_status 读取由后端维护的任务状态，弹窗关闭/页面刷新只停止轮询而不取消任务，应用关闭等待任务结束；它不新增 HTTP API、不自动运行，也未测试。已有附件文件仍按 v2_attachments.stored_name 被备份/恢复处理。
- Capacitor 原生 SQLite 适配器、真实 Android/iOS 壳属于阶段 G。
- C1 已完成 AI Provider 配置、密钥托管、模型列表、连接测试和非流式文本聊天。
- C2 已完成对话数据契约、本机 Capability Token、流式引擎、停止/重新生成和 /ai/conversations/* API；聊天 UI、人格、RAG、语音仍属于 C3 及后续阶段。
- 前端已接入 /api/v2（B2）；真实用户库仍未迁移，因此当前真实运行仍走 /api/state。C2 AI 端点未接入现有界面。
- 真实库迁移、冲突中心、移动端原生附件壳与后续阶段分别需要单独授权；附件管理 Phase E 源码尚未发布或验证。
