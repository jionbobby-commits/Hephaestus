# V3.0 现有架构审计（2026-12-22）

> **2026-12-25 状态增量：** 原审计快照保留；只读工具切片在已合入的 V3 源码中继续修复取消竞态，用户停止后迟到的 Provider 失败不会覆盖消息状态。证据见[12-25 日报](reports/2026-12-25-daily-development-report.md)；无新架构组件、写入工具、原生平台或发布。
>
> **2026-12-26 状态增量：** 原审计快照保留；在 `SqlAlchemyDataPort` 增加仅针对 AI assistant `pending/streaming` 的条件更新，聊天同步/SSE/工具写入与 stop 竞争由持久化 CAS 决定唯一终态，早登记取消事件封住转交 worker 前窗口。该栅栏不是一般 notes revision CAS 的替代，也不新增表、迁移、权限、UI 或发布；实际验证范围见[12-26 日报](reports/2026-12-26-daily-development-report.md)。
>
> **2026-12-23 状态增量：** 原始只读审计保留作为基线；本轮新增受控只读工具循环与聊天 UI，两个 Provider 适配器的 tool-calling 路径只做 FakeTransport/本机模拟 HTTP 实测；无真实模型与 Android 原生验收。未实现写入/持久审批/审计/撤销。证据见[本轮报告](reports/2026-12-23-ai-tool-calling-android-validation.md)。12-24 完成协议加固与全量回归后将源码快进合入 main（`8bea94a`），V3 仍未发布。

> 范围：以稳定基线 `b3ef124`、V2.0.2-rc.1 当前工作树为只读依据。本文结合源码检查与只读子审计；除本文明确列出的本次实际测试外，不将历史测试数字、文档规划或静态推断写成已运行证据。真实用户数据库全程未写入。

## 1. 结论摘要

- Windows 端已经形成可打包的完整本地工作台：Python/FastAPI + SQLAlchemy/SQLite + 原生 HTML/CSS/JS + pywebview/WebView2 + PyInstaller + Inno Setup。它不是一个已经跨平台的通用客户端。
- 最值得复用的资产是统一数据契约、`SqlAlchemyDataPort`、V2 HTTP API、静态资源以及移动目录中已开始的 TypeScript 契约/DataPort。
- `static/` 有响应式 CSS，但不是移动 App：依赖经典全局脚本、桌面 DOM 和 `window.pywebview` 桥接。`mobile/` 只有本地数据内核及 Node 开发适配器，没有可安装的 Android/iOS 应用。
- 审计起点时 AI 仅有会话聊天、人格、流式输出与 Provider 配置；2026-12-23 起已增受控只读工具切片（见顶部状态与工具治理文档），仍无附件读取、写入、审批、审计或撤销。传统 API 也没有用户身份认证，当前信任边界是本机单用户。
- 当前存在单机 revision、前端 pending journal、备份恢复和显式迁移，但没有跨设备同步协议。revision 检查也尚非所有写操作的原子 CAS；12-26 仅为 AI 消息生命周期新增 owner 层条件更新，不改变这个整体边界。
- 2026-12-22 首片是[只读笔记工具层](tool-governance.md)；2026-12-23 已接入受控 Provider 循环和现有聊天 UI（显式单轮授权、默认关闭、只读）。仍是未发布的开发源码验证（12-24 已合入 main），不是完整 V3 发布。

## 2. 运行架构与可复用边界

| 层 | 当前实现 | V3 复用判断 |
| --- | --- | --- |
| Windows 入口 | `desktop/main.py`：WebView2 预检 → 数据根 → 单实例 → 回环 uvicorn 随机端口 → `/health` → pywebview 窗口 | 保留；每次改动须保持安装、原生桥、关窗、数据目录已验证行为 |
| 本地服务 | `app/main.py` 同时挂载旧笔记/state 与 `/api/v2`；`desktop/server.py` 默认绑定 `127.0.0.1` | 作为桌面和 Linux 服务核心；不能原样当手机后端 |
| 数据契约/写入口 | `app/v2/contracts.py`、`app/v2/dataport.py` 的 Pydantic 契约与 `SqlAlchemyDataPort`；V2 表在 `app/v2/models.py` | AI 工具必须经过此owner；跨端业务语义需要契约测试防止漂移 |
| 附件/备份/导出/维护 | `app/v2/attachments.py`、`attachment_store.py`、`backup.py`、`note_export.py`、`attachment_maintenance.py` 等 | 可保留 Windows 能力；原生移动存储和后台限制需另实现/验证 |
| 桌面原生桥 | `desktop/main.py` 的 `DesktopBridge`：内存 Capability、保存对话框、导出、附件维护、外部链接；`js_api=` 注入 | Windows 专属边界；AI API 目前依赖此桥取得 Capability |
| 前端 | `static/index.html`、`style.css`、`workspace.css`、`chat.css`；经典脚本 `dataport.js → note-search.js → script.js → chat.js` | 可复用契约/交互经验；不能把桌面三栏直接缩成手机 UI |
| AI | `app/v2/ai/` 会话、Provider、DPAPI 密钥、流式与安全中间件；新增只读工具循环与显式 grant | 保留普通聊天；只读循环已用假传输/模拟端点验收，真实模型/流式工具参数与写治理未实现 |
| 移动基础 | `mobile/src/contracts.ts`、`schema.ts`、`sqlite.ts`、`node-sqlite.ts`、`dataport.ts`、附件格式/Node 适配器 | TS 契约与本地 DataPort 可作为移动候选内核，不能当现成 App |
| 打包 | `build/Hephaestus.spec`、`installer/Hephaestus.iss` 只配置 Windows；`mobile/package.json` 只有 TypeScript/Node 类型 | Linux/macOS/Android/iOS 都需要各自真实构建链 |

Windows 数据默认位于 `%LOCALAPPDATA%\Hephaestus`（数据库 `hephaestus.db`、附件、日志、备份）；Web 默认 `data/hephaestus.db`。不应把该真实目录用于测试。

## 3. 平台绑定在哪里

- `desktop/runtime.py`：WebView2 版本读取依赖 Windows 注册表。
- `desktop/paths.py`：Windows 数据根与 SQLite URL 规则。
- `desktop/single_instance.py`：首选 Win32 CreateMutexW，另有回环套接字回退；后者不是桌面级单实例互斥的完整证明。
- `desktop/dialogs.py`：Win32 MessageBoxW，非 Windows 分支只是 stderr 回退，不是可用 GUI 提示。
- `desktop/main.py`：pywebview/WebView2 窗口、Capability bridge、关窗 pagehide 等待、维护桥与导出对话框。
- `build/Hephaestus.spec` / `installer/Hephaestus.iss`：Windows PyInstaller/webview winforms 与 Inno Setup。根 `requirements.txt` 没有通用 Linux 桌面依赖全集，不能因源码可 import 就宣称支持 Linux。

## 4. AI 架构现状（已核实源码）

- 真实适配器只有两套：`app/v2/ai/adapters.py` 的 OpenAI-compatible（`/models`、`/chat/completions`，Bearer、非流式/SSE）与 Ollama（`/api/tags`、`/api/chat`，非流式/NDJSON）。`openai`、`deepseek`、`qwen`、`custom` 等都复用 OpenAI-compatible；`anthropic`、`gemini` 在契约枚举中存在，但当前抛 `unsupported_provider`。
- `/providers/{id}/models` 与 `/test` 当前都走 `adapter.list_models`。模型列表成功不等于实际聊天、流式、工具调用、结构化输出或视觉能力已验证。
- `app/v2/ai/chat.py` 的普通聊天上下文从当前会话的 Message 表取（历史限制为 30 条、24,000 字符）；无工具授权时仍无笔记进入 prompt。2026-12-23 仅当本轮显式授权时经 `NoteToolService` 把受限只读结果作为 tool 消息回传，附件不在此路径。原审计描述的是改动前基线。
- 2026-12-23 新增 `allowed_tools` 请求字段（最多 3 个不重复只读名）、适配器工具 payload 与 `tool_calls` 解析、多轮计预算循环与瞬时 SSE 轨迹；无附件读取、无提案/批准/apply/audit/undo 路由或新表。
- `AISecurityMiddleware` 保护 `/api/v2/ai`：Host/Origin、Capability、SSRF/重定向/DNS pinning、请求体/限流等；它是进程级 API 边界，不是按笔记、按工具或按用户的授权。
- 传统 `/notes`、`/api/state`、`/api/v2/notes|tags|settings|attachments|backup` 没有用户登录认证；只绑定回环并不构成可远程暴露的认证方案。

## 5. 密钥与数据保护现状

- Provider 配置表只存 `key_ref`（随机引用），公开 API 只返回 `has_key`；创建时忽略客户端指定引用。
- `app/v2/ai/secrets.py`：Windows 默认是受锁 JSON 文件 + DPAPI `CryptProtectData/CryptUnprotectData`，不是 Windows Credential Manager/keyring；可选 keyring/secret-tool/macos/file/memory 后端用于不同环境或测试。存储失败应 fail-closed。
- 未发现已知路径把密钥明文持久化到 DB/GET/日志/校验回显；密钥必然在调用进程内存与发往 Provider 的 Authorization 中出现。
- DPAPI 只保护密钥，不保护笔记正文、聊天记录、提案或审计。当前笔记/聊天在 SQLite 中依赖 OS 文件权限/磁盘加密；不是端到端加密。
- macOS 的 CLI 凭据传递、Windows 文件继承 ACL、同机恶意进程/同源 XSS 等残余面已有历史安全文档记录；跨平台必须重新审计，不能直接照搬。

## 6. 多客户端与冲突基础

| 已有 | 不等于 |
| --- | --- |
| V2 notes 有 `revision`；普通 update 可携带并校验 revision | 不是所有写操作/字段的原子 CAS；favorite/trash/restore 与附件上传没有统一版本语义 |
| 前端浏览器的 pending journal 用于崩溃/刷新后恢复本地保存 | 不是可跨设备的 outbox/变更日志 |
| `static/dataport.js` 把 HTTP 409 转成 `ConflictError` | 没有同步合并、变更游标、tombstone、设备身份或重放协议 |
| 备份在线快照 + 附件/manifest SHA256 | manifest 无密码学签名，备份不是多端合并协议 |
| 批量 ZIP 导出 Markdown/附件/元数据 | 没有等价的无损导入往返；不能当备份/同步替代 |
| SQLite busy_timeout、按数据库路径 OS 建议锁 | 只协调遵守协议的本机进程，不提供网络一致性或跨设备锁 |

源码审计还确认：`update_note` 的 revision 检查与其后的 ORM commit 不是 SQLite 层原子比较并交换；AI apply 或多端同步需要服务端状态条件更新/`BEGIN IMMEDIATE`/显式冲突策略，不能直接依赖现有可选 revision。

2026-12-26 后续：AI assistant 生成生命周期已在自己的 owner 方法中使用 SQL 条件 UPDATE，stop/完成/错误只有一个持久化终态胜出；这不使 notes revision 检查原子化，也不提供 AI 写入、同步或通用审批幂等。

## 7. 数据迁移、备份与真实用户数据

- V2 初始化使用 `create_all`；schema 版本为固定 1，尚没有通用 ALTER/升级/回滚链。新增 AI 提案/审计/同步表不能靠悄悄 `create_all` 或重建库上线，必须先有版本化迁移、备份校验、演练、显式授权。
- 旧 V1 与 V2 并存；旧库不自动变成完整 V2。`bootstrap_empty_v2` 只面向全新空库。真实用户库基准与此前记录不同，但差异在本轮/前轮写入前已存在；本轮保持只读一致性校验。
- 备份/恢复已有真实实现和本机验证，但数据库、附件、manifest 并非单一事务原子替换；无签名；破坏性恢复/维护须单独授权与真实 GUI/VM 验证。

## 8. 测试与发布证据

- 现有仓库有 Python 的 V2 API/DataPort/AI/备份/桌面/安装包测试，Node 的 DataPort/搜索/聊天前端单元，以及 TypeScript 的少量 Node 内存 SQLite 契约测试。
- CI 的通用 job 是 Ubuntu/Python 3.12 `pytest`；Windows 构建验证 job 只选安装包/备份/部分桌面测试；没有 Android/iOS/Linux 客户端 CI，也没有通用 Node/tsc 验证。现有 6 个移动契约测试不是原生验收，也未覆盖附件上传/下载/删除全生命周期。
- V2.0.2-rc.1 已有本机打包/安装升级/卸载/重启等历史验收；干净 Windows VM、真实缺少 WebView2、代码签名等仍是未完成项。
- **本次实际新增执行（2026-12-22）**：`tests/test_v2_ai_tools.py` 19 passed（0.74s，仅内存 SQLite，无网络）；含新工具层的 6 个定向 AI/DataPort/契约套件 106 passed、1 skipped、2 warnings（8.12s）；随后完整 `pytest -q` 240 passed、1 skipped、2 warnings（275.49s，沿用已验收的候选 onedir/安装包做现有安装包回归，并未重建候选）。skip 为既有 Windows/DPAPI 条件负测；warning 为既有的 Starlette/httpx 弃用及重复 OpenAPI operation ID。Python `compileall`、现有四个前端脚本 `node --check` 通过；测试后真实用户 DB 的大小、mtime、SHA256 与测试前一致。未运行真实 Provider、Android、Linux、iOS、Google/Apple 签名或真实用户库迁移。

## 9. 结论与下一步

V3 不应从重写开始。最稳妥的推进顺序是：先把 AI 只读能力接到受控工具/授权上，再补写入提案与审计所需的持久化/迁移；同时把 Android 的 TS 内核放入真实原生壳验证，Linux 提取平台适配器并在真实发行版验收，最后在 macOS/Xcode 条件下做 iOS。跨设备同步必须独立设计/验证，不把当前 revision/journal 直接包装成同步协议。对应方案见[平台路线](platform-roadmap.md)、[AI 与密钥](ai-agent-security.md)、[工具治理](tool-governance.md)、[同步边界](sync-design.md)与[实施计划](delivery-plan.md)。
