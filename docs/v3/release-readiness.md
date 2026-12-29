# Hephaestus V3.0 发布就绪追踪（2026-12-29 更新，初建 2026-12-27）

> **当前判定：BLOCKED（不能发布 V3.0；范围已收窄，R-05/R-06 已修复但发布门尚未全部通过）。** 本文件保留 12-27 基线审计，并追加 12-28/12-29 的修复与实测。12-29 确认并修复 R-05 笔记旧 revision 并发覆盖与 R-06 备份缺 attachments 段/附件清单绕过：新增 29 项回归（CAS 8、备份完整性 21），关联定向与隔离全量通过；首轮 Linux CI 暴露一项新增测试把 junction_root 的错误码限定为 Windows 专属值，修正为接受跨平台安全拒绝码后功能分支与 main 的 CI 均通过。以临时 SQLite 和虚构附件实际执行备份、恢复、篡改拒绝与回滚。A1 真实 Provider 验收、D2 新 V3 构建/安装/升级链、F 发布资料等仍阻塞；没有创建 V3 Tag/Release，没有修改 V2.0.0 或 V2.0.2-rc.1 资产。

## 状态与证据等级

- 状态仅用：PASS / PARTIAL / FAIL / BLOCKED / NOT IN SCOPE。PASS 仅指该行的有限已执行范围，不代表整个产品发布通过；PARTIAL 表示存在真实实现/通过证据但验收门未满足；FAIL 表示已复现违反契约或必需发布门缺口；BLOCKED 表示当前环境或上游前置条件不足。
- 证据分层：① 确定性单元/集成/假 transport；② 隔离临时 SQLite/DPAPI/FakeWebview 的真实本地进程；③ 实际 pywebview/WebView2 窗口与本地模拟端点（旧证据，不是 V3 新包）；④ 真实第三方模型/干净安装环境/Android 真机未取得。测试通过不自动升格证据等级。
- 发布前基线审计见[12-27 日报](reports/2026-12-27-daily-development-report.md)，12-28 安全修复的工作树、执行证据和边界见[12-28 日报](reports/2026-12-28-daily-development-report.md)，12-29 R-05/R-06 的复现、最小修复、隔离恢复演练及 Git 事实见[12-29 日报](reports/2026-12-29-daily-development-report.md)；问题位置以对应基线文件行号为准，本文件不改写旧报告。

## 发布门矩阵

| 模块/门 | 状态 | 代码与测试位置 | 已执行证据 | 剩余风险 | 发布阻塞 |
| --- | --- | --- | --- | --- | --- |
| A1 Provider、普通/工具聊天、流式/非流式、结束与取消 | PARTIAL | app/v2/ai/adapters.py；app/v2/ai/chat.py；app/v2/ai/tool_calling.py；tests/test_v2_ai*.py | 12-24~26 的协议、取消、持久化 CAS 回归保留；12-29 隔离全量 386 passed、1 skipped、2 warnings 覆盖这些回归，本轮未改 AI 代码 | 仅 fake transport、模拟 HTTP；无真实 Ollama/付费 Provider；结束/取消是协作式，不保证中止第三方 socket；12-28 已封闭畸形 usage/异常的已知外泄面，见 A2 | 是（真实模型验收） |
| A2 密钥存储、脱敏、日志与设置边界 | PARTIAL | app/v2/ai/secrets.py；app/v2/ai/validation.py；app/v2/ai/adapters.py；app/v2/ai/chat.py；app/v2/contracts.py；app/v2/dataport.py；tests/test_v3_security_canary.py；tests/test_desktop.py | 12-27 的自定义数据目录 SQLite/DPAPI 隔离 4 项保留；12-28 哨兵安全套件 41 项通过；12-29 复跑该套件 41 passed、1 warning，未出现回归，见下方快照与日报。R-01/02/03/04 已修复 | 旧设置中的历史明文行只做读取隐藏、不自动删除/迁移；跨平台 Keyring clear/delete 语义为 P2；仅模拟上游，非第三方真实模型审计。A1 真实模型及剩余发布门仍阻塞 | 是（总体 A2/A1 未完成；R-02/03/04 此行修复不再单列阻断） |
| B 只读 AI 工具授权、预算、注入与边界 | PASS（仅 3 工具只读切片） | app/v2/ai/tools.py；app/v2/ai/tool_calling.py；app/v2/contracts.py；tests/test_v2_ai_tool_calling.py；tests/test_v2_ai_tools.py；tests/frontend/chat.test.cjs | 默认空 grant、最多 3 个去重、只发已授予 definitions；最多 4 轮/每轮 4 个、16,000 字符结果、64,000 上下文、30 秒总超时；越权/未知/重复/畸形/错误脱敏回归；真实源码桌面窗口的本地模拟端点记录首轮 tools=[list_tags]、次轮仅工具结果、无 grant 第三轮 tools=[]；见 docs/v3/reports/2026-12-23-ai-tool-calling-android-validation.md | 没有真实模型遵循工具协议的独立证据（A1）；轨迹不持久化；这是旧源码窗口证据，非新 EXE。无 AI 写入、持久批准、审计、撤销（NOT IN SCOPE） | 不额外阻塞此只读切片；不抵消 A1 |
| C1 DataPort/事务/附件/导出核心 | PARTIAL | app/v2/dataport.py:199-323；tests/test_v3_note_cas.py；tests/test_v2_dataport.py；tests/test_v2_api.py；tests/test_v2_backup*.py；tests/test_note_export.py | 12-29 修复 R-05：update_note 以含 id+expected revision 的原子 SQL UPDATE 抢占写入，失败/无效标签整笔回滚；favorite/trash/restore 使用条件状态 UPDATE，不再整行覆盖新内容。新 CAS 8 项，关联 DataPort/API/备份 39 passed、1 warning，隔离全量 386 passed、1 skipped、2 warnings | 笔记并发旧版本覆盖已由真实独立文件 SQLite 连接复现并修复；update_conversation 的其他并发形态不在本轮范围，未宣称全 DataPort 并发证明；无新 V3 打包端到端验证 | 是（C1 整体未完成候选验收；R-05 具体阻断已关闭） |
| C2 备份/恢复完整性、旧格式兼容与附件维护 | PARTIAL | app/v2/backup.py:688-947 及安全快照/恢复调用点；tests/test_v3_backup_integrity.py；tests/test_v2_backup*.py；app/v2/attachment_maintenance.py:715-719,817-826 | 12-29 修复 R-06：缺失/截断附件清单不再以旧格式放行；校验 DB 引用、精确文件树、大小/SHA256/路径/重复/大小总计与 junction/symlink；恢复前后双验证、完整安全快照和失败回滚。新完整性 21 项（含 14 个损坏参数变体），真实 TEMP 恢复演练和三种损坏拒绝通过，隔离全量 386 passed、1 skipped、2 warnings | 带附件引用缺清单、多余/缺失/篡改文件、越界/链接路径已测试拒绝且保留目标；Windows 附件维护分隔符 P2 仅是既有静态候选，未在本轮宣称修复；新 V3 包安装/恢复未验收 | 是（C2 整体未完成候选验收；R-06 具体阻断已关闭） |
| D1 Windows 桌面启动、窗口、原生桥、关闭 | PARTIAL | desktop/main.py；desktop/server.py；desktop/paths.py；desktop/runtime.py；tests/test_desktop.py；tests/test_healthcheck.py；docs/reports/2026-12-21-v2.0.2-rc.1-windows-acceptance.md | 旧 V2.0.2-rc.1 重建包真机窗口/桥接/下载/关窗验收有记录；V3 今日只做真实无头桌面进程+隔离 SQLite/DPAPI（fake provider 配置，不调用模型），未启动 V3 GUI 或打包 EXE | 无本轮重构 UI 的证据；旧包不包含 V3 源码。不可用“旧 EXE 通过”替代新包审查 | 是（当前候选未验收） |
| D2 Windows 可复现构建与安装/升级/卸载保留数据 | BLOCKED | VERSION；app/version.py:9；desktop/__init__.py:3；build/Hephaestus.spec；build/version_info.txt；installer/Hephaestus.iss；tests/test_installer.py | 只读发布清点：版本仍 2.0.2-rc.1 / 数值 2.0.2.1；最新 dist 仍是 12-21 的 V2 candidate；无 V3 EXE/ZIP/Setup/SHA256SUMS；源代码提交后需一致版本、重建、全新隔离 CLI 自检与静默安装/覆盖升级/卸载/重装保留数据、哈希和许可证验证 | 安装测试会按 VERSION 找候选或可跳过缺失产物，可能给旧/空证据；不能称今天已构建/签名或发布 | 是（环境/发布链前置未完成，且要求源码变更后重建） |
| E Android/Capacitor 原生 | BLOCKED | mobile/src/*.ts；mobile/tests/contract.test.ts；docs/v3/reports/2026-12-23-ai-tool-calling-android-validation.md | 正式 mobile 只有 Node/TS 契约内核：6 passed、tsc 0；12-23 仅临时目录 `capacitor add android` 生成壳成功，Gradle 失败因无 JAVA_HOME/Java；无 SDK/adb/模拟器/设备/APK/Keystore 真机验证 | 宿主 SQLite 重开/回滚/附件读回不是 Capacitor 原生 SQLite/SAF/Keystore 证据；没有真机不宣称验证 | 不作为 Windows V3.0 发布前置，但不能纳入已交付平台；Android 原生未验收 |
| E iOS/Linux/云同步/AI 写入 | NOT IN SCOPE | docs/v3/platform-roadmap.md；docs/v3/sync-design.md；app/v2/ai/tools.py | 本轮未安装 Xcode/macOS、Linux 发行版环境；无同步/AI 写实现，仅设计 | 不纳入 12-31 Windows V3.0 候选，不说已支持；未来需要独立安全里程碑 | 否（范围外） |
| F CI、许可证与发布说明 | PARTIAL | .github/workflows/tests.yml；.github/workflows/windows-build-validation.yml；tests/test_release_metadata.py；LICENSE 缺失；THIRD-PARTY-NOTICES；docs/release-notes*.md | 只读清点：常规 Actions 可运行；windows-build-validation 路径过滤只覆盖 workflow/build/installer，硬编码部分旧 Setup 名，不能自动证明新 V3 候选、全部安装流程、onefile/ZIP/哈希可复现 | 没有新 V3 资产/说明/许可证更新/最终验收报告；今天不发布，不能提供正式 SHA256 清单 | 是（发布前须补齐并实跑） |

## 发布阻断项登记（12-27 发现；12-28 更新 R-02/R-03/R-04 状态）

### R-01 已修复：自定义数据目录的密钥存储跨配置泄漏

位置：desktop/paths.py、desktop/main.py prepare_environment；回归：tests/test_desktop.py 的 prepare_environment 4 项（检查项总数 4 passed）。启动参数 `--data-dir` 现在同一配置根固定数据库、附件与 `secrets/`；即使继承 LOCALAPPDATA、HEPHAESTUS_DATA_DIR 或 HEPHAESTUS_SECRET_DIR，也不读写别的配置的密钥。默认根同样固定（根是实际解析后的配置目录）。只证明配置隔离，不证明加密算法审查或上层不泄露。详见日报 4、8、9 节。

### R-02 已修复（12-28）：畸形上游 usage 的异常 traceback 曾可能把凭据写入服务端日志

只读审计使用合成 key、TestClient、假 transport、内存 DB：Provider 返回正常聊天文本但 `usage.prompt_tokens` 是错误类型且等于该合成 key；adapters.py:593-599 直接构造 AIChatUsage，Pydantic ValidationError 文本含 input_value；普通非流式 chat.py:433-441、流式 chat.py:818-834 的 logger.exception 记录完整 traceback。两条路径捕获日志都含 sentinel；响应体不含。工具循环路径已有不打 traceback 的保护，普通/流式旧路径遗漏。需限制 usage 类型/日志只记类型与安全错误码，并补普通/流式回归；不含真实凭据。定级 P1，发布前必修。

**12-28 修复结果：** 成功路径的 usage 在适配器边界按非负整数（拒绝 bool/负数/复合值）规范化并构造模型，畸形值只产生固定错误；OpenAI/Ollama 普通/工具/流式路径统一处理。上游异常不再作为新异常的 cause/context 传出；服务端仅记录 type 名称和安全字段。合成 canary 在响应、SSE、DEBUG 日志、SQLite 和异常链分离断言中均未命中。文件与命令见下 12-28 快照。该证据不等于真实第三方提供商已审计。

### R-03 已修复（12-28）：FastAPI 422 曾对非常规请求形状回显合成秘密

validation.py:43-50 只处理命中的 dict/list 字段，标量不处理。审计实测：POST /api/v2/ai/providers，正常 JSON 但顶层是 JSON 字符串；或合法对象加未知 `openai_api_key`；或 text/plain 原 JSON 对象，422 details.errors[*].input 含合成 sentinel。对照列表内部 api_key 会被 [REDACTED]。既有安全回归只涵盖列表和 api_key/clear_api_key 冲突。需覆盖所有请求形态/未知键，避免反射秘密；定级 P1，发布前必修。

**12-28 修复结果：** 请求校验响应采用严格白名单，只保留安全的 loc（字段名/下标）、静态 type/msg，不再序列化 input/ctx/url；AI 路由保留错误信封。普通参数与敏感、未知、嵌套/数组、非 JSON 内容均有哨兵回归。位置或消息中若含秘密样式会被遮蔽/丢弃。未改业务参数契约。详见下 12-28 快照。

### R-04 已修复（12-28）：settings 任意扩展键曾可把合成秘密明文存入 SQLite 并回显

contracts.py AppSettings/AppSettingsPatch 允许 extras；dataport 序列化每个字段写 v2_settings；api.py settings 不在 AI capability 中间件保护范围。审计 PATCH /api/v2/settings 传 {"api_key": sentinel} 后 200 回显、GET 仍回显、SQLite 行含明文。正常 UI 不发送此字段；它违反“密钥不写 SQLite”的承诺，需 whitelist/fail-closed 与回归；定级 P1（非默认 UI 路径）。

**12-28 修复结果：** AppSettings/AppSettingsPatch 的模型入口拒绝凭据键或凭据值（含嵌套与常见命名变体），普通自定义设置仍可保存；DataPort 写前再做防御检查。读取时整条隐藏被污染的历史值，不删除或原地迁移旧 SQLite 数据；已测 GET 不会回显历史 api_key/访问令牌，但旧行仍可能存在，须经批准另行清理。仅专用 Provider SecretStore 流程保存密钥。详见下 12-28 快照。

### R-05 已修复（12-29）：笔记 revision 检查与写入非原子，并发旧版本可同时成功丢更新

dataport.py:198-223 先读 ORM/revision 比较再提交，无 `WHERE revision=:expected` 条件 UPDATE/行锁；请求共享锁不妨碍读者并行。审计双 Session 同载 rev1、屏障后 A 成功标 A-wins rev2，B 以旧缓存 rev1 仍成功写 B-stale rev2；最终 A 丢失且两者同号 revision。未做 update_conversation 独立复现，不扩大结论。需要 owner 层原子 CAS + 双连接并发/冲突回归；定级 P1。

**12-29 修复结果：** update_note 以单条含 id 与可选 expected revision 的 SQL UPDATE 作为首个数据库写操作，成功才解锁标签引用并在同一事务替换标签；失败整笔回滚后重读区分 404 不存在与 409 最新 revision，不再先 SELECT/比对再 ORM 整行写回。favorite/trash/restore 改为原子条件状态 UPDATE 且仅改状态/时间/revision，幂等重复不涨号，旧 Session 的动作不会覆盖新标题/正文。修复前实际测试 11 failed/16 passed（含 R05/R06），线程双连接双成功原断言 2==1 失败及失败更新仍落内容；修复后新套件 29 passed，详见[12-29 日报](reports/2026-12-29-daily-development-report.md)。

### R-06 已修复（12-29）：缺失 attachments manifest 段可绕过新备份一致性核对

backup.py 对无 attachments 键/None 返回 included=False；v2_attachments 与侧车交叉验证只 included=true。审计对真实 V2 测试 DB+附件正常备份后删 manifest attachments 段及侧车，verify_backup_details 仍通过，restore_backup 到新 target 后 DB v2_attachments 引用 att1 但 attachments 目录不存在。旧 DB-only 兼容是有意行为，但必须有可信边界，不能将带附件引用的损坏新备份当旧格式。需要可核验的版本/完整性规则（不凭空改 schema）与回归；定级 P1，发布前必修。

**12-29 修复结果：** 缺失 attachments 段只有同时没有附件侧车、且备份数据库无任何附件引用且为零附件时才作为可信 DB-only 兼容；新备份带任何不一致清单、尾部多余目录/文件或根目录链接/联接都失败。清单严格校验 ID、规范路径与重复项、大小/SHA256/总计和一一对应真实文件树；仅依赖已安装文件的 DB 不被当成已验证备份。create_backup 的“安全副本”也保存并验证完整数据库+附件；restore 在替换前验证暂存副本、替换后再次核验目标，任一步失败回滚原数据库与附件，不留下“半恢复”。旧真实零附件库兼容与正常挂接附件往返、非法路径/篡改/缺文件、目标链接拒绝和恢复后故障回滚均有回归；真实 TEMP 演练见日报。

### R-07 其他风险/未验证（未定为今日阻断）

- P2 跨平台 Keyring/SecretTool/macOS delete 吞错：库中清除成功但系统凭据可能残留；当前 Windows 默认 FileSecretStore 不受此吞错路径影响。
- P2 静态候选：Windows 附件维护用 `os.sep` 匹配规范化 `/` 前缀，可能把不可读子目录附件误报 missing；未见自动删除证据、无专项测试，需单独复现。
- 备份路径 `_unique_path` exists 后选择非原子同微秒竞争是未复现候选，不冒充确认缺陷。
- 真实 Ollama/第三方 Provider 不在本机，未下载模型；无真实干净 Windows 环境重装 V3。所有已确认缺陷探针使用合成数据，没有写真实用户 DB/附件。

## 12-27 记录的下一工作日优先门（历史计划）

1. 先处理 R-02/R-03/R-04 的秘密输出面，保持今天数据目录隔离补丁；每项先回归再最小修复，并重新跑 AI/密钥/设置相关整套测试。
2. 同日优先安排 R-05 的持久化原子 CAS 与 R-06 的备份完整性修复，不能因为功能通过就跳过硬故障验收。
3. 只有源码安全与数据门满足后，再统一版本、重建并核验新候选；目前禁止将 12-21 资产改标签当 V3。每日继续追加门禁结果与真实证据；12-31 仍仅在所有门通过且用户授权发布时发布。
4. 真实模型与 Android 原生保留未验证；若要五天内收敛，Windows V3.0 候选限定已有本地稳定功能、显式只读 AI 与已验证 Windows 数据/安装链，不把移动/同步/写入治理打包承诺。

## 12-27 执行快照（历史，功能分支与 main 已在该轮对齐）

完整隔离回归：316 passed、1 skipped、2 warnings（300.75s，退出码 0）。主修复 `be2399e9e72e8440814fa8008c79327eb17f8382` 已在本地签名；普通 git push 连接重置后按 Git Data API 核对相同提交/tree/parent/签名并推送。功能分支与 `main` 的 `Tests` 均 success（`52113074854`、`52113275621`），随后以非强制 fast-forward 将 `main` 与该签名提交对齐；本地 `HEAD/main/origin/main` 一致、工作树干净。GitHub viewer `jionbobby-commits` 当日贡献在合入 main 后由 0 实测为 1，restricted=0；平台签名状态 `verified=false / unknown_key` 与本地 `G` 分开记录。**上述是代码合入与 CI，不是发布 V3；发布门仍 BLOCKED。** 日报/状态文档跟随独立 docs-only 提交。完整证据、传输及限制见[2026-12-27 日报](reports/2026-12-27-daily-development-report.md)。

## 12-28 执行快照（安全边界）

本节为 12-28 安全修复的已执行证据，不覆盖 12-27 快照。三项问题均先写测试复现：新哨兵套件初跑 **39 failed、2 passed**；最小修复后新哨兵 **41 passed**、关联定向 **251 passed、1 skipped、2 warnings（32.93s）**，隔离全量 **357 passed、1 skipped、2 warnings（255.62s，退出码 0）**。无新 V3 EXE/安装包，发布门仍 **BLOCKED**。代码主提交 `3dbc8735714ecfb92175686b5755264271983779` 本地 SSH 签名 Good、平台关联提交为 `jionbobby-commits` 但签名 `verified=false / unknown_key`；普通推送功能分支及 fast-forward 后的 `main` 均成功，两处 `Tests` 成功（`52282956347`、`52283001303`）。GitHub 日历在代码合入后实测当日计数 1、restricted=0；日报及状态文档为后续独立 docs-only 提交。详细传输、贡献与限制见[2026-12-28 日报](reports/2026-12-28-daily-development-report.md)。

- **R-02：已修复。** app/v2/ai/adapters.py 对 usage/finish/content 和畸形模型列表统一验证，异常在边界转成安全错误且不留 cause/context；app/v2/ai/chat.py 的普通/工具流式/同步路径只记安全类型。回归在 tests/test_v3_security_canary.py，原 tests/test_v2_ai_security.py 的 422 断言更严格；未改取消/生命周期 CAS。
- **R-03：已修复。** app/v2/ai/validation.py 以位置/类型/消息白名单替代敏感字段黑名单修补；显式触发普通、未知字段、嵌套、数组、敏感字段和非常规 JSON；原输入、ctx、raw errors 不进入响应。
- **R-04：已修复。** app/v2/contracts.py 在普通设置读写模型拒绝敏感键/值，app/v2/dataport.py 持久化防御与读过滤联动；专用 Provider 密钥表单和 SecretStore 管理未改，不存新明文。历史明文保持不动仅隐藏，属于已披露剩余风险。
- **保留的发布阻断：** R-05（DataPort 读后提交，没有原子 CAS）与 R-06（新备份缺 attachments 段可被当旧格式）未修改；D2 未构建新 V3 候选。12-28 的安全修复不是发布授权。
- **验证边界：** 确定性假 transport/内存 SQLite、隔离 TEMP SQLite，以及独立本地进程+模拟端点；没有真实模型/付费调用，没有修改真实用户数据库、V2 资产或发布正式 V3。
- **独立本机进程证据：** 实际 `.venv` 无头 `desktop.main` + FastAPI/uvicorn + 临时 SQLite + Windows 文件 DPAPI，仅合成 key/sentinel；启动本机确定性 HTTP 模拟端点（明确非真实模型）。Provider 创建返回 201/has_key=true；未知字段和顶层标量 JSON 返回 422 且 details.errors 只有 loc/type/msg；settings 凭据样式值 422、普通扩展值往返成功；普通同步 usage 502、SSE error 事件、工具 usage 502 均不透传 canary。API/SSE/DEBUG 日志、stdout/stderr、隔离数据目录盘面扫描、重启读回和删除均无哨兵；两次优雅退出码 0。同步服务内部调用 `adapter.chat_stream` 收集片段，因此前两次模拟观察流式请求、第三次工具调用为非流式，属实现路径而非泄漏。证据仅临时目录 `evidence/runtime-local.json`，不提交日志、数据库或凭据；未做真实第三方模型或 V3 GUI 验收。

## 12-29 执行快照（数据完整性修复，范围有限 PASS）

本轮只处理 R-05/R-06，不改变 AI 授权/写工具/UI/版本/安装器或发布。基线（本地 HEAD/main/origin/main）为 `345751460cedbb617df1dc4232a3cbb4bbe09991`；主修复 `59db3f881a1a3f61bba68b991020b3a11265fe16` 仅修改 app/v2/dataport.py、app/v2/backup.py 并新增 tests/test_v3_note_cas.py、tests/test_v3_backup_integrity.py（4 文件 +850/-65）。新增 29 项（CAS 8、备份完整性 21），关联 DataPort/API/备份/UI 回归 39 passed，12-28 凭据/校验/设置套件 41 passed；最终提交树的隔离全量 **386 passed、1 skipped、2 warnings（308.00s）**。首轮提交 `59db3f8` 的主修复与新增测试已使本地套件通过；GitHub Linux Tests `52533570043` 为 **failure**：唯一断言 `assert "unsafe_path" == "attachment_path_invalid"` 出现在新增 junction_root 参数。POSIX 在 backup.py:710 先拒绝符号链接根，Windows junction 在精确树校验以 attachment_path_invalid 拒绝，两者都未放行。仅修正新增测试，使 junction_root 接受这两个安全错误码；非 junction 用例继续精确匹配，未改生产校验。追加签名提交 `354464d28d40b6df2180391cc03a044517f8c138` 后新 29 项通过；Linux CI `52534257657` **378 passed、9 skipped、2 warnings（65.68s）**，普通 fast-forward 合并至 main、无强制；main CI 结果及贡献实查见日报。此更正不放宽 R-06 安全断言，不把首轮失败隐藏为全绿。

实际隔离演练使用临时 SQLite 文件、虚构笔记和附件：备份→验证→恢复至全新目标，数据库引用/附件 511 字节/SHA256 一致；删除附件、篡改字节、移除清单与侧车三类损坏均被 verify 与 restore 拒绝，恢复目标原始字节未变。该证据是本地算法/文件系统集成，不是干净 Windows 安装、新 EXE 恢复或正式发布验收。**R-05、R-06 从阻断清单关闭；总体发布门仍 BLOCKED（A1 真实 Provider、D2 新 V3 构建/安装/升级、F 发布材料等未完成）。** 最新 Git/CI/贡献和风险见[12-29 日报](reports/2026-12-29-daily-development-report.md)。
