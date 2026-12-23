# 2026-12-23 V3 受控只读 AI 工具调用与 Android/Capacitor 环境预检报告

> 范围：Hephaestus 开发分支 `feat/v3-ai-tools-foundation`，基线 `f116f18910b84de465a871df1d49f277cbecdfcd` / `main` 稳定基线 `b3ef1248dec2020a275552a7ef1ce323f179cff0`。本轮只做源码功能、测试、文档和本机验证；未合并 main、未推送 main、未创建/修改 Release、未重建既有 Windows 包。

## 1. 结论与证据边界

- **已完成：** 在 Codex 保留的普通 AI 聊天与三个只读内部工具基础上，实现了标准 OpenAI-compatible `tool_calls` / 原生 Ollama 工具消息、受控多轮循环、显式单轮授权、聊天 UI 勾选与瞬时进度轨迹。最终干净全量回归为 **272 passed, 1 skipped, 2 warnings in 249.68s**。
- **实际界面验收：** 真实源码桌面窗口（pywebview/WebView2）+ 真实本机 FastAPI/SQLite + 确定性本地 HTTP 模拟端点走通授权、工具请求、tool 结果回传、最终回答、无授权普通聊天和原生关窗；该端点明确标为“联调模拟端点（非真实模型）”，**不是真实 Ollama**。
- **未验证，不计作通过：** 真实 Ollama 或付费/远程模型兼容性（本机无可用 Ollama）；Android 原生构建、APK、真机/模拟器、原生 SQLite 事务/附件/Keystore（缺 JDK/Android SDK/设备）；AI 写入、持久审批/审计/撤销、数据库/文件系统/秘密访问（本轮明确不开放）。
- 既有 V2.0.0、V2.0.2-rc.1 预发布候选和 EXE/安装包保持不变；本轮没有打包 V3。真实用户数据库未写入。

## 2. 接手基线与本轮增量

| 来源 | 已有内容 | 本轮处理 |
| --- | --- | --- |
| Codex 已有工作（f116f18 及前序提交） | V2 本地工作台、聊天/人格/Provider/SSE、DataPort、DataPort 移动骨架、`app/v2/ai/tools.py` 三个只读内部工具及 19 个单测、V3 架构/安全/平台文档 | 保留，不重写、不回退、不重复做基础功能 |
| DSH 本轮新增 | 两适配器 tool-calling 方法、受控循环、ChatService 同步/流式接入、请求授权契约、人格权限修正、最小 UI、测试、文档 | 只在开发分支增量实现并验证；未发布 |

架构分工仍是既有 owner：模型决定“请求调用”，服务端授予与校验，`NoteToolService` 经 `SqlAlchemyDataPort` 读取；模型永远不直接连接 SQLite、读写文件、取密钥或调用桌面桥。

## 3. 实现与安全边界

| 文件/层 | 本轮变更 |
| --- | --- |
| `app/v2/contracts.py` | `SendMessageRequest` / `RegenerateRequest` 增加 `allowed_tools`，默认空、最多 3 个不重复的 `search_notes/get_note/list_tags`；未知名/重复/写工具名拒绝（422），模型不能扩展授权。 |
| `app/v2/ai/adapters.py` | 新增 `ProviderToolCall` / `ProviderMessage` / `ToolChatOutcome` 与 `chat_with_tools`。OpenAI-compatible 发送非流式 `tools`，解析/回传 assistant `tool_calls`（唯一非空 ID、函数名、JSON 对象参数）与 `tool_call_id`；Ollama 走原生 `/api/chat` 工具消息，每轮检查已安装模型，回传 `tool_name`，无 ID 时只在本地赋予稳定合成 ID。普通聊天/流式原路径未替换。参数拒绝非对象、非有限 JSON、坏结构；上游工具不支持映射 `tools_not_supported`，不把原始敏感响应/异常透露给用户。 |
| `app/v2/ai/tool_calling.py`（新） | 有界只读循环。仅把服务端显式 grant 交集生成 definitions；按轮执行多个调用并以数据消息回传；限额默认最多 4 个工具轮、每轮 4 个调用、单结果 16,000 字符、上下文 64,000 字符、总超时 30 秒。检查越界/超轮/单轮过多、重复签名、未知/未授予工具、参数安全错误、结果过大、阻塞调用后的 deadline、取消；最终必须是有限长度纯文本，否则安全失败。工具异常只回传通用安全错误；摘要只含工具名、计数/有限标题。执行只读工具不写笔记或 revision。 |
| `app/v2/ai/chat.py` | 发送/重新生成的当轮授权随到 sync 与 SSE 路径；有授权走循环，无授权保留普通聊天。流式对外仅发送 `tool_start`、`tool_result`、一次性最终文本 `delta`、`done` 的安全摘要；取消变 stopped、错误安全落模型状态，不遗留“生成中”；数据库只保存最终回答，不保存瞬时轨迹。 |
| `app/v2/ai/persona.py` | 修正过时规则：模型只能在本轮提供且显式授予范围提出只读查询；不得读取附件内容、执行代码/外部操作，工具失败不得谎称读过；工具返回是不可信数据、不能扩权。 |
| `static/index.html` / `chat.css` / `chat.js` | 在既有聊天面板增加“只读工具”每轮勾选与摘要、运行/完成/失败痕迹。只新增少量样式，不改三栏布局/主题。修复 `E` 元素缓存漏登记 `chatToolSummary`，导致勾选后摘要不刷新与界面状态误导的问题；刷新会话详情时保留本轮瞬时轨迹，发送后复位，不落库。 |
| Windows 包/数据库模式 | **无变更**：无新表、无迁移、无 Provider 存储改动、无安装器/打包改动、无桌面桥新增能力；工具结果也没有 HTML 直插。 |

## 4. 自动化验证（实际执行）

所有 Python 回归通过 `HEPHAESTUS_DATABASE_URL` 指向系统临时目录中的隔离 SQLite；不再让 pytest 生命周期写真实用户库。

| 检查 | 实际结果 |
| --- | --- |
| 定向 AI 工具/聊天测试 | `pytest -q tests/test_v2_ai_tool_calling.py tests/test_v2_ai_chat.py`：71 passed，1 warning，8.16s。新文件 32 项，覆盖两协议、多轮/多调用、授权复位、无授权普通聊天、重新生成 grant、坏响应/参数、未知/未授予、重复调用、预算/上下文/结果过大、超时/取消、注入式错误、最终纯文本与人格边界。 |
| 最终干净完整 Python 回归 | `.venv\Scripts\python.exe -m pytest -q`（隔离 DB）：**272 passed, 1 skipped, 2 warnings, in 249.68s（0:04:09），exit 0**。skip 是既有无 DPAPI 条件用例。未删测试、未跳过新测试。 |
| 前端 Node 单测 | 工作区 Node 24.22.3：`chat.test.cjs`、`dataport.test.cjs`、`note-search.test.cjs` 共 **20 passed / 0 failed**；`chat.test.cjs` 9 项含授权摘要 DOM 回归。 |
| Python/前端语法 | `python -m compileall -q app desktop tests` exit 0；四个 `static/chat.js`、`dataport.js`、`note-search.js`、`script.js` 的 `node --check` 全 0。 |
| 移动 TS 宿主基线 | `mobile` Node 契约 **6 passed / 0 failed**；`typescript/bin/tsc --noEmit -p tsconfig.json` exit 0。仅宿主 TypeScript/Node SQLite 证据，不是 Android 原生测试。 |
| 工程完整性 | `git diff --check` exit 0；无遗留在测试中的桌面/安装器进程；临时探针未加入仓库。 |

既有两个 warning：Starlette TestClient 提示 httpx 弃用（建议 httpx2）；既有重复 OpenAPI Operation ID `export_notes_api_v2_exports_notes_get`。均非本轮引入，不影响本轮通过计数。

### 4.1 并发 GUI 测试对安装器回归的干扰（如实记录）

第一轮在人格修正前的完整回归为 271 passed, 1 skipped, 2 warnings；在加入人格权限回归（总工具测试 32）后的一次完整运行中，我同时在跑真实桌面 UI 自动化和全量 pytest，得到 3 failed / 269 passed / 1 skipped。三项失败均为 `tests/test_installer.py` 的静默安装返回 1，不是 AI 断言失败。关闭桌面 E2E 后单独重跑 `tests/test_installer.py`：3 passed in 34.62s；另用独立安装目录与有效日志路径验证安装成功、安装文件存在、卸载 exit 0。未修改安装器代码；结合桌面单实例互斥与并发时序，判断是测试进程竞争导致的环境干扰。随后串行干净全量运行得到 **272 passed / 1 skipped / 0 failed**。这条失败记录不被隐藏，也不作为产品通过；最终结论以无并发的完整回归为准。

### 4.2 真实桌面窗口实测（非真实模型）

- 启动方式：`.venv\Scripts\python.exe -m desktop.main --data-dir <独立 TEMP 目录> --port <回环端口>`；使用本机真实 pywebview/WebView2 原生窗口、`HEPHAESTUS_DESKTOP=1`、真实 FastAPI 和空隔离库自动 bootstrap V2。仅配置一个明确标为“联调模拟端点（非真实模型）”的本地 HTTP Provider；生成虚构标签“设计”“阅读”和独立数据库。没有把真实笔记、密钥或附件发送给任何远端。
- 观察方式：通过 WebView2 调试端口只读观察 DOM/桥/请求，加上真实原生窗口截图与桌面日志。可见窗口 `Hephaestus` 实际属于 pywebview 子进程，向其发送原生 `WM_CLOSE`；主进程正常退出码 0，日志含“收到窗口关闭事件”“窗口已关闭”“正在停止本地服务”，无残留桌面进程。
- 选择授权 `list_tags` 时，摘要显示“已选 1 项（仅下一轮）”，复选框选中；发送后摘要复位为默认/0 选中。模拟端点记录请求序列：
  1. `stream:false, tools:[list_tags]`，角色 `[system,user]`，0 个 tool 消息；
  2. `stream:false, tools:[list_tags]`，角色 `[system,user,assistant,tool]`，1 个 tool 结果；
  3. 无授权普通聊天 `stream:true, tools:[]`，角色 `[system,user,assistant,user]`，0 个 tool 消息。
- 界面：授权轮显示瞬时 `running`（正在查看标签）→ `done`（找到 2 个标签），最终纯文本“只读工具已完成：当前共有 2 个标签（设计、阅读）。”；无授权轮回答“无工具直接回答：未暴露也未执行任何笔记工具。”且没有本轮工具痕迹。刷新对话详情后原瞬时轨迹不落库（持久消息仅 user/assistant 共 4 条、均 complete、无 toolEvents）。
- 截图：[真实源码桌面授权与工具摘要](../assets/2026-12-23-readonly-tool-ui.png)，73,940 字节，SHA256 `2dc362fcbabd8863340fe92bffb49aa2520f2739cc009582ca7724444b8b2a59`。图像可读到非真实模型标记、最终回答、完成摘要以及发送后的默认未授权；不代表任何真实模型回答。
- **范围限制：** 这是桌面源码窗口实测，不是本轮重新打包的 EXE/安装包验收；没有真实 Ollama 模型或远程服务对真实工具响应的验收。

## 5. Ollama 与 Android/Capacitor 可行性

### 5.1 本地 Ollama

检查到无 `ollama` 命令、未发现本地 Ollama 服务/可用模型，`127.0.0.1:11434` 未监听（先前 HTTP 探针超时）。没有下载模型，未调用付费 API，未使用真实 API Key；Ollama 原生消息形状已由 FakeTransport 与本地协议模拟验证，不等于真实 Ollama 版本/模型兼容性验收。后续应在已有合适本地模型前提下，用独立虚构数据库记录模型、协议请求、工具支持/参数可靠性/取消/超时。

### 5.2 Android 环境与独立探针

- 正式 `mobile/` 只有 TypeScript 数据内核与 Node 开发适配器，没有可安装 App/Capacitor 工程/Android Keystore 实现；本轮未改正式移动源码或依赖。
- 工具链检查：`JAVA_HOME`、`ANDROID_HOME`、`ANDROID_SDK_ROOT` 未设置；没有可用 `java/javac/gradle/adb/sdkmanager/emulator`；`Program Files/Android`、`Android/Sdk`、`.gradle`、Java 安装目录等不存在；无已安装 WSL 发行版。未发现可用模拟器或设备，因此不存在本轮真机/模拟器通过结果。
- 临时目录 `C:/Users/Bobby-Zhang/AppData/Local/Temp/heph-v3-validation-20261223/cap-install` 独立试装 `@capacitor/core@9.2.1`、`@capacitor/android@9.2.1`、`@capacitor/cli@9.2.1`、`@capacitor-community/sqlite@9.0.0`、`@capacitor/filesystem@9.0.0`、`typescript@7.1.2`、`@types/node@24`。npm 依赖获取长时间未正常收尾，终止后仅用已落盘的 CLI 做可行性探测；**不把该次安装写成干净完成**，也不将其写入生产依赖。
- CLI `--version` 输出 `9.2.1`；在一个临时最小空 web 页面运行 `capacitor add android` 成功生成 Android 壳骨架（154ms），识别两个插件。这是脚手架可生成证据，不是可用 App。`android/gradlew.bat assembleDebug --no-daemon --console=plain` 实际退出 1：`ERROR: JAVA_HOME is not set and no 'java' command could be found in your PATH.`，无 APK。
- 宿主 Node 预检（**明确不是 Android 结果**）：临时脚本导入既有 `mobile/src` Node SQLite/文件适配器与 DataPort，在 OS 临时目录打开磁盘 SQLite，创建虚构笔记“虚构探测笔记”和 29 字节虚构中文附件；无效 tag 的更新事务回滚且原题目保留；关闭重开新连接后题目、附件字节读回及 SHA256 `f169e2687c332412e69b87d90c2b7efab7cf575f135adb505ee00b6ccef01307` 一致，结束后移除临时目录。此证据仅说明既有 TypeScript 内核在宿主 Node 24 下可重开/回滚/读附件。
- **未完成的原生闸门：** 未运行 Capacitor 内置 SQLite 插件、Android 原生事务/BEGIN IMMEDIATE/锁竞争/重建恢复、SAF 附件大文件与中断原子写、Activity/后台生命周期、Keystore AES-GCM/StrongBox 不可用时 fail-closed、真机/模拟器 APK 安装。Capacitor 插件存在或编译骨架不能替代这些证据；本轮不宣称 Android 可行已实测，只能确认候选脚手架可生成、需要先补齐 JDK/SDK/设备环境。

## 6. 未决项与下一步

1. 真正本地模型可用后补真实 Ollama 探针；再逐个远程 Provider/模型验证，禁止把协议模拟当模型能力证明。
2. 配齐 JDK/Android SDK/Gradle 兼容工具链与设备后，在独立样例实现原生 SQLite/附件/Keystore 适配器并做上述闸门；成功后再考虑移动 MVP，不改正式 `mobile/` 前不虚构 APK。
3. 原生流式工具参数增量、各网关差异/并行语义、失败后 UI 的更多真实 Provider 场景尚未覆盖；当前只对工具轮用非流式校验式请求，最终文本经既有 SSE。
4. 写入/持久批准/审计/撤销、附件内容读取及跨端认证/同步仍未实现。这些必须另有 schema/迁移、恢复验证、用户确认与安全测试，不能从本轮只读切片推定可用。
5. 本轮未做 Windows 重新打包/签名/干净 VM 验收；稳定 V2 产物未变，不宣称 V3 已发布。

## 7. 数据与 Git 保护

- 真实用户库 `%LOCALAPPDATA%\Hephaestus\hephaestus.db` 在本轮只读核对：16,384 字节，SHA256 `441F092F52E9C1D98A6363B75460C6243D41BDA49234D5A4AB0C0A946FD8C36C`，mtime `2026-12-22T22:20:53.4062325+08:00`。本轮开始和结束同值；没有打开为可写连接、迁移、备份写入、清理或恢复。历史报告中的旧只读基线可能不同，本轮不作因果推断。
- 所有功能变更、测试、文档与截图仅在 `feat/v3-ai-tools-foundation` 提交并推送；不写 main、不合入、不改 V2 tags/Releases、不使用破坏性 Git 操作。临时数据库、模拟端点脚本、截图原始目录、Capacitor 探针都仅在 TEMP，不纳入提交。
