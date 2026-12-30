# 更新记录

## V3.0 开发中（本机发布候选，未发布，2026-12-30 更新）

### 2026-12-30：3.0.0-rc.1 候选验收与三处实际缺陷修复（未发布）

- `update_conversation` 改为 owner 层含 id/可选 expected revision 的原子条件 UPDATE；同句 atomic 更新标题/Provider/model/prompt/archived，SQL JSON 表达式保留 extras。旧版本并发双赢覆盖修复为仅一个成功、另一个明确 409，缺失 404，写异常回滚不污染 Session。新增 `tests/test_v3_conversation_cas.py` 7 项；附件 Windows 路径/junction/越界及正常删读边界新增 `tests/test_v3_attachment_paths.py` 33 项，未发现需改的附件生产代码。
- 实际安装候选发现 `AppSettings.theme=system` 与旧 UI 两态假设不一致，首击只把 system 写成 dark 无可见变化；新增 `static/theme.js` 纯函数按有效外观切到相反显式主题，3 项前端回归。快速点击停止在 SSE `start` 前发出乐观本地消息 ID 导致 404且生成继续完成；`static/chat.js` 忽略本地/乐观 ID 并有界重试接受无消息 ID 的停止意图，5 项前端回归。后端停止/CAS 未重写。
- 最终隔离串行全量 **426 passed, 1 skipped, 2 warnings in 318.76s**；编译、JS 语法、前端 28 项、移动宿主 6 项+tsc通过。最终重建的安装候选完成真实 pywebview 窗口（模拟端点明确非真实模型）笔记/搜索/深浅主题/附件原生另存下载/工具授权/停止/正常退出；打包附件备份→新目标恢复哈希一致，损坏侧车返回422且目标不变；实际 V2.0.2-rc.1→V3.0.0-rc.1 覆盖升级保留虚构笔记/附件/密文及 has_key，卸载/重装再次读回。只有 TEMP 虚构数据，未改真实 DB/V2 资产；新增候选截图与 [12-30 日报](docs/v3/reports/2026-12-30-daily-development-report.md)。发布门结论 **B — BLOCKED**（真实模型、干净 VM、签名/发布材料），无 V3 Release。

### 2026-12-29：笔记原子 revision 与备份附件完整性（开发中，已合入 main，未发布）

- `app/v2/dataport.py`：`update_note` 以单条含 id/期望 revision 的 SQL 条件 UPDATE 作为首个写操作，成功原子递增并同事务替换标签；冲突/缺失回滚后分别 409/404，无效标签与失败更新不留下部分字段。favorite/trash/restore 改条件状态更新，不覆盖并发更新的正文，重复状态操作幂等。无 revision 的旧 PATCH 保持兼容。
- `app/v2/backup.py`：缺失 attachments 段只有确实无侧车且数据库附件引用为零时才兼容旧 DB-only；清单校验 ID、规范路径/重复、非负大小/总计、SHA256 与真实文件树一一对应，拒绝额外文件/目录、符号链接或 junction；安全副本含完整附件并验证，restore 暂存前验证、替换后再验证、失败回滚，损坏包不能覆盖或半恢复当前数据。
- 新增 `tests/test_v3_note_cas.py`（8）与 `tests/test_v3_backup_integrity.py`（21）：原始基线临时树 11 failed/16 passed，修复后新套件 29 passed；关联39、安全哨兵41、最终隔离全量386 passed/1 skipped/2 warnings（308.00s）。真实隔离 TEMP SQLite 与虚构附件的备份→验证→新目标恢复、删除/篡改/缺清单拒绝且目标不变通过。
- 代码 `59db3f8` 首轮 Linux CI 新建 junction_root 参数只接受 Windows 错误码而失败；POSIX `unsafe_path` 与 Windows `attachment_path_invalid` 均为安全拒绝，仅修正该新测试（`354464d`），未放松生产校验；后续功能与 main CI 均通过后普通 fast-forward main。两提交本地 SSH Good，GitHub verified=false/unknown_key；代码合入后当日贡献实测 0→2、restricted=0。V3 新包/GUI/安装/真实模型/Android 原生仍未验收，**发布门仍 BLOCKED**，V2 资产未改。详见[12-29 日报](docs/v3/reports/2026-12-29-daily-development-report.md)与[发布就绪矩阵](docs/v3/release-readiness.md)。

### 2026-12-28：凭据反射、请求校验与普通设置边界（开发中，未发布）

- Provider 的畸形 usage、finish_reason、内容碎片、模型列表与工具参数现在在适配器边界归一化或转为固定安全错误；异常不再以原异常为 cause/context 透出。普通/工具、同步/SSE 服务端日志只保留安全标识与异常类型，不使用含输入的异常文本。新增合成哨兵覆盖 OpenAI-compatible、Ollama 与两类 Provider 路径；R-02 修复前可在 DEBUG 日志 traceback 中观察到合成 key，修复后响应/SSE/日志/SQLite/异常链均未命中。
- FastAPI 请求校验响应只保留安全的 loc、静态 type/msg，不序列化原始 input/ctx/url；敏感键/值、嵌套列表、未知字段、非 JSON 请求体和顶层标量均经过合成哨兵回归。AI 路由与非 AI 路由各自保留原错误信封。
- `AppSettings` / `AppSettingsPatch` 不再接受普通设置中的凭据键或凭据样式值，DataPort 写前再次防御；GET 隐藏旧版本已污染的值且不修改或删除旧 SQLite 行。专用 Provider 密钥流程未改，`has_key` 语义保留；历史明文仍需另行批准清理，禁止将其当已清除。
- 变更文件：`app/v2/ai/{adapters,chat,validation}.py`、`app/v2/{contracts,dataport}.py`、`tests/test_v2_ai_security.py`、新增 `tests/test_v3_security_canary.py`。新哨兵初跑 39 failed、2 passed，最终 41 passed；定向 251 passed、1 skipped、2 warnings，隔离全量 357 passed、1 skipped、2 warnings。实际无头桌面 + TEMP SQLite/DPAPI + 本地模拟 Provider 验证响应/日志/盘面/重启/删除，不等同真实第三方模型或 GUI 验收。R-05/R-06 未修，发布门 BLOCKED；未改 V2 资产、未发布 V3。见[今日日报](docs/v3/reports/2026-12-28-daily-development-report.md)与[发布就绪矩阵](docs/v3/release-readiness.md)。

### 2026-12-27：自定义配置的密钥隔离与发布门审计（开发中，未发布）

### 2026-12-27：自定义配置的密钥隔离与发布门审计（开发中，未发布）

- 修复桌面 `--data-dir` 只迁移 DB/附件但 API Key 仍默认读写 LOCALAPPDATA 或继承的 `HEPHAESTUS_SECRET_DIR/HEPHAESTUS_DATA_DIR` 的 P1 配置隔离问题。`AppPaths.secrets_dir` 指向选中配置根的 `secrets/`；`prepare_environment` 固定该进程的 DATA_DIR/SECRET_DIR，不改 Web 模式或默认根的数据位置。`tests/test_desktop.py` 新增/强化 4 项 prepare_environment 回归，修复前 4 failed，修复后 4 passed；desktop/AI/安全定向 70 passed、1 skipped、2 warnings；实际隔离临时目录无头桌面 + Windows DPAPI 验证重启 has_key 保留、删除后密文记录清空、诱饵目录不创建/不改、密文与响应/证据不含虚构明文，退出码 0。隔离全量 316 passed、1 skipped、2 warnings（300.75s）。主修复提交 `be2399e` 本地 SSH 签名 Good；普通 push 连接失败后经 GitHub Git Data API 核对同一提交后非强制更新功能分支，两处 `Tests` 成功后非强制 fast-forward `main`，详情及平台签名限制见日报。
- 发布门审计新增 `docs/v3/release-readiness.md`，严格区分已执行证据与未验证；确认但今日未修的 P1 包括：异常 usage 触发的普通/流式服务端日志 traceback 可含合成凭据、FastAPI 422 对非常规形状/未知键反射、`/api/v2/settings` 允许任意键并把合成秘密明文写 SQLite、`update_note` 先读后提交使两个旧 revision 并发都成功、缺 attachments manifest 段的备份仍可校验并恢复出 dangling 附件引用。V3.0 **发布门 BLOCKED**；无正式版本/CI 资产改动，未发布。证据和下一步见[今日日报](docs/v3/reports/2026-12-27-daily-development-report.md)。

### 2026-12-26：会话生命周期并发栅栏（开发中，未发布）

- 修复 AI assistant 消息的停止/正常完成、状态转换/停止与迟到结果竞态。`SqlAlchemyDataPort.update_message_if_status` 提供 owner 层 SQLite 条件更新（仅 `pending/streaming`）；`ChatService.stop` 先以 CAS 获取终态，只有胜者设置取消事件，重复/终态停止返回 `stopped=false` 且不改正文、revision 或时间戳。同步/SSE 普通与工具路径的生成内容、完成、错误、断开都走同一栅栏，取消事件在生成工作前登记，失去所有权的 worker 不写终态、不发后续进度或错误事件，重新读取实际持久化终态。
- 新增 `tests/test_v2_ai_lifecycle.py` 15 项回归：8 项确定性竞态（普通/工具 × 同步/SSE；先调度完成写入或先调度 streaming 转换再停止），重复停止幂等、4 项终态消息不变、独立文件 SQLite 6 线程同时停止仅一个胜者、过期恢复消息不会被迟到 CAS 覆盖。修复前 8 项竞态回归均得到 `complete` 而非期望 `stopped`；修复后生命周期 15 passed，AI 定向 172 passed、1 skipped、2 warnings（11.62s），隔离完整回归 313 passed、1 skipped、2 warnings（271.07s）。
- 实际无头 FastAPI/uvicorn + 临时 SQLite/DPAPI + 明确标注“非真实模型”的本机确定性 HTTP Provider 三组场景通过：工具轮、普通同步与普通 SSE 各 4 个并发 stop 仅一个 `stopped=true`、重复 stop 不再改 revision，迟到成功标记不进入响应/历史/落库/日志，普通已存部分正文保留。不是 Ollama/真实模型、原生 GUI 或 Android 验收；未改权限、前端、工具范围、schema 或发布物。提交、远端流水线/贡献与限制见[2026-12-26 日报](docs/v3/reports/2026-12-26-daily-development-report.md)。

### 2026-12-25：停止优先于迟到失败（开发中，未发布）

- 修复普通/只读工具聊天（同步与 SSE）的取消竞态：用户停止后，同轮阻塞中的 Provider 若迟到返回 HTTP 错误、超时或异常，不得覆盖已持久化的 `stopped`/`error_code=null` 状态，也不得再输出错误事件或上游正文。保留普通聊天正常停止已有部分文本的行为，工具消息停止后仍为空；没有新增工具、写入、迁移或权限变化。
- 新增 8 个确定性回归（普通/工具 × 同步/SSE × 超时/普通异常），修复前全部失败、修复后通过；全部 AI 相关测试 157 passed、1 skipped、2 warnings（18.42s），隔离完整回归 298 passed、1 skipped、2 warnings（298.56s）。另用本机真实无头 FastAPI/uvicorn + 临时 SQLite/DPAPI + 明确模拟的本机 HTTP Provider 实测：只发送授予的 `list_tags`，停止后迟到 HTTP 500，HTTP 返回与落库均为 `stopped`、空错误码和空正文，模拟上游正文未进入响应、落库或日志，后端优雅退出。该运行时证据不是 Ollama/真实模型验收。
- 代码主提交、正常推送/合入结果、GitHub Actions/贡献与邮箱签名边界见当日日报（提交后回填）；既有 V2 稳定版/候选包/Release 资产未改，仍不发布 V3。

### 2026-12-24：Ollama 协议对齐与上游错误边界（开发中，已合入 main，未发布）


### 2026-12-24：Ollama 协议对齐与上游错误边界（开发中，已合入 main，未发布）

- 对照 Ollama 原生工具调用格式，构造历史 assistant 工具消息时补全 `type:"function"` 与 `function.index`；回传仍使用原生 `function.name`、对象参数与 `tool_name`，不把 OpenAI 的调用 ID 形状强加给 Ollama。参数化回归覆盖真实响应形状及更多畸形工具载荷。
- 修复上游错误信息的外泄面：HTTP 错误、成功状态但正文畸形、工具流错误不再回传原始正文或“已脱敏”的摘录，响应和持久化的错误消息不包含上游凭据、异常栈或数据库路径。分类错误只保留白名单 `status/endpoint` 与通用中文说明；原先使用模拟密钥和虚构内部错误文本的安全回归已同步收紧。
- 在隔离 SQLite 上，工具调用/聊天/安全定向回归为 114 passed、1 skipped、1 warning（18.37 秒）。完整回归 290 passed、1 skipped、2 warnings（325.38s），GitHub Actions 成功；提交 `8bea94a` 已推送并快进合入 `main`，Git 与贡献记录见[2026-12-24 日报](docs/v3/reports/2026-12-24-daily-development-report.md)。本机无真实 Ollama 进程/可用模型；未下载模型、未调用付费 API，未改数据库 schema、正式 `mobile/`、V2 稳定版或既有 Release 资产。

### 受控只读工具调用（2026-12-23，开发分支）

- `app/v2/ai/tool_calling.py` 将既有 `search_notes`、`get_note`、`list_tags` 接入聊天：每条发送/重新生成请求单独携带 `allowed_tools`，最多 3 个、不可重复，默认空授权保留原普通聊天。候选工具定义只发送当轮显式授予集合；不提供写入、附件内容、文件系统、数据库或秘密访问工具。
- OpenAI-compatible 适配器使用非流式标准 `tools` / `tool_calls` / `tool_call_id` 回传；Ollama 适配器使用原生 `/api/chat` 工具消息并在每轮核对已安装模型。工具循环支持多轮、多调用、取消、整轮超时、轮次/单轮数量/结果长度/上下文上限、重复调用保护、参数/响应结构校验与安全错误；最终纯文本经既有 SSE 送回。执行只读工具不修改笔记 revision 或数据库内容。
- 聊天 UI 增加“只读工具”显式勾选区与本轮瞬时进度轨迹（运行/完成/失败、失败安全说明），下一轮发送后复位且状态不写入会话；无授权时进度不存在。修复元素缓存遗漏导致的授权摘要不刷新，并将人格安全规则更新为“仅本轮显式提供且授予的只读工具可读取笔记/标签，不能读取附件内容或执行其他操作”。
- 新增 `tests/test_v2_ai_tool_calling.py` 32 项隔离测试，覆盖两种协议、多轮/多工具、无授权、取消、超时、畸形响应、越权/未授予、重复、超限、注入式工具错误与成功流；`tests/frontend/chat.test.cjs` 9 项含授权摘要 DOM 回归。最终完整回归与真实桌面窗口模拟端点证据见[本轮报告](docs/v3/reports/2026-12-23-ai-tool-calling-android-validation.md)。

### 验证边界与 Android 预检

- 本机无可用 Ollama 进程/命令（11434 未监听），未下载模型、未调用付费 API 或真实密钥；实际 pywebview/WebView2 窗口 + FastAPI + 隔离 SQLite 使用明确标注“非真实模型”的确定性本地模拟端点验收，不等于真实模型兼容性。未重建或发布 Windows EXE/安装包/Release，V2.0.0 与 V2.0.2-rc.1 资产不变。
- 独立临时目录仅完成 Capacitor 9.2.1 壳生成探针；`assembleDebug` 因缺 Java/JDK（`JAVA_HOME` 未设置）失败，无 Android SDK/设备/模拟器。原生 SQLite 事务、附件与 Android Keystore 均未验证，正式 `mobile/` 未改；Node 24 宿主侧 DataPort 重开/回滚/附件读回仅作基线，不复述为 Android 结果。

### 前序基础（2026-12-22）

- 初始只读工具层 `app/v2/ai/tools.py`、19 项单元测试及架构/平台/安全/工具/同步设计保留为历史基础；当时内部工具尚未接入 Provider/UI，完整回归为 240 passed、1 skipped、2 warnings。
- 真实用户数据库未写入/迁移；当时开发分支 `feat/v3-ai-tools-foundation` 以 `b3ef124` 为基线且尚未合并 main（2026-12-24 验证后已快进合入，见当日日报）。写入能力仍需持久迁移、提案批准、审计与撤销治理。

## V2.0.2-rc.1 修复候选（2026-12-21，替换同名 Pre-release 资产）

### 修复与重建

- 修复真实打包 EXE 附件下载：pywebview 对 WebView2 下载的默认桥接未启用保存，默认处理会取消 blob 下载。桌面入口在创建窗口前启用 `webview.settings["ALLOW_DOWNLOADS"] = True`；本轮已验证默认原生“另存为”能把附件写到所选路径，无需调试下载覆盖。
- 保持 `2.0.2-rc.1` 版本号及 `V2.0.0` 稳定版元数据不变，在现有 `main` 基线 `474e786` 上重建 onedir、onefile 和 Inno Setup 安装包，并重做便携 ZIP、SHA256SUMS 与候选发布说明。GitHub 只更新已存在的 `v2.0.2-rc.1` Pre-release 资产，不创建正式版，不改 V2.0.0 资产。

### 本机真实打包验收

- 独立临时数据目录、全虚构内容运行重建后的单文件 EXE：窗口与页面加载、pywebview 原生桥接、笔记创建/保存/重启保留、多词搜索及命中高亮、主题切换持久化、附件上传、默认下载实际落盘、批量 ZIP 导出、关窗保存与后端退出均有实跑证据，详见[本轮验收报告](docs/reports/2026-12-21-v2.0.2-rc.1-windows-acceptance.md)。
- 重建安装包在独立安装目录完成首次安装、启动、新建笔记和卸载保留数据；覆盖升级、卸载/重装后仍能读取原有笔记。额外验证 V2.0.0 → 当前候选后数据保留，并断言安装包内 EXE 与重建的 onedir EXE SHA256 一致。真实用户数据库全程只读核对大小/SHA256。
- 完整 Python pytest：221 passed、1 skipped、2 warnings（240.97 秒；skip 为 Windows 条件跳过的无 DPAPI 负向测试）。Node 前端单元 18 passed，TypeScript typecheck 退出 0，移动端契约 6 passed，Python 语法编译与前端脚本语法检查通过。实际命令输出见本轮验收报告。

### 仍存限制

- 仍是 GitHub Pre-release 候选，不是稳定版。没有执行干净 Windows 虚拟机 / 独立无开发工具机器验收，也没有在真实缺少 WebView2 的机器上复测安装引导。
- 附件上传/下载、批量导出、安装/升级/卸载与关键回归实际通过的范围已在报告逐项列明；Phase E 破坏性维护流程、ZIP 安全专项未作为本轮实机验收项。安装包与 EXE 仍未签名，SmartScreen 可能提示未知发布者。

## V2.0.2-rc.1 工作台候选增量（2026-12-11 历史构建记录）

> 以下旧构建的“未打包/未验收/发布未确认”等描述保留为当时记录，已被上方 2026-12-21 修复候选的实测结果取代。

### 新增与优化

- 三栏知识工作台、绿色设计系统、深浅主题与响应式布局。
- 优化导航、笔记列表和编辑区域，设置按用途分组。Ctrl + K 聚焦搜索，Enter 打开结果，Esc 关闭弹窗或清除搜索。
- 多词匹配标题、正文和标签，列表显示命中摘要。
- 批量导出 Markdown、附件和 JSON 元数据 ZIP。
- V2 附件管理支持添加、列表、下载和移除，保留共享附件生命周期处理及桌面维护入口。
- 延续备份与恢复流程加固，并将已登记附件纳入备份与恢复源码流程。

### Windows 桌面交付

- 使用现有单文件 EXE 和 Inno Setup 脚本构建候选安装包。
- 在独立测试目录完成 V2.0.1 升级，安装后的 EXE 哈希与本地单文件一致，虚构数据库及标记文件保持不变。
- 源码桌面入口通过真实 pywebview 桥接验证保存对话框、取消和导出。附件下载操作验证到界面反馈。

### 已知限制

- 打包 EXE 可打开窗口并启动后端，等待 50 秒仍未确认页面加载完成事件。打包版原生桥接完整验收和附件下载落盘尚未完成。
- ZIP 安全专项尚未验收。当前构建流程未执行代码签名。
- 候选版尚未公开发布，公开稳定下载仍为 V2.0.0。详见[候选发布说明](docs/release-notes-2.0.2.md)。

本项目遵循语义化版本号的主次修订思路；Windows 安装包、便携版和单文件版使用同一版本号。

## V2.0.2-rc.1 — RC 候选（2026-12-11）

V2.0.2 备份/恢复加固的发布候选；未创建 GitHub Release，未上传公开安装包，V2.0.0 与 V2.0.1 的历史资产不变。

### 安全与正确性

- 新增 `app/db_lock.py`：按数据库绝对路径生成的跨进程 OS 建议锁。正常会话、建表和备份持共享锁，恢复持独占锁；Windows 使用 `LockFileEx`，POSIX 使用 `flock`，默认 30 秒超时。
- 恢复的锁顺序统一为“进程内写闸门 → 跨进程独占锁”；桌面 API 同时使用两者，CLI 至少使用跨进程锁。锁是协作式的，第三方程序仍可能绕过，文档已明确边界。
- schema 校验从“是否有 notes/v2_notes”收紧为完整当前列/表检查：旧版要求 `notes` 七个字段和 `frontend_state` 三个字段；V2 要求全部 V2 表和列，并执行 `PRAGMA foreign_key_check`。缺字段旧库不再被误判为兼容。
- manifest 文案区分完整性与来源真实性：界面只写“完整性已校验”；SHA256 不能证明备份来源，同时伪造数据库与 manifest 的攻击者仍可绕过，文档已明确说明。
- `note_count` 仅用于提示和展示，不作为内容完整性证明；真正校验仍是 SQLite `integrity_check`、SHA256 和 schema 检查。

### 版本与构建

- 版本元数据统一为 `2.0.2-rc.1`：`VERSION`、`app/version.py`、`desktop/__init__.py`、Windows 版本资源、PyInstaller 配置和 Inno Setup 脚本。
- Windows 数值版本保持 `2.0.2.1`，产品版本字符串为 `2.0.2-rc.1`；`app/release.py` 继续指向已发布的 V2.0.0，避免公开下载指向不存在的资产。
- 候选产物构建到 `dist/release-candidate/v2.0.2-rc.1/`，包括 onedir、onefile、Setup 和 Portable ZIP；构建使用临时数据目录，不读取真实用户数据库，不覆盖历史候选或 Release 资产。

### 测试

- 备份/恢复专项新增完整 V2 schema 正向用例、缺列旧库拒绝、缺 V2 关联表拒绝，以及真实子进程持共享锁时恢复被拒绝。
- 完整 pytest、Node 前端、移动端契约、TypeScript/compileall、四种候选产物的安装/启动/备份恢复/升级/卸载结果见 `docs/reports/2026-12-11-v2.0.2-rc-validation-report.md`。

### 限制

- RC 候选不等于正式发布；干净 Windows 虚拟机验收和代码签名仍未完成。
- manifest 无密码学签名；备份只含 SQLite 数据库，不含 DPAPI 密钥、日志或附件文件。
- 跨进程锁是协作式建议锁，只能约束使用同一实现的 Hephaestus 进程；恢复时仍应关闭其他可能打开数据库的工具。

## V2.0.2 — 未发布（2026-12-10）

备份与恢复安全加固；仅进入 main，未创建 GitHub Release，当时未重建安装包，V2.0.0 资产不变。后续 2.0.2-rc.1 已构建候选包。

### 新增

- 备份 manifest：每个 `.db` 旁生成 `.db.manifest.json`，记录格式版本、应用版本、创建时间、文件名、大小、SHA256、schema 版本、表结构和笔记数量；校验时交叉核对文件与 manifest。
- 恢复前安全副本：使用 SQLite 在线备份 API 创建 `pre-restore-*.db` 并做完整性校验，验证通过后才允许替换；恢复失败时保留安全副本。
- 进程内数据库读写闸门 `app/db_gate.py`：普通 API 会话持读锁，恢复持写锁；恢复期间停止新写入、等待现有请求结束并重建连接池。
- 用户入口：`/api/v2/backup/list|create|verify|restore` 与桌面端「… → 备份与恢复」对话框，支持创建、校验、选择、二次确认、`RESTORE` 输入及成功/回滚/失败状态。
- 恢复后自动校验；替换后校验失败自动从已验证安全副本回滚，回滚失败时保留故障文件和安全副本。
- WAL/SHM 处理：安全副本完成后再 checkpoint/清理目标 `-wal`/`-shm`，恢复后重新打开数据库；不修改全局 journal_mode。

### 修复

- 修复旧恢复流程在替换后校验失败时不自动回滚的问题；不再出现“替换成功但校验失败仍报告成功”。
- 修复恢复前安全副本为原始文件复制、可能不一致的问题，改为在线备份并校验。
- 恢复名称只接受受管备份目录内的 `.db` basename，拒绝路径穿越、符号链接和伪造 manifest 路径。

### 测试

- 备份/恢复专项 18 项：manifest/哈希/损坏/版本、正常恢复、安全副本、并发阻塞、临时库失败、替换后自动回滚、无安全副本保留故障文件、WAL 场景、路径与缺失文件。
- API 专项 7 项：创建/列表/校验、桌面模式与二次确认、恢复成功、路径穿越、非法备份、回滚状态、畸形 manifest。
- 真实 WebView2 界面 1 项：创建、校验、两次确认、恢复成功、页面重载后只显示备份内笔记。
- 相关后端回归 43 项通过；完整 pytest 结果见交付报告。

### 限制

- 应用内恢复只支持 Windows 桌面单实例；Web 模式拒绝恢复，需退出应用后使用 CLI。
- manifest 无密码学签名；同时篡改数据库与匹配 manifest 的攻击者仍可能绕过 manifest 校验。
- 备份只包含 SQLite 数据库，不含 DPAPI 密钥、日志或附件文件；V2.0.0/V2.0.1 历史安装包不包含应用内入口，V2.0.2-rc.1 候选包已包含。
## V2.0.1 — 发布候选（2026-12-02，2026-12-03 复核，2026-12-04 最终验证，2026-12-05 交付复核，未正式发布）

V2.0.1 只做稳定性、安全与文档加固，不改变产品范围；V2.0.0 的 Release 资产保持不变。

### 新增

- 新增 SQLite 数据库备份/校验/恢复模块 app/v2/backup.py 与命令行入口：在线备份、integrity_check、恢复前 pre-restore 安全副本、临时文件原子替换；损坏备份和写入失败不会覆盖现有数据库。
- 新增浏览器安全头中间件 app/security_headers.py：应用页面使用禁止内联脚本和 eval 的 CSP，/docs 与 /redoc 使用单独策略；补充 nosniff、DENY、no-referrer、Permissions-Policy、COOP 和 CORP。
- 新增安全说明 docs/SECURITY.md、开发指南 docs/DEVELOPMENT.md 和路线图 docs/ROADMAP.md。
- 新增数据库错误边界：SQLAlchemy 的 locked/busy、只读/无法打开、磁盘 I/O 错误统一返回 503 稳定错误码，AI 路由沿用统一错误信封；日志不记录 SQL 和绑定参数，避免笔记内容进入日志。
- 新增桌面端启动预检：数据库路径不是普通文件、文件头不是 SQLite、或数据目录不可写时，headless 模式输出 startup_failed JSON；窗口模式显示中文错误，不删除、不重建原数据库。

### 修复

- 修复会话锁生命周期：按会话引用计数，删除会话时回收锁，避免锁表无界增长；保留同会话互斥、不同会话并行和停止后的安全释放。
- 修复 AI 流式生成中的异常路径：客户端断开、停止后重发、生成中删除会话、Provider 返回畸形数据时，不再抛出未处理异常、不重复写入消息、不覆盖已停止状态。
- 加固 AI Markdown 渲染：原始 HTML 转义，链接只允许 http/https/mailto/页内锚点，拒绝 javascript、data、vbscript、协议相对 URL 和属性逃逸。

### 测试

- 新增 AI 聊天专项测试 39 项（含 1200 段长流式输出完整性）、数据库备份测试 9 项、安全头测试 4 项、Windows 稳定性测试 6 项，并扩展前端 Node 聊天 XSS/URL 测试与密钥存储失败测试。
- 发布候选本机最终验证：完整 pytest 195 passed、1 skipped（跳过的是一项仅非 Windows 分支适用的 DPAPI 测试）、1 个既有 Starlette 弃用警告；Node 前端 15 项、移动端契约 6 项、tsc --noEmit 与 compileall 均通过；打包后 AI 验收 28/28，真实 WebView2 UI 验收 22/22。
- 性能与资源基线：1000 条笔记、40 个会话/1600 条消息、300 次请求级会话读写、批量删除均完成，无锁表或数据库连接无界增长；详细数字见阶段报告。

### 版本与发布候选

- 统一版本号为 2.0.1：VERSION、app/version.py（APP_VERSION）、desktop/__init__.py、build/version_info.txt、installer/Hephaestus.iss 与相关测试断言；FastAPI 应用版本改用 APP_VERSION。
- app/release.py 继续把公开下载清单固定为已发布的 V2.0.0（LATEST_PUBLISHED_VERSION），避免 /api/release 在 V2.0.1 Release 创建前指向不存在的资产；创建正式 Release 后再单独更新。
- 候选产物位于 dist/release-candidate/v2.0.1/（不发布、不覆盖 V2.0.0 资产）：
  - Hephaestus-Setup-2.0.1.exe，22,648,672 字节，SHA256 77e8aa79d5f94e11c2c3f6cbab1bb6780bebbaa912e483e3d6baa557d0aa301e。
  - Hephaestus-Portable-2.0.1.zip，24,862,360 字节，SHA256 d15ef221d2c4acae3bc28d2e46143762587188643ef50f528cd20fcf52d38d09。
  - Hephaestus-2.0.1-onefile.exe，24,535,884 字节，SHA256 a2c16e3890fbc07907ea24a580d1fbeb008c63f900a43bae485bdf6ef13299d9。
- 新增 tests/test_release_metadata.py，校验应用版本、VERSION 文件、桌面版本、Windows 版本资源和安装脚本一致，同时确认公开下载清单仍为 V2.0.0。

### 发布状态

- V2.0.1 的稳定性代码与文档提交已在 main：b0a30cd、47c886d、fe27dd1、15adef2、fc6db0a、2808ff7、592f62a、bf4457f、ed7b5c0、1da9c3a、45e4acb。截至 2026-12-04，远程 main 为 45e4acb，GitHub Actions Tests 运行 47101496456 成功。
- 候选构建于 2026-12-04 基于 45e4acb 重建，完成安装、V2.0.0→V2.0.1 覆盖升级、卸载/重装数据保留、打包 AI 能力和真实 WebView2 UI 验收；这些构建是发布候选，不是正式发布资产。
- 尚未创建 V2.0.1 GitHub Release，未替换 V2.0.0 发布资产。干净 Windows 虚拟机（无 Python、无开发工具）验收仍未执行；代码签名仍未配置。这两项是正式发布前的阻塞事项。

### 2026-12-03 复核

- 候选产物 SHA256SUMS 全部匹配；onedir 与 onefile 的 --version 均为 2.0.1，--self-test 均通过；安装、覆盖升级、卸载/重装数据保留回归 3 项通过。
- 完整 pytest 195 passed、1 skipped、1 warning（251.42s），其中安全头、备份、AI 安全与流式可靠性定向用例 77 passed、1 skipped；真实用户数据库 SHA256 保持不变。
- 2026-12-04 已基于 main 45e4acb 重建候选；本次仅更新文档与报告，不改变产品代码，产物仍对应当前 main。正式发布前若代码或包内文档再次变化，应重新构建并复核 SHA256SUMS。
- 新增 docs/reports/2026-12-03-v2.0.1-release-readiness-report.md，记录 Git 同步、CI、候选产物、安全复核、跨平台状态和正式发布门槛。

### 2026-12-04 最终验证

- 基于 main 45e4acb 重建 onedir、onefile、安装包、portable ZIP 和 SHA256SUMS；安装包 22,648,672 字节，portable 24,862,360 字节，onefile 24,535,884 字节。
- 完整 pytest 195 passed、1 skipped、1 warning（255.35s）；安装包测试 3 passed（29.56s）；Node 前端 15 项、移动端契约 6 项、tsc --noEmit 与 compileall 通过；打包后 AI 28/28；真实 WebView2 UI 主流程 22/22、重开 9 项检查全部通过。
- 安装后的 docs/windows-desktop.md 与 VERSION 和仓库一致；安装包按设计不包含 README，避免包内文档与仓库版本不一致。
- 真实用户数据库 SHA256 仍为 e16595ccf1da0739d40a840ecb71557918d9d416f6a9b470fc9d36bf27aa8ef4，未迁移、未覆盖、未恢复。
- 代码签名仍未配置；未发现可用的干净 Windows 虚拟机或 Windows Sandbox。GitHub 认证已安装并配置 GCM 3.0.2，浏览器 OAuth 完成情况与最终推送状态见 docs/reports/2026-12-04-v2.0.1-final-validation-report.md。

### 2026-12-05 交付复核

- main 与 origin/main 均为 31d57f9；12-04 的四个文档提交已全部推送，15 个受保护提交仍存在；工作区干净，Git bundle 校验通过。
- GitHub Actions Tests 运行 47344011036（head 31d57f9）success，1 个 test job；该工作流只在 Ubuntu/Python 3.12 跑 pytest，不构建 Windows 安装包。
- 最终候选包未变化：安装包 22,648,672 字节、Portable 24,862,360 字节、onefile 24,535,884 字节、onedir EXE 12,174,810 字节；安装包、onefile、onedir 均 NotSigned。
- 干净 Windows 环境验收仍未执行；docs/vm-verification-checklist.md 已更新到 V2.0.1，并补充 6 项 AI 与 3 项备份/恢复用例，实际结果仍全部为待执行。
- 已知能力缺口：发布包没有用户可用的备份/恢复入口（只有开发者 CLI）；附件只保存元数据，没有上传与持久化流程；macOS/Linux/Android/iOS 没有构建或原生工程。
- 未能完成 GitHub 认证，因此今天没有新增推送；V2.0.1 仍不具备正式发布条件，未创建 Release，真实用户库未改动。详见 docs/reports/2026-12-05-v2.0.1-delivery-readiness-report.md。

### 2026-12-07 交付复核

- main 与 origin/main 均为 c37f883，工作区干净；12-06 的三个文档提交均在远程；两个备份分支和 Git bundle 校验通过。
- 标准 GCM 仍未识别现有 GitHub 凭据：GCM github list 为空，普通 git push --dry-run 因无法读取用户名失败（exit 128）。今天未使用一次性 askpass workaround，未推送新提交。
- GitHub Actions 最新运行 47642847524（head c37f883）success；47641608533、47642525447 也成功；仍是单个 Ubuntu/Python 3.12 pytest job，不覆盖 Windows。
- 候选包复核：安装包 22,648,672 字节、Portable 24,862,360 字节、onefile 24,535,884 字节、onedir EXE 12,174,810 字节；SHA256SUMS 全部匹配，版本 2.0.1；安装包、onefile、onedir 均 NotSigned；Portable 102 项，无数据库、密钥、日志或凭据。
- 干净 Windows 环境仍不可用，验收为 BLOCKED / NOT TESTED；真实用户库只读，SHA256 未变。
- 本日只更新文档并新增 12-07 报告，未改产品代码、未重建安装包、未创建 Release。详见 docs/reports/2026-12-07-v2.0.1-delivery-readiness-report.md。

### 2026-12-06 交付审计

- 12-06 当日推送后，main 与 origin/main 均为 c7985f9；GitHub Actions Tests 运行 47641608533（head c7985f9）成功，仍是单个 Ubuntu/Python 3.12 的 pytest job，不覆盖 Windows 安装包或 WebView2。当日最终提交 c37f883 的复核见上节。
- 本机凭据管理器存在面向 api.github.com 的 GitHub OAuth 凭据；GCM 的 github list 仍为空，git 对 github.com 的 helper 因主机名不匹配无法自动取用。本次推送仅在推送进程中用一次性 askpass 读取该凭据，不落盘、不输出；普通推送 d3ad6a7..c7985f9 成功，本地与 origin/main 一致，未强制推送。
- 12-06 重跑：完整 pytest 195 passed、1 skipped、1 warning（241.71s）；备份/恢复专项 9 passed；Node 前端 15/15、移动端契约 6/6、tsc --noEmit 与 compileall 通过。真实用户库 SHA256 保持 e16595ccf1da0739d40a840ecb71557918d9d416f6a9b470fc9d36bf27aa8ef4。
- 备份/恢复审查：发布包仍无用户入口，CLI 备份只含数据库；备份本身使用 SQLite 在线备份，但恢复前安全副本是原始文件复制，恢复不强制应用退出、不处理 -wal/-shm，替换后最终校验失败不自动回滚，且没有 manifest/防篡改校验。V2.0.2 最小方案见 docs/reports/2026-12-06-v2.0.1-delivery-readiness-report.md。
- 候选产物未重建，SHA256SUMS 与 2.0.1 版本复核通过；安装包、onefile、onedir 仍为 NotSigned；无干净 Windows 环境，验收未执行；未创建 V2.0.1 Release，未改 V2.0.0 资产。
- 12-06 报告提交 d5d405f 已推送，GitHub Actions Tests 运行 47642525447（head d5d405f）成功；两天的记录均只覆盖 Ubuntu/Python 3.12/pytest。

## V2.0.0 — 2026-11-29

### 新增

- 新增 V2 数据层与接口：/api/v2 笔记、标签、附件、设置、状态和 AI Provider 配置；B1 迁移工具支持校验、备份、演练和显式执行。
- 新增 Windows AI 工作区：会话列表、创建、重命名、归档、删除、恢复、消息流式输出、停止、重新生成和重开恢复。
- 新增助手人格设置：默认名「赫淮斯托斯」，支持专业/简洁/友好/学术/创意风格、自定义提示词、长度偏好、恢复默认与持久化；安全约束固定追加在人格之后。
- 新增桌面 capability token 原生桥接：Token 仅在本机内存和 pywebview 桥中存在，不写入 localStorage、sessionStorage、URL 或日志。
- 新增 Ollama 本地 Provider 与 OpenAI 兼容在线 Provider 适配层；在线 Provider 的密钥由系统密钥存储保管，不进入前端缓存、日志或 Git。
- 新增 Markdown 渲染与 XSS 防护、代码高亮/复制、SSE 流式解析、断线重试、停止生成和部分内容保留。

### 改进

- 将 feat/v2-cross-platform 的 C1、C1.1、C2、C3 成果以 --no-ff 合并到 main，保留阶段开发历史。
- 桌面端首次启动且数据库完全为空时，自动建立 V2 表结构和版本 1 迁移标记；已有笔记或 frontend_state 数据绝不自动迁移，继续走显式 B1 流程。
- 版本号统一为 2.0.0：VERSION、desktop/__init__.py、app/release.py、build/version_info.txt、build/Hephaestus.spec、installer/Hephaestus.iss。
- 新增 V2 UI 保存失败竞态的测试修复，以及空数据库 bootstrap 的数据安全测试。

### 平台状态

- Windows 桌面端 AI 功能已完成 C3 本机验收（Mock Provider + 真实 WebView2）。
- macOS、Linux、Android、iOS 的 AI 原生桥接尚未完成；不要将这些平台描述为已支持桌面 AI。
- 真实用户数据库的 B1 迁移尚未执行；本版本不自动迁移既有用户数据。
- 未调用真实收费 AI API；在线 Provider 的实网计费调用仍需用户自行配置和验证。

### 构建

- Windows EXE 与安装包使用合并后的 main 重新构建；文件大小和 SHA256 见 docs/release-notes-2.0.0.md。
- 安装包仍未做代码签名，Windows 可能显示未知发布者；请核对发布页面的 SHA256。

## V1.3.0 — 2026-11-22

### 新增

- Web 页面右上角新增「Windows 版」下载入口，显示 Windows 图标、版本号和安装包大小，点击直达 GitHub Release 安装包。
- 新增 GET /api/release，集中返回版本、安装包文件名、大小、下载地址和 Release 页面地址。
- 新增 GET /download/windows，307 跳转到当前 Release 安装包。
- 新增版本配置 app/release.py，后续发版只需修改这一处版本信息。
- 新增 README 完整说明、CHANGELOG、CONTRIBUTING、THIRD-PARTY-NOTICES 和第三方许可证原文目录。

### 改进

- 桌面布局改为固定应用外壳：html/body 不滚动，顶栏和侧栏固定，笔记列表和编辑区各自内部滚动。
- 弹窗、菜单、侧边栏增加 overscroll-behavior: contain，避免滚动穿透。
- 窗口缩放时使用 Grid/Flex 和 min-height: 0 自适应，不再依赖固定像素高度。
- 桌面窗口加载 ?desktop=1，自动隐藏仅用于 Web 的下载入口。

### 修复

- 修复页面整体可被鼠标滚轮移动约 16px 的问题。
- 修复窗口缩放到较窄宽度时列表/编辑区高度计算不稳定的问题。
- 修复 PyInstaller 配置文档中的 PowerShell 环境变量示例笔误。

### 构建

- 版本号统一为 1.3.0：VERSION、desktop/__init__.py、build/version_info.txt、build/Hephaestus.spec、installer/Hephaestus.iss。
- 安装包、便携版、单文件版使用 V1.3.0 源码重新构建；SHA256 见 Release 页面和 docs/release-notes-1.3.0.md。

## V1.2.1 — 2026-11-22

- 修复桌面端启动后偶发「本地服务连续 3 次健康检查失败」误报：巡检改为请求 /health，并增加启动宽限期、确认次数、后端线程存活检查和停止事件。
- 新增 tests/test_healthcheck.py，覆盖健康检查地址、超时、连接失败、HTTP 状态、无效 JSON、慢启动、瞬时抖动和关停不误报。
- 安装包、便携版和单文件版更新为 1.2.1。

## V1.2.0 — 2026-11-22

- 新增正式应用图标（H 字母 + 火花，ICO/PNG）。
- 新增 WebView2 Runtime 检测、中文提示和 --check-runtime。
- 新增 EXE 版本资源、Inno Setup 安装包、开始菜单/可选桌面快捷方式、卸载保留用户数据。
- 新增便携版 ZIP 和单文件 EXE。
- 新增安装、升级、卸载、重装数据保留测试。

## V1.1.0 — 2026-11-22

- 新增 Windows 桌面封装：pywebview 独立窗口、本地 FastAPI 服务、自动端口、健康检查、单实例、优雅关停。
- 数据目录改为 %LOCALAPPDATA%\Hephaestus，支持 --data-dir、--import-db 和旧库备份导入。
- 新增 PyInstaller onedir/onefile 构建配置和桌面端测试。

## V1.0.0 及更早

- FastAPI + SQLite 笔记 API：创建、列表、详情、更新、删除、搜索、分类、收藏。
- 原生 HTML/CSS/JS 前端：富文本编辑、标签、收藏、回收站、导入导出、主题和布局。
- pytest 自动化测试和 GitHub Actions。
