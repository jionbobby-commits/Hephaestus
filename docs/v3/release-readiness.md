# Hephaestus V3.0 发布就绪追踪（2026-12-27）

> **当前判定：BLOCKED，不能发布 V3.0。** 今天是发布冲刺首日；本文是依据当前工作树、实际执行的本轮检查与只读审计得到的门禁快照，不是发布日期承诺。代码合入 `main`、既有 V2 候选包可安装，都不等于 V3.0 已验收或已发布。今天只实施一项 P1 修复（自定义数据目录的密钥存储隔离），其余确认问题保留为下一工作日优先项。没有创建 V3 Tag/Release、没有修改 V2.0.0 或 V2.0.2-rc.1 资产。

## 状态与证据等级

- 状态仅用：PASS / PARTIAL / FAIL / BLOCKED / NOT IN SCOPE。PASS 仅指该行的有限已执行范围，不代表整个产品发布通过；PARTIAL 表示存在真实实现/通过证据但验收门未满足；FAIL 表示已复现违反契约或必需发布门缺口；BLOCKED 表示当前环境或上游前置条件不足。
- 证据分层：① 确定性单元/集成/假 transport；② 隔离临时 SQLite/DPAPI/FakeWebview 的真实本地进程；③ 实际 pywebview/WebView2 窗口与本地模拟端点（旧证据，不是 V3 新包）；④ 真实第三方模型/干净安装环境/Android 真机未取得。测试通过不自动升格证据等级。
- 发布基线源码与本轮工作树见[今日日报](reports/2026-12-27-daily-development-report.md)；问题位置以该基线文件行号为准，本文件不改写旧报告。

## 发布门矩阵

| 模块/门 | 状态 | 代码与测试位置 | 已执行证据 | 剩余风险 | 发布阻塞 |
| --- | --- | --- | --- | --- | --- |
| A1 Provider、普通/工具聊天、流式/非流式、结束与取消 | PARTIAL | app/v2/ai/adapters.py；app/v2/ai/chat.py；app/v2/ai/tool_calling.py；tests/test_v2_ai*.py | 12-24~26 的协议、取消、持久化 CAS 回归保留；今日定向 70 passed、1 skipped、2 warnings；见下文本轮全量结果 | 仅 fake transport、模拟 HTTP；无真实 Ollama/付费 Provider；结束/取消是协作式，不保证中止第三方 socket；畸形 usage 日志泄露见 A2 | 是（真实模型验收 + 安全门） |
| A2 密钥存储、脱敏、日志与设置边界 | FAIL | app/v2/ai/secrets.py；app/v2/ai/validation.py；app/v2/ai/adapters.py:593-599；app/v2/ai/chat.py:433-441,818-834；app/v2/contracts.py:186,221；app/v2/dataport.py:345-365；app/v2/api.py:357-366；tests/test_desktop.py | **今天已修**：--data-dir 的 SQLite/DPAPI 隔离定向 4 passed；70 passed、1 skipped、2 warnings；真实 headless+DPAPI 重启读回与删除清除通过。**未修**：只读审计在合成值+TestClient/假 transport 内存 DB 复现三项 P1（见下） | 畸形 usage 的服务端 traceback、422 回显、settings 任意秘密键持久化；Windows 默认 DPAPI 删除失败会报错，跨平台 clear/delete 吞错是 P2 | 是（确认安全缺陷；今日修复不覆盖） |
| B 只读 AI 工具授权、预算、注入与边界 | PASS（仅 3 工具只读切片） | app/v2/ai/tools.py；app/v2/ai/tool_calling.py；app/v2/contracts.py；tests/test_v2_ai_tool_calling.py；tests/test_v2_ai_tools.py；tests/frontend/chat.test.cjs | 默认空 grant、最多 3 个去重、只发已授予 definitions；最多 4 轮/每轮 4 个、16,000 字符结果、64,000 上下文、30 秒总超时；越权/未知/重复/畸形/错误脱敏回归；真实源码桌面窗口的本地模拟端点记录首轮 tools=[list_tags]、次轮仅工具结果、无 grant 第三轮 tools=[]；见 docs/v3/reports/2026-12-23-ai-tool-calling-android-validation.md | 没有真实模型遵循工具协议的独立证据（A1）；轨迹不持久化；这是旧源码窗口证据，非新 EXE。无 AI 写入、持久批准、审计、撤销（NOT IN SCOPE） | 不额外阻塞此只读切片；不抵消 A1 |
| C1 DataPort/事务/附件/导出核心 | PARTIAL | app/v2/dataport.py；app/v2/attachments.py；app/v2/note_export.py；tests/test_v2_dataport.py；tests/test_v2_backup*.py；tests/test_note_export.py | 既有回归与今日隔离完整回归包含 DataPort、备份/恢复回滚、附件、导出；只读 backup 审计独立跑 40 passed、1 warning；不把历史打包 V2 export 验收当成新 V3 包验证 | **P1 确认**：update_note 读后再比较 revision，无条件 UPDATE，两个 Session 用旧 rev1 都成功（A 更新被 B 覆盖，二者同为 rev2）；update_conversation 同形状未独立复现。无新 V3 打包的备份/恢复实机验收 | 是（确认并发丢编辑风险） |
| C2 备份/恢复完整性、旧格式兼容与附件维护 | FAIL | app/v2/backup.py:692-694,930-949；app/v2/attachment_maintenance.py:715-719,817-826；tests/test_v2_backup.py；tests/test_v2_backup_ui.py | 正常 create_backup 实际生成 included=true/count=1；审计对真实 V2 DB 备份删除 manifest attachments 与侧车后 verify 仍 PASS，restore 成功但附件文件不存在；40 passed 独立定向不包括 UI/维护全量 | **P1 确认**：缺 attachments 段的 DB 指向附件时被当旧格式放行，恢复后 dangling 引用。P2 静态未见测试：Windows 分隔符不匹配可能把不可读附件误报 missing，物理文件未删 | 是（确认备份恢复完整性门失败） |
| D1 Windows 桌面启动、窗口、原生桥、关闭 | PARTIAL | desktop/main.py；desktop/server.py；desktop/paths.py；desktop/runtime.py；tests/test_desktop.py；tests/test_healthcheck.py；docs/reports/2026-12-21-v2.0.2-rc.1-windows-acceptance.md | 旧 V2.0.2-rc.1 重建包真机窗口/桥接/下载/关窗验收有记录；V3 今日只做真实无头桌面进程+隔离 SQLite/DPAPI（fake provider 配置，不调用模型），未启动 V3 GUI 或打包 EXE | 无本轮重构 UI 的证据；旧包不包含 V3 源码。不可用“旧 EXE 通过”替代新包审查 | 是（当前候选未验收） |
| D2 Windows 可复现构建与安装/升级/卸载保留数据 | BLOCKED | VERSION；app/version.py:9；desktop/__init__.py:3；build/Hephaestus.spec；build/version_info.txt；installer/Hephaestus.iss；tests/test_installer.py | 只读发布清点：版本仍 2.0.2-rc.1 / 数值 2.0.2.1；最新 dist 仍是 12-21 的 V2 candidate；无 V3 EXE/ZIP/Setup/SHA256SUMS；源代码提交后需一致版本、重建、全新隔离 CLI 自检与静默安装/覆盖升级/卸载/重装保留数据、哈希和许可证验证 | 安装测试会按 VERSION 找候选或可跳过缺失产物，可能给旧/空证据；不能称今天已构建/签名或发布 | 是（环境/发布链前置未完成，且要求源码变更后重建） |
| E Android/Capacitor 原生 | BLOCKED | mobile/src/*.ts；mobile/tests/contract.test.ts；docs/v3/reports/2026-12-23-ai-tool-calling-android-validation.md | 正式 mobile 只有 Node/TS 契约内核：6 passed、tsc 0；12-23 仅临时目录 `capacitor add android` 生成壳成功，Gradle 失败因无 JAVA_HOME/Java；无 SDK/adb/模拟器/设备/APK/Keystore 真机验证 | 宿主 SQLite 重开/回滚/附件读回不是 Capacitor 原生 SQLite/SAF/Keystore 证据；没有真机不宣称验证 | 不作为 Windows V3.0 发布前置，但不能纳入已交付平台；Android 原生未验收 |
| E iOS/Linux/云同步/AI 写入 | NOT IN SCOPE | docs/v3/platform-roadmap.md；docs/v3/sync-design.md；app/v2/ai/tools.py | 本轮未安装 Xcode/macOS、Linux 发行版环境；无同步/AI 写实现，仅设计 | 不纳入 12-31 Windows V3.0 候选，不说已支持；未来需要独立安全里程碑 | 否（范围外） |
| F CI、许可证与发布说明 | PARTIAL | .github/workflows/tests.yml；.github/workflows/windows-build-validation.yml；tests/test_release_metadata.py；LICENSE 缺失；THIRD-PARTY-NOTICES；docs/release-notes*.md | 只读清点：常规 Actions 可运行；windows-build-validation 路径过滤只覆盖 workflow/build/installer，硬编码部分旧 Setup 名，不能自动证明新 V3 候选、全部安装流程、onefile/ZIP/哈希可复现 | 没有新 V3 资产/说明/许可证更新/最终验收报告；今天不发布，不能提供正式 SHA256 清单 | 是（发布前须补齐并实跑） |

## 今日确认的发布阻断项

### R-01 已修复：自定义数据目录的密钥存储跨配置泄漏

位置：desktop/paths.py、desktop/main.py prepare_environment；回归：tests/test_desktop.py 的 prepare_environment 4 项（检查项总数 4 passed）。启动参数 `--data-dir` 现在同一配置根固定数据库、附件与 `secrets/`；即使继承 LOCALAPPDATA、HEPHAESTUS_DATA_DIR 或 HEPHAESTUS_SECRET_DIR，也不读写别的配置的密钥。默认根同样固定（根是实际解析后的配置目录）。只证明配置隔离，不证明加密算法审查或上层不泄露。详见日报 4、8、9 节。

### R-02 未修：畸形上游 usage 的异常 traceback 可能把凭据写入服务端日志

只读审计使用合成 key、TestClient、假 transport、内存 DB：Provider 返回正常聊天文本但 `usage.prompt_tokens` 是错误类型且等于该合成 key；adapters.py:593-599 直接构造 AIChatUsage，Pydantic ValidationError 文本含 input_value；普通非流式 chat.py:433-441、流式 chat.py:818-834 的 logger.exception 记录完整 traceback。两条路径捕获日志都含 sentinel；响应体不含。工具循环路径已有不打 traceback 的保护，普通/流式旧路径遗漏。需限制 usage 类型/日志只记类型与安全错误码，并补普通/流式回归；不含真实凭据。定级 P1，发布前必修。

### R-03 未修：FastAPI 422 对非常规请求形状仍回显合成秘密

validation.py:43-50 只处理命中的 dict/list 字段，标量不处理。审计实测：POST /api/v2/ai/providers，正常 JSON 但顶层是 JSON 字符串；或合法对象加未知 `openai_api_key`；或 text/plain 原 JSON 对象，422 details.errors[*].input 含合成 sentinel。对照列表内部 api_key 会被 [REDACTED]。既有安全回归只涵盖列表和 api_key/clear_api_key 冲突。需覆盖所有请求形态/未知键，避免反射秘密；定级 P1，发布前必修。

### R-04 未修：settings 任意扩展键可把合成秘密明文存入 SQLite 并回显

contracts.py AppSettings/AppSettingsPatch 允许 extras；dataport 序列化每个字段写 v2_settings；api.py settings 不在 AI capability 中间件保护范围。审计 PATCH /api/v2/settings 传 {"api_key": sentinel} 后 200 回显、GET 仍回显、SQLite 行含明文。正常 UI 不发送此字段；它违反“密钥不写 SQLite”的承诺，需 whitelist/fail-closed 与回归；定级 P1（非默认 UI 路径）。

### R-05 未修：笔记 revision 检查与写入非原子，并发旧版本可同时成功丢更新

dataport.py:198-223 先读 ORM/revision 比较再提交，无 `WHERE revision=:expected` 条件 UPDATE/行锁；请求共享锁不妨碍读者并行。审计双 Session 同载 rev1、屏障后 A 成功标 A-wins rev2，B 以旧缓存 rev1 仍成功写 B-stale rev2；最终 A 丢失且两者同号 revision。未做 update_conversation 独立复现，不扩大结论。需要 owner 层原子 CAS + 双连接并发/冲突回归；定级 P1。

### R-06 未修：缺失 attachments manifest 段可绕过新备份一致性核对

backup.py 对无 attachments 键/None 返回 included=False；v2_attachments 与侧车交叉验证只 included=true。审计对真实 V2 测试 DB+附件正常备份后删 manifest attachments 段及侧车，verify_backup_details 仍通过，restore_backup 到新 target 后 DB v2_attachments 引用 att1 但 attachments 目录不存在。旧 DB-only 兼容是有意行为，但必须有可信边界，不能将带附件引用的损坏新备份当旧格式。需要可核验的版本/完整性规则（不凭空改 schema）与回归；定级 P1，发布前必修。

### R-07 其他风险/未验证（未定为今日阻断）

- P2 跨平台 Keyring/SecretTool/macOS delete 吞错：库中清除成功但系统凭据可能残留；当前 Windows 默认 FileSecretStore 不受此吞错路径影响。
- P2 静态候选：Windows 附件维护用 `os.sep` 匹配规范化 `/` 前缀，可能把不可读子目录附件误报 missing；未见自动删除证据、无专项测试，需单独复现。
- 备份路径 `_unique_path` exists 后选择非原子同微秒竞争是未复现候选，不冒充确认缺陷。
- 真实 Ollama/第三方 Provider 不在本机，未下载模型；无真实干净 Windows 环境重装 V3。所有已确认缺陷探针使用合成数据，没有写真实用户 DB/附件。

## 下一工作日（12-28）优先门与收敛

1. 先处理 R-02/R-03/R-04 的秘密输出面，保持今天数据目录隔离补丁；每项先回归再最小修复，并重新跑 AI/密钥/设置相关整套测试。
2. 同日优先安排 R-05 的持久化原子 CAS 与 R-06 的备份完整性修复，不能因为功能通过就跳过硬故障验收。
3. 只有源码安全与数据门满足后，再统一版本、重建并核验新候选；目前禁止将 12-21 资产改标签当 V3。每日继续追加门禁结果与真实证据；12-31 仍仅在所有门通过且用户授权发布时发布。
4. 真实模型与 Android 原生保留未验证；若要五天内收敛，Windows V3.0 候选限定已有本地稳定功能、显式只读 AI 与已验证 Windows 数据/安装链，不把移动/同步/写入治理打包承诺。

## 本轮执行快照（交付后回填）

完整隔离回归：316 passed、1 skipped、2 warnings（300.75s，退出码 0）。主修复 `be2399e9e72e8440814fa8008c79327eb17f8382` 已在本地签名；普通 git push 连接重置后按 Git Data API 核对相同提交/tree/parent/签名并推送。功能分支与 `main` 的 `Tests` 均 success（`52113074854`、`52113275621`），随后以非强制 fast-forward 将 `main` 与该签名提交对齐；本地 `HEAD/main/origin/main` 一致、工作树干净。GitHub viewer `jionbobby-commits` 当日贡献在合入 main 后由 0 实测为 1，restricted=0；平台签名状态 `verified=false / unknown_key` 与本地 `G` 分开记录。**上述是代码合入与 CI，不是发布 V3；发布门仍 BLOCKED。** 日报/状态文档跟随独立 docs-only 提交。完整证据、传输及限制见[2026-12-27 日报](reports/2026-12-27-daily-development-report.md)。
