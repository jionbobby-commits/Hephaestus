# Hephaestus V2.0 文档

本目录保存 V2.0 跨平台升级的阶段文档。V2.0.0 已于 2026-11-29 发布；阶段 A、B1、B2、B3、C1、C1.1、C2 与 C3 已实现。C3 完成 AI 聊天工作台、可配置人格与 Windows 桌面桥接。V2.0.1 的稳定性代码与后续文档已合入并推送 main（12-10 基线 7cbdf40，GitHub Actions 48309945088 成功）；2026-12-04 基于 45e4acb 重建 Windows 候选并完成最终回归，2026-12-05 完成远程同步与交付复核，2026-12-06 完成认证核实、备份/恢复和跨平台复核，2026-12-07 完成交付状态复核。2026-12-11 完成 V2.0.2-rc.1 的跨进程数据库锁、完整 schema 校验、候选版本与文档准备（候选包构建状态以 12-11 报告为准），尚未创建 Release，也未修改真实用户数据库。2026-12-13 完成附件备份/恢复源码整合，2026-12-14 完成 Phase E 附件管理源码（上传、列表、安全图片预览、下载、引用计数删除与编辑区 UI），2026-12-15 完成第二轮加固（永久删除笔记清理无引用附件、BEGIN IMMEDIATE 并发删除保护、数据库提交后清理文件、移动端 TypeScript DataPort 附件接口与 Node 开发适配器）；2026-12-16 完成第三轮附件存储可维护性源码（只读一致性扫描、经确认的隔离清理、写前日志、异常恢复与到期隔离文件清理，CLI 为 python -m app.v2.attachment_maintenance）；2026-12-17 完成第四轮 Windows 桌面 UI 整合源码（「…」→「附件维护」入口、固定 pywebview 桥接、确认词与关闭等待）；2026-12-18 完成第五轮后台任务执行与状态反馈源码（单后台工作线程、后端任务快照、前端轮询、阶段与终态展示、弹窗关闭不取消任务）；2026-12-19 完成第七轮附件维护任务生命周期持久化与异常退出识别源码（job-state.json 原子写入、重启后区分终态/中断/结果未知、不自动重放危险操作、前端中断与结果未知提示）；同日完成第八轮任务状态临时文件只读诊断源码（严格临时命名识别、仅展示元数据与待检查提示、不解析内容或自动清理）；这些增量均未运行本轮自动化/回归/tsc/安装包测试，也未进入 2.0.2-rc.1 候选包。

| 文档 | 内容 |
|---|---|
| [01-current-state.md](01-current-state.md) | 仓库、测试、真实数据、架构、平台与工具链现状 |
| [02-architecture-decision.md](02-architecture-decision.md) | Capacitor/Tauri/Python 移动方案比较与推荐架构 |
| [03-development-plan.md](03-development-plan.md) | 阶段 B–H 的交付、验收、测试矩阵与回滚 |
| [04-risk-register.md](04-risk-register.md) | 风险、阻塞项、停止条件 |
| [05-phase-a-report.md](05-phase-a-report.md) | 阶段 A 结论与决策请求 |
| [06-data-contract.md](06-data-contract.md) | 统一数据契约、实体字段、删除/恢复规则、版本策略 |
| [07-schema-and-migration.md](07-schema-and-migration.md) | v2_* 表结构、迁移算法、真实数据演练与回滚 |
| [08-dataport-and-api.md](08-dataport-and-api.md) | Python/TypeScript DataPort 与 /api/v2 |
| [09-migration-drill.md](09-migration-drill.md) | 7 条真实笔记的独立副本迁移报告 |
| [10-contract-tests.md](10-contract-tests.md) | 桌面端/移动端契约测试与结果 |
| [11-phase-b1-report.md](11-phase-b1-report.md) | B1 验收清单、改动文件、测试与授权请求 |
| [12-frontend-dataport.md](12-frontend-dataport.md) | 前端 DataPort 架构、四态状态机、journal、错误与限制 |
| [13-phase-b2-report.md](13-phase-b2-report.md) | B2 验收清单、十项要求与恢复场景、真实窗口验证与授权请求 |
| [14-b3-real-data-inventory.md](14-b3-real-data-inventory.md) | B3 真实数据只读盘点 |
| [15-b3-copy-drill-report.md](15-b3-copy-drill-report.md) | B3 真实备份副本迁移、幂等与回滚演练 |
| [16-b3-data-integrity-report.md](16-b3-data-integrity-report.md) | B3 逐字段完整性校验 |
| [17-b3-rollback-report.md](17-b3-rollback-report.md) | B3 回滚与失败恢复验证 |
| [18-b3-migration-runbook.md](18-b3-migration-runbook.md) | B3 正式迁移预案（未执行） |
| [19-b3-ui-acceptance.md](19-b3-ui-acceptance.md) | B3 迁移副本真实 UI 验收 |
| [20-phase-b3-report.md](20-phase-b3-report.md) | B3 阶段总报告、测试结果、限制与下一步授权 |
| [21-ai-provider-architecture.md](21-ai-provider-architecture.md) | C1 AI Provider 分层、适配器、密钥、SSRF、API 与限制 |
| [22-phase-c1-report.md](22-phase-c1-report.md) | C1 阶段总报告、测试结果、改动文件与验收请求 |
| [23-ai-security-audit.md](23-ai-security-audit.md) | C1.1 AI Provider 安全复核、风险分级、修复与残余风险 |
| [24-c2-chat-architecture.md](24-c2-chat-architecture.md) | C2 对话数据模型、Capability Token、流式协议、API 与限制 |
| [25-phase-c2-report.md](25-phase-c2-report.md) | C2 阶段总报告、18 项要求覆盖、测试结果与验收请求 |
| [C3-completion-report.md](C3-completion-report.md) | C3 AI 聊天工作台、人格、桌面桥接、安全与测试总报告 |
| [2026-12-04 最终验证报告](../reports/2026-12-04-v2.0.1-final-validation-report.md) | V2.0.1 候选重建、全量测试、签名/环境与发布条件 |
| [2026-12-05 交付准备报告](../reports/2026-12-05-v2.0.1-delivery-readiness-report.md) | 远程同步、CI、安装包、跨平台缺口与发布阻塞 |
| [2026-12-06 交付准备报告](../reports/2026-12-06-v2.0.1-delivery-readiness-report.md) | 认证核实、备份/恢复审查、候选包、跨平台与发布阻塞 |
| [2026-12-07 交付状态复核报告](../reports/2026-12-07-v2.0.1-delivery-readiness-report.md) | Git/认证/CI 复核、候选包与签名、干净 Windows 状态、发布阻塞 |
| [2026-12-10 V2.0.2 备份恢复加固报告](../reports/2026-12-10-v2.0.2-backup-restore-hardening.md) | manifest、安全副本、数据库闸门、自动回滚、WAL、API/UI 与测试结果 |
| [2026-12-11 V2.0.2-rc.1 验证报告](../reports/2026-12-11-v2.0.2-rc-validation-report.md) | 跨进程锁、完整 schema、版本、四种候选产物、真实 WebView2 备份恢复与发布资格 |

## 当前状态

- V2.0.0 稳定版：main 4e24b84，tag v2.0.0；GitHub Release 包含安装包、便携版、单文件版和 SHA256SUMS。
- V2.0.1：稳定性代码 b0a30cd、合并 47c886d、报告 fe27dd1，基于 4e24b84；只做稳定性、安全和文档，不改变产品范围。当前 2.0.1 候选把版本号统一到 2.0.1，并于 2026-12-04 基于 main 45e4acb 在 dist/release-candidate/v2.0.1/ 重建 Windows 产物；尚未创建 Release。
- V2.0.2（未发布源码）：2026-12-10 完成备份/恢复加固源码、API、桌面 UI、专项测试与真实 WebView2 验证。
- V2.0.2-rc.1（RC 候选，未发布）：在 V2.0.2 基础上增加跨进程数据库建议锁、完整旧版/V2 schema 校验、manifest 完整性边界文案和版本统一；候选产物位于 `dist/release-candidate/v2.0.2-rc.1/`，尚未创建 Release，公开稳定版仍是 V2.0.0。
- V2.0.0 基线测试：159 项 Python 测试，Windows 158 passed + 1 skipped；前端 DataPort Node 8 项、聊天 Node 5 项、移动端契约 6 项，tsc --noEmit 通过。
- V2.0.1 候选本机完整测试（2026-12-04 重建）：pytest 195 passed、1 skipped（非 Windows 分支的 DPAPI 用例）、1 个既有 Starlette 弃用警告，耗时 255.35s；Node 前端 15 项、移动端契约 6 项、tsc --noEmit 与 compileall 通过；安装包测试 3 passed（29.56s）；打包后 AI 28/28、真实 WebView2 UI 22/22；安全/备份/AI 定向测试 77 passed、1 skipped；安装后的 docs/windows-desktop.md 与 VERSION 和仓库一致；真实用户库未改动。
- V2.0.1 专项测试：AI 聊天 tests/test_v2_ai_chat.py 39 项（含 1200 段长流式输出）；数据库备份 9 项；安全头 4 项；Windows 稳定性 6 项；数据库连接/锁/性能基线已完成，无无界增长。完整数字见阶段报告。
- V2.0.1 加固内容：会话锁引用计数与删除回收；CSP 和浏览器安全头；Markdown 链接白名单与原始 HTML 转义；SSE 断开/停止/生成中删除/异常 Provider 处理；SQLite 在线备份、校验、恢复前安全副本和原子替换；数据库 503 错误边界与桌面启动预检。
- 2026-12-07 复核：main 与 origin/main 均为 c37f883，GitHub Actions 运行 47642847524（head c37f883）success；c7985f9、d5d405f 的 47641608533、47642525447 也成功；均为单 test job、Ubuntu/Python 3.12。候选 SHA256SUMS 全部匹配，安装包、onefile、onedir 均 NotSigned；标准 GCM 未识别现有凭据，普通 push --dry-run 失败；干净 Windows 环境仍不可用，验收未执行；真实用户库未改动。
- 2026-12-10 V2.0.2 备份/恢复加固：manifest 与 SHA256 校验、SQLite 在线安全副本、进程内读写闸门、恢复后自动校验与失败回滚、WAL/SHM 处理、桌面端入口与 API。真实 WebView2 界面恢复通过；完整测试数字见 12-10 报告。
- 2026-12-11 V2.0.2-rc.1：新增按数据库路径的跨进程 OS 建议锁（Windows `LockFileEx` / POSIX `flock`），会话/备份共享、恢复独占；schema 校验扩展到完整旧版和 V2 表/列并执行外键检查；manifest 文案明确“完整性不等于来源真实性”；版本统一为 2.0.2-rc.1，构建四种候选产物。完整 pytest 216 passed / 1 skipped；安装/升级/卸载、真实 WebView2 创建/校验/恢复通过。候选不等于发布。
- 2026-12-16 Phase E 第三轮源码：新增 app/v2/attachment_maintenance.py，提供只读一致性扫描、带确认令牌的隔离清理、写前操作日志与异常恢复、到期隔离文件清理；CLI 为 `python -m app.v2.attachment_maintenance`，不自动在启动/后台运行，不改版本号、候选包或 Release。本轮未运行任何动态测试，仅做静态检查。
- 2026-12-17 Phase E 第四轮源码：Windows 桌面端新增「…」→「附件维护」界面（desktop/maintenance.py 固定 pywebview js_api 桥接、服务串行化、关闭时等待进行中操作），支持手动只读扫描、异常项/清理预览/维护操作记录与历史、带确认词的隔离清理/恢复/到期清理；不新增 HTTP API，Web 模式仅提示桌面专属，不自动扫描或清理。仍仅做源码/静态检查，未运行动态测试、未进入 2.0.2-rc.1 候选包。
- 2026-12-18 Phase E 第五轮源码：桌面附件维护改为单后台工作线程执行，桥接立即返回任务快照并新增固定方法 attachment_maintenance_job_status 供前端轮询；后端维护唯一任务状态，重复提交去重、并发操作返回 maintenance_busy，操作期间禁用冲突按钮。界面展示等待/扫描/校验/隔离/恢复/清理到期等阶段及成功/部分失败/失败/等待人工恢复终态；核心无逐项回调时不虚构百分比，终态计数与失败原因来自后端结果。关闭维护弹窗或刷新页面只停止轮询，后端任务继续，应用关闭仍等待任务结束且不强制取消。仍仅做源码/静态检查，未运行动态测试，未进入 2.0.2-rc.1 候选包。
- 2026-12-19 Phase E 第七轮源码：桌面附件维护任务生命周期以原子 JSON 保存到 attachment-maintenance\job-state.json（不新增数据库，不保存附件/笔记内容、确认令牌、密钥或完整堆栈）。启动时读取上次任务记录：终态正常展示安全结果摘要；上次为 queued/running 时转为 interrupted/结果未知，结合核心维护日志与待恢复记录提示人工检查；记录损坏或无法读取时显示结果未知且不覆盖原记录。启动恢复只恢复状态和入口，绝不自动重放 CLEAN、PURGE-EXPIRED、隔离、恢复或删除，不绕过确认令牌；持久化失败不会把任务标为成功。前端新增“上次任务异常中断”“结果未知”提示，结果未知时不显示成功数量、已处理数量或进度百分比，保留人工恢复入口。仍仅做源码/静态检查，未运行动态测试，未进入 2.0.2-rc.1 候选包。
- 2026-12-19 Phase E 第八轮源码：桌面「附件维护」基本信息增加任务状态临时文件的只读诊断，只识别维护目录中严格符合 `.job-state.json.<32 位小写十六进制>.tmp` 命名的条目，只读获取普通文件的数量、大小和修改时间；超过 24 小时阈值的显示“待检查”，符号链接、目录、非普通文件和不可读项只报告异常，不跟随链接。临时文件内容不会被解析为任务记录，不覆盖正式 job-state.json，不据此判断上次任务成功或失败；不自动删除、移动或隔离，不修改数据库、附件、正式任务记录或维护日志，不新增 HTTP API。仍仅做源码与静态检查，未运行动态测试，未进入 2.0.2-rc.1 候选包。
- 能力边界：源码中的桌面版已有应用内备份/恢复入口，Web 模式仅可创建/校验；V2.0.0 和 V2.0.1 历史安装包不含该入口。Phase E 源码已提供 V2 笔记附件上传、列表、安全图片预览、下载、引用计数删除和编辑区管理 UI，第二轮加入永久删除笔记时清理无其他引用的附件元数据与文件、SQLite BEGIN IMMEDIATE 并发删除保护，以及移动端 TypeScript DataPort 附件上传/列表/下载/内容读取/删除接口（NodeAttachmentStore 仅开发适配器）；文件按 stored_name 存放在 attachments 根目录并纳入数据库同一次备份/恢复。但这些增量尚未进入 2.0.2-rc.1 候选包，也未执行本轮自动化/回归/tsc/安装包测试。回收站软删除不清理附件，仍被其他笔记引用的附件保留；尚无原生移动壳/UI、自动后台孤立清理或附件送入 AI；手动维护工具和 Windows 桌面「附件维护」入口仅在源码中，尚未测试或打包。
- 真实用户数据：frontend_state 1 行（7 条笔记、4 个标签）；notes 表 0 行；真实库 SHA256 仍为 e16595ccf1da0739d40a840ecb71557918d9d416f6a9b470fc9d36bf27aa8ef4，未执行真实迁移、未修改用户数据。
- B1 已在独立副本上完成迁移、完整性、幂等、备份恢复演练；B3 已完成真实数据只读盘点、副本迁移、逐字段校验、回滚演练和迁移副本 UI 验收。
- C1/C1.1 已完成 Provider 抽象、Ollama/OpenAI 兼容适配器、密钥托管、SSRF 与 Host/Origin 边界；C2 已完成 Capability Token、Conversation/Message 契约、流式/停止/重新生成和对话 API；C3 已完成 AI 聊天工作台、人格和 Windows pywebview 桥接。
- Web 浏览器无法安全取得能力令牌，因此 Web 端 AI 默认不可用；桌面端通过原生桥接使用。
- **真实库未迁移**；B3.4 迁移预案未执行，C1/C1.1/C2/C3 均未修改真实库。

## 平台与不在范围

- Windows 10/11 x64 桌面端：已完成源码、打包、安装包和 C3 AI 工作区本机验收；干净 Windows 环境验收尚未执行。
- macOS、Linux：桌面封装尚未构建和验收；现有代码未声明支持，AI 桌面桥接与 Keychain/keyring 也未在真实系统验证。
- Android/iOS：只有 DataPort 契约和测试，没有原生应用或原生 AI 桥接。
- 云同步、账号、多用户协作、远程访问不在当前范围；传统笔记 API 没有身份认证。
- 自动更新、代码签名和干净 Windows 虚拟机验收仍未完成。

## 待确认

1. 是否授权执行真实库迁移，并确定迁移窗口、操作人与备份位置。
2. 是否接受 B3 已知限制（无独立冲突中心、5MB 配额、多标签页、未做断电/磁盘写满物理测试）。
3. 是否提供 macOS/Xcode/Apple 签名、Linux、Android 构建环境（阶段 G）。
4. 是否发布 V2.0.1 补丁 Release；候选构建、完整回归、安装包与 V2.0.0→V2.0.1 升级验证已通过，12-07 已复核远程 c37f883 与 CI 47642847524；但标准 GCM 尚未恢复、代码签名和干净 Windows 虚拟机验收仍未完成，发布仍需明确授权。
5. 是否接受发布包暂不提供用户可见的备份/恢复入口，以及 macOS/Linux/Android/iOS 未构建、附件管理与附件备份/恢复增量尚未测试或打包这些已记录的能力缺口。
