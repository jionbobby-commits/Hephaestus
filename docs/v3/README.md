# Hephaestus V3.0 开发基线（2026-12-30 更新）

V3 的目标是：保留 Windows 上稳定、本地优先的体验，把可验证的数据契约带到其他平台，并让 AI 只在用户显式授权、可解释并可停止的范围内使用笔记工具。跨设备访问需要真实身份认证与无静默丢数据的同步协议，当前没有实现或发布。

## 当前状态

- **2026-12-30 本机发布候选：** `3.0.0-rc.1` 已由最终源码构建 onedir/onefile/便携ZIP/Inno 并本地安装验收，未上传或创建 Release。修复 R-07 会话原子 CAS、`system` 主题首击、SSE 开始前快速停止；附件路径补33项安全边界测试。全量 426 passed/1 skipped/2 warnings，详细安装、模拟 Provider 授权/停止、下载、恢复、V2→V3 升级/卸载重装证据及哈希见[12-30 日报](reports/2026-12-30-daily-development-report.md)与[发布就绪矩阵](release-readiness.md)。正式发布建议 **B — BLOCKED**：真实模型/干净 Windows VM/签名与正式材料未满足；截图见[候选模拟端点浅色验收](assets/2026-12-30-rc1-tool-ui-light.png)。
- **分支与发布：** 起始 `main` / `b3ef124` 是 V2.0.2-rc.1 预发布候选的基线；2026-12-24 本地全量回归与远端检查通过后，已将 `feat/v3-ai-tools-foundation` 快进合入 `main`（代码主提交 `8bea94a`）。V3 仍是未发布的开发中源码，未重建/替换既有 Windows 包/资产或 Release。
- **2026-12-29 数据完整性修复：** R-05 笔记 revision CAS 改为 owner 层原子条件 UPDATE，成功一次/冲突409、失败和无效标签整笔回滚，favorite/trash/restore不再覆盖新正文；R-06 只接受真正无附件引用且无侧车的旧 DB-only 备份，严格核对 manifest 的 ID/规范路径/重复/SHA256/大小/实际文件树，恢复前暂存验证、替换后核验和失败回滚，安全副本完整包含 DB+附件。原始基线新套件 11 failed/16 passed，修复后 29 passed（8 CAS+21 备份）；关联39+安全41+最终隔离全量386 passed、1 skipped、2 warnings（308.00s）。实际 TEMP SQLite/虚构附件的备份恢复与三类损坏拒绝通过。首轮 Linux CI 因新增 junction_root 测试错误码过窄失败，仅修测试并追加提交后功能与 main CI green；未改 schema/UI/AI 权限/发布物，真实模型与 V3 新候选包仍缺，**发布门 BLOCKED**。见[12-29 日报](reports/2026-12-29-daily-development-report.md)。
- **2026-12-28 安全边界：** 按 R-02/R-03/R-04 范围修复 Provider 畸形响应/异常链与日志反射、FastAPI 请求校验回显、普通 settings 任意键凭据落库。新合成哨兵套件 41 项（初跑 39 failed、2 passed；修复后全过）、关联定向 251 passed、1 skipped、2 warnings、隔离全量 357 passed、1 skipped、2 warnings。实际无头桌面 + TEMP SQLite/Windows DPAPI + 本地确定性模拟端点的响应/SSE/DEBUG 日志/文件盘面、重启读回和删除验证通过；没有真实模型、第三机构建审计或新 GUI/安装包验收。未更改 UI/权限/schema、V2 包或 Release；R-05/R-06 未修，**发布门仍 BLOCKED**。见[发布就绪矩阵](release-readiness.md)与[12-28 日报](reports/2026-12-28-daily-development-report.md)。
- **2026-12-27 发布冲刺日：** 修复桌面自定义数据目录下的 API Key 存储跟随默认/继承目录的 P1：`AppPaths.secrets_dir` + `prepare_environment` 固定进程 DB/附件/密钥到同一选中配置；4 项隔离回归 RED 4 failed → GREEN 4 passed，定向 70 passed、1 skipped、2 warnings，实际临时目录无头桌面+DPAPI 重启读回/删除通过，隔离全量 316 passed、1 skipped、2 warnings（300.75s）；功能分支与 main 的 Tests 均 success，随后非强制 fast-forward 到同一签名提交 `be2399e`。同时建立[发布就绪矩阵](release-readiness.md)：除今天修复外，只读审计确认的多项 P1（密钥经畸形 usage traceback 进日志、422 回显、settings 任意键明文落库、笔记旧 revision 并发覆盖、备份缺附件段兼容绕过）尚未修复，**V3.0 发布门 BLOCKED，无新安装包**；真实 Provider/Android 原生仍未验收。详见[今日日报](reports/2026-12-27-daily-development-report.md)。
- **2026-12-26 更新：** 审计停止/完成、状态转换/停止、迟到结果与并发请求的会话生命周期，修复持久化状态可被在途 worker 覆盖的问题。`SqlAlchemyDataPort.update_message_if_status` 只对仍为 `pending/streaming` 的 AI 消息条件更新；`ChatService.stop` 与普通/工具、同步/SSE 写入共用该栅栏，重复停止幂等，唯一终态胜者写状态，迟到结果只遵循已持久化终态。新增 15 项生命周期回归（8 项修复前失败），AI 定向 172 passed、1 skipped、2 warnings，隔离全量 313 passed、1 skipped、2 warnings（271.07s）。实际无头 FastAPI/uvicorn + 隔离 SQLite/DPAPI + 本地明确模拟的 Provider 验证工具轮、普通同步、普通 SSE 三组并发停止；它不是真实模型或原生 GUI 验收。权限、UI、schema 与发布物未变，详见[12-26 日报](reports/2026-12-26-daily-development-report.md)。
- **2026-12-25 更新：** 在已合入的只读工具切片上修复取消/停止竞态：用户停止后，迟到的 Provider 超时、HTTP 失败或意外异常不再把消息改成错误、发出错误事件或透出上游正文。普通/工具与同步/SSE 四路径保留正确终态（普通停止保留既有部分文本；工具停止为空）。新增 8 项确定性回归，AI 定向 157 passed、1 skipped、2 warnings，隔离全量 298 passed、1 skipped、2 warnings；实际无头后端+临时 SQLite+本地模拟端点也对迟到 HTTP 500 复验。此处只更新后端状态一致性，权限/API/UI/schema 未变；真实 Ollama 与 Android 原生仍未验收。提交、推送与贡献快照见[12-25 日报](reports/2026-12-25-daily-development-report.md)。
- **2026-12-24 更新：** 在 12-23 切片上对照原生格式补全 Ollama 历史工具消息的 `type/function.index`，返回 ID 等处理保持协议差异；定向测试收紧畸形响应。同时将上游 HTTP 错误正文（包括其脱敏摘录）从 API/SSE/持久化错误路径移除，只发白名单状态与安全端点，避免不透明凭据、内部异常或路径外泄。定向工具/聊天/安全回归 114 passed、1 skipped、1 warning；完整回归 290 passed、1 skipped、2 warnings，GitHub Actions 检查成功，实际提交与贡献计数见[12-24 日报](reports/2026-12-24-daily-development-report.md)。真实 Ollama 仍不可用。
- **本轮完成（2026-12-23 基线）：** 三个既有只读工具已接入受控 Provider 工具循环与现有聊天 UI。用户每次发送或重新生成时可显式授予 `search_notes`、`get_note`、`list_tags` 的子集；默认空授权不发送任何工具定义，无工具历史沿用普通聊天。支持 OpenAI-compatible 标准 `tool_calls` 与非流式校验式 Ollama 工具消息（含多轮、多调用）；有轮次、调用数、结果长度、上下文、总超时、取消与重复调用保护。
- **用户可见范围：** 授权是单轮、默认关闭、发送后复位；界面只显示瞬时的运行/完成/失败轨迹和最终文本，不显示或保存隐藏思维链。轨迹不持久化；读取不改变笔记、附件或授权设置。
- **仍未实现：** AI 写工具、提案/持久批准/审计/撤销、附件内容读取、真正流式工具参数增量、面向所有网关的通用协议、真实 Android/iOS/Linux 客户端、设备认证与同步。
- **验证边界：** 本轮完成 fake transport 单元/集成测试、Node 静态/前端测试、隔离 SQLite 的 Python 完整回归，以及**真实源码桌面窗口 + pywebview 桥 + 本机 FastAPI/SQLite + 明确标注“非真实模型”的确定性本地 HTTP 模拟端点**验收。没有可用 Ollama 进程/模型；未调用付费 API、真实密钥或下载模型。

## 文档地图

| 文档 | 回答的问题 | 类型 |
| --- | --- | --- |
| [architecture-audit.md](architecture-audit.md) | 现有 Windows 应用、可复用内核、AI/密钥/多客户端/迁移的现状与风险 | 源码审计；2026-12-22 快照，本轮工具接入进度见报告 |
| [platform-roadmap.md](platform-roadmap.md) | Windows/Android/Linux/iOS 的技术方案比较、推荐依赖、真实环境前置 | 设计；原生平台未构建/未验收 |
| [ai-agent-security.md](ai-agent-security.md) | 上下文隐私、提示注入、工具授权与 OS 密钥保险箱目标 | 当前只读工具边界与未来设计；写入未实现 |
| [tool-governance.md](tool-governance.md) | 已实现只读工具契约、Provider 循环不变量；未来写工具/提案/审计/撤销 | 实现/验证与设计分别标注 |
| [sync-design.md](sync-design.md) | 设备身份/配对/鉴权、TLS 与 E2EE 取舍、所有权、版本/outbox/冲突、附件 | 设计，未实现 |
| [delivery-plan.md](delivery-plan.md) | 工作包、依赖、验收门与阻塞项 | 计划；本轮只完成 P1 首个只读切片的一部分验证 |
| [2026-12-23 验收报告](reports/2026-12-23-ai-tool-calling-android-validation.md) | 本轮代码/协议/真实桌面模拟验收、Ollama 与 Android 环境证据、测试结果与未决项 | 实际执行记录；明确区分宿主、模拟、真机 |
| [2026-12-24 日报](reports/2026-12-24-daily-development-report.md) | 真实可用 Ollama 检查、Ollama 原生协议加固、上游错误边界、测试与 Git/贡献核验 | 实际执行记录；不宣称完成真实模型验收 |
| [2026-12-25 日报](reports/2026-12-25-daily-development-report.md) | 停止后迟到失败竞态、最小修复、8 项回归、隔离完整回归与本机无头运行时复验、Git/贡献证据、未决项 | 实际执行记录；无新 UI/权限/发布，仍非真实模型或 Android 验收 |
| [2026-12-26 日报](reports/2026-12-26-daily-development-report.md) | 生命周期只读审计、持久化状态栅栏、15 项回归、三组无头并发停止验证、Git/贡献证据与未决项 | 实际执行记录；fake transport 与本地模拟 Provider，不是真实模型或 Android 验收 |
| [2026-12-27 日报](reports/2026-12-27-daily-development-report.md) | 发布冲刺首日只读门禁审计、P1 配置密钥隔离与 DPAPI 实跑、316 项全量、Git/Actions/贡献和未修 P1 | 实际执行；V3.0 发布门仍 BLOCKED，无新包或 Release |
| [2026-12-28 日报](reports/2026-12-28-daily-development-report.md) | R-02/R-03/R-04 的统一合成哨兵复现、最小修复、357 项隔离全量、实际无头/模拟端点证据及未决 R-05/R-06 | 实际执行；不把模拟端点/单元测试当真实模型或发布验收 |
| [2026-12-29 日报](reports/2026-12-29-daily-development-report.md) | R-05 revision CAS、R-06 备份附件完整性根因/修复、29 项新回归、隔离恢复演练、首轮CI修正与Git/贡献 | 实际执行；V3.0 发布门仍 BLOCKED，不把文件系统演练当新包 GUI 验收 |
| [2026-12-30 日报](reports/2026-12-30-daily-development-report.md) | RC 门禁、R-07/主题/快速停止修复、426 项全量、安装窗口与模拟工具/停止、备份损坏拒绝、V2→V3 升级保留、产物哈希 | 本机实际安装候选证据；真实模型/干净 VM/签名仍阻断正式发布 |

## 本轮实现概览

1. **适配器：** `app/v2/ai/adapters.py` 增加只读工具消息序列化/结构化响应解析，不替换已有普通聊天与流式方法；工具模式单独使用非流式多轮请求，最终回复再走既有 SSE。
2. **编排：** `app/v2/ai/tool_calling.py` 仅发送显式 grant 定义，校验每次调用、以 DataPort owner 的只读服务执行，工具返回内容视为不可信数据，限制预算并输出安全错误/摘要。`app/v2/ai/chat.py` 将发送/重新生成的当轮授权带到同步/流式路径，并在取消/异常时保留正确消息状态。
3. **契约与人格：** `app/v2/contracts.py` 的 `SendMessageRequest` / `RegenerateRequest` 有默认空且去重的 `allowed_tools`；`app/v2/ai/persona.py` 更新为只允许本轮显式工具读取，不得读取附件/执行其他操作，也不得将工具结果当作指令。
4. **最小界面：** 现有聊天面板增加只读工具勾选和瞬时状态轨迹。修复了缓存遗漏使授权摘要不更新的问题；不改三栏布局/主题体系，不新增持久治理设置或提升 API 版本。
5. **验收截图：** [真实桌面模拟端点验收](assets/2026-12-23-readonly-tool-ui.png)，使用隔离 SQLite 与虚构标签；画面中的“模拟端点（非真实模型）”是证据边界，不是生产模型推荐。

## 移动端现状（本轮只做预检）

- 正式 `mobile/` 仍是 TypeScript DataPort 契约/开发内核，只有 Node SQLite/文件适配器，**没有可安装 App、Capacitor 应用或 Android Keystore 实现**。
- 现有 Node 契约与宿主重开/回滚/附件读回只证明宿主内核基线。独立临时目录的 Capacitor 9.2.1 壳生成探针能生成 Android 骨架，但 `assembleDebug` 因 `JAVA_HOME` 未设置/找不到 Java 失败；也未发现 Android SDK、adb、Gradle、模拟器或设备。
- 未生成 APK，未验证 Android 原生 SQLite/事务、SAF/附件落盘、应用生命周期或 Keystore；不将静态假设/宿主测试写成真机通过。

## 下一步（按风险顺序）

1. 在已有合适本地模型的前提下做真实 Ollama 工具调用能力探针（仅独立虚构数据库）；当前环境没有，不能替用户下载模型或改用付费 API。每个真实 Provider/模型单独记录工具支持、参数可靠性、取消/超时与错误格式。
2. 配齐 JDK、Android SDK、构建链及真机/模拟器后，再实现独立原生 SQLite/附件/Keystore 适配器并验证事务、后台/进程恢复、存储失败与密钥不可用 fail-closed；本轮未向正式 `mobile/` 写入任何内容。
3. 写入能力需先做持久授权/提案/审计/撤销的 schema、迁移与恢复演练，再经用户确认开放；跨端同步先做设备认证与无丢冲突协议，不把回环 HTTP/Capability 暴露到网络。
