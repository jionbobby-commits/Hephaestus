# Hephaestus V3.0 发布冲刺日报（2026-12-28）

本报告只记录 2026-12-28 实际执行的审计、代码、测试与交付证据。今日范围为发布阻断 R-02 / R-03 / R-04：凭据不通过 Provider 异常/日志、请求校验响应和普通 settings 持久化外泄。模拟 Provider、本地真实进程与真实第三方模型是不同证据等级，下文分别标明。

## 1. 今日目标

作为 V3.0 发布冲刺第二日，在保留 12-24~27 的只读工具、取消、会话生命周期和配置隔离修复前提下，统一治理凭据输出面：(1) 畸形 Provider 响应、意外异常及服务端日志不透传合成 API key；(2) FastAPI 请求校验 422 不反射原始 input、ctx 或整组错误；(3) GET/PUT/PATCH `/api/v2/settings` 不接受、不落库、不回显普通设置中的任意凭据，同时保留专用 Provider 密钥流和普通扩展设置。今天不修改 R-05、R-06，不发布 V3，不触动真实用户数据库、V2 资产或正式 Release。

## 2. 开发前 Git 基线

- 工作目录 `D:/Users/Bobby-Zhang/Documents/Hephaestus`，GitHub `jionbobby-commits/Hephaestus`，默认分支 `main`。
- 开发前分支 `feat/v3-ai-tools-foundation`；本地 HEAD、功能分支远端与 `main` 基线均为 `65d84c55add622c17912d651c674bb73d6dd5532`，工作树先查为空。该基线来自前一日普通 fast-forward 合入的发布门审计和配置隔离修复。
- `VERSION` 仍为 `2.0.2-rc.1`，是既有 V2 预发布候选基线，并非 V3 版本。已存在的 GitHub Pre-release `v2.0.2-rc.1`（id 489781221）与稳定 `v2.0.0`（id 462240213）均未改动；没有 V3 tag/release。
- 本日先在只读审计后创建统一合成哨兵套件 `tests/test_v3_security_canary.py`；初跑失败证明问题存在后才修改生产代码。未覆盖 Codex 已有工作或重写历史。

## 3. 今日审计范围与 R-02/R-03/R-04 实际结果

| 门 | 审计前实际状态 | 今日结果 | 证据范围 |
| --- | --- | --- | --- |
| R-02 Provider 畸形响应、凭据与日志/异常链 | FAIL：普通非流式/流式在畸形 usage 时可把合成 key 写入服务端 DEBUG traceback | 已修复；新哨兵及本地无头进程回归通过 | fake transport + 实际本地无头进程 + 确定性模拟 HTTP Provider |
| R-03 FastAPI RequestValidationError 回显 | FAIL：未知键、嵌套/列表敏感键、非常规请求体等原始错误 input/ctx 可包含合成 key | 已修复；常规字段定位和错误信封保留 | TestClient、本地 FastAPI 实际进程 |
| R-04 settings 任意键/凭据持久化与 GET 回显 | FAIL：普通设置 PATCH 可把合成 key 原样写 SQLite 并返回/读回 | 已修复；新凭据拒绝、旧污染行只隐藏不删除 | 内存/实际 TEMP SQLite、API 和日志/盘面扫描 |
| R-05 笔记 revision 并发、R-06 备份附件完整性、D2 新 V3 候选 | 既有 P1/发布前置未修或未验证 | **今天没有修改，也未声称通过** | 发布门仍 BLOCKED |

这是针对上述三个已确认攻击面/缺陷的有限 PASS，不是全产品安全认证。真实第三方模型未审计，R-05、R-06 与新 V3 打包仍是发布阻断。

## 4. 实际根因与复现证据

1. **R-02：** `app/v2/ai/adapters.py` 的成功响应路径直接以畸形 `usage` 字段构造 `AIChatUsage`；Pydantic `ValidationError` 的文本含失败输入（合成 key）。`app/v2/ai/chat.py` 的普通非流式与普通流式路径的宽泛异常处理使用 `logger.exception`，将带原输入的错误栈写服务端 DEBUG 日志。工具路径已有较安全保护，但不是统一边界。Direct fake transport 测试证实异常的 `str/repr/args` 可含哨兵；API 测试证实日志含哨兵，而普通 API 响应不一定包含。问题因此是「日志与内部异常泄漏」而非所有路径的响应回显。
2. **R-03：** `app/v2/ai/validation.py` 旧实现仅对命中的 `dict/list` 类错误做局部清理，仍序列化 Pydantic 提供的 `input`、`ctx`、可能 URL 等；顶层标量 JSON、text/plain 的原 JSON 对象、未知 `openai_api_key` 等形状会绕过。实际 422 响应的 `details.errors[*].input` 或 `detail` 可观察合成哨兵。
3. **R-04：** `AppSettings` / `AppSettingsPatch` 原采用允许额外字段的模型，`SqlAlchemyDataPort.update_settings` 把任意变化值序列化到 `v2_settings`；GET 逐行 JSON 解码返回。故 `api_key`、别名、嵌套 `access_token` 甚至普通名为 `custom_badge` 但包含 `sk-` 的值可 200、回显并落 SQLite。全流程不使用真实密钥，测试值为明确虚构哨兵。
4. **测试先行：** 新 `tests/test_v3_security_canary.py` 初次执行 `39 failed, 2 passed, 1 warning in 2.99s`，失败覆盖上述三个根因；两个通过项为已有正常行为（普通设置扩展往返、未注册工具拒绝）。随后才写生产修复。最终同一完整哨兵套件 `41 passed, 1 warning in 1.41s`；没有删除、跳过或弱化原测试。

## 5. 修改文件

代码主提交（8 个文件，`+705/-167`）：

- [app/v2/ai/adapters.py](../../../app/v2/ai/adapters.py)：Provider 成功响应/流式/工具边界安全归一化，固定错误替代带输入的校验异常。
- [app/v2/ai/chat.py](../../../app/v2/ai/chat.py)：普通与工具、同步与 SSE 的异常边界安全脱钩与结构化安全日志。
- [app/v2/ai/validation.py](../../../app/v2/ai/validation.py)：422 错误字段与位置白名单。
- [app/v2/contracts.py](../../../app/v2/contracts.py)、[app/v2/dataport.py](../../../app/v2/dataport.py)：普通设置凭据键/值拒绝、持久化防御、历史污染行只读隐藏。
- [tests/test_v3_security_canary.py](../../../tests/test_v3_security_canary.py)：新增 41 项统一合成哨兵回归。
- [tests/test_v2_ai_security.py](../../../tests/test_v2_ai_security.py)：加强已有 422 断言，只允许 loc/type/msg 且拒绝哨兵。
- [docs/v3/release-readiness.md](../release-readiness.md)：R-02/03/04 根因、修复范围、剩余风险和门禁；其余状态/日报/README 等文档由随后独立 docs-only 提交同步。

未修改生产前端、DB schema/迁移、工具权限、密钥专用表单、安装器、版本号、V2 资产或正式 Release。测试脚本、日志、临时 DB 与应用截图均未纳入仓库。

## 6. 修复设计与边界

- **Provider 边界白名单：** `_safe_token_count` 只接受 `None` 或非 bool、非负的内建 int；负数、bool、字符串、字典等导致固定 `AIError(invalid_provider_response, HTTP 502)`，不构造含原字段的 Pydantic 校验异常。`_openai_usage` / `_ollama_usage`、结束原因、内容碎片、模型列表和工具参数解析在输出进入服务层前验证。OpenAI-compatible 与 Ollama、普通/流式/工具路径保持原传输行为。
- **异常链与日志：** 上游异常被映射为已定义的通用 `AIError`；未知异常在 ChatService 边界只保留安全 `details.reason=type(exc).__name__`，不把原异常作为新异常的 `__cause__`/`__context__`，除安全响应外不在 `except` 内 re-raise 带上下文的原异常。普通/工具、同步/SSE 日志只用会话/消息安全标识、动作、异常类型，不记录上游正文、异常 message、请求头或 key。既有停止优先/持久化 CAS 分支未改。
- **422 仅白名单：** `sanitize_validation_errors` 只输出 `loc/type/msg`；`loc` 仅保留合法短字段名与非负整数下标，含秘密形状的位置变为 `<redacted>`。不再序列化 raw `input`、`ctx` 或 URL；AI 路由保留统一错误 envelope，非 AI 路由保留 `detail`。业务模型和合法字段定位不变。
- **普通设置不是密钥库：** 模型入口拒绝常见凭据键名（大小写/连字符/驼峰/嵌套/list 归一化）、凭据样式字符串和普通设置顶层/嵌套敏感名；安全扩展（如 `future_display`）仍往返。DataPort 内写前第二道检查防止内部调用绕过。读取遇到历史已污染的整条值则隐藏该项，原行保留，**不自动删除/迁移用户配置文件**。专用 Provider `SecretStore` / `has_key` 流保持独立。
- **边界：** 正则/名称语义是防御层，不宣称可识别一切未知编码/隐写/任意内容秘密；历史明文如果已经写入磁盘，修复只阻止继续回显/新增，需要用户批准后的单独清理。今天未在真实用户目录执行清理或验证真实个人密钥。

## 7. 统一哨兵/实际本地运行证据

统一合成哨兵与虚构账号/笔记仅存在隔离测试。测试检查的对象不止 HTTP：还包括 SSE 事件、`caplog` DEBUG 日志、SQLite 所有表/原始盘面、异常对象 `args/str/repr/details` 和 cause/context 链；R-04 还检查普通读回、旧污染行、重启及专用 SecretStore 管理保持不变。

实际本地探针（临时脚本/证据不入库）使用 `.venv` 的 `python -m desktop.main --headless`，启动真实 FastAPI/uvicorn，临时数据目录下真实 SQLite 与 Windows 文件 DPAPI，另在 loopback 运行明确标注非真实模型的确定性 HTTP 模拟 Provider。使用合成 capability、虚构 key 和合成响应；仅访问 TEMP，不启动真实 GUI、不调用真实第三方/付费 API。实际结果：

- 通过受限 API 创建带合成 key 的 Provider 实际返回 201、`has_key=true`；响应、stdout/stderr、DEBUG 日志及 TEMP 文件盘面未命中合成明文。
- 未知 Provider 字段和顶层标量 JSON 实际 422，错误条目仅 `loc/type/msg`；普通设置的多种凭据形状 422，安全扩展值写入后 GET 读回保留，持久化正常。
- 模拟 Provider 返回带合成哨兵的畸形 usage：普通同步 502 `invalid_provider_response`、SSE 收到安全 `error` 事件、工具回合 502；响应/流/日志/DB 无哨兵。意外异常走固定 503，无 traceback/内部类型外泄。
- 模拟 HTTP 实际观察普通同步与 SSE 均使用内部 `chat_stream` 收集（流式请求），工具回合为非流式 `stream=false`、tools 1 个。探针首跑曾把普通同步误期望为上游非流式而断言失败；核对调用链确认这是探针预期错误，并非产品缺陷，只纠正测试预期后重跑通过。
- 两次真实本地进程退出码均 0；停止后盘面扫描（虚构数据文件 4 个）无哨兵，重启读回设置仍在且 Provider `has_key=true`，最终删除 Provider 返回 204 并移除密文记录。本证据为实际本地进程 + 模拟端点，**不是真实 Ollama/OpenAI 模型、第三机构建或桌面窗口验收**。

## 8. 新增与强化测试（含 commands/results）

主命令均在项目 `.venv/Scripts/python.exe` 下执行，隔离环境变量 `HEPHAESTUS_DATABASE_URL=sqlite:///C:/Users/Bobby-Zhang/AppData/Local/Temp/...`。

- `python -m pytest -q tests/test_v3_security_canary.py --tb=short`：修复前基线 **39 failed, 2 passed, 1 warning, 2.99s**；修复后同一文件 **41 passed, 1 warning, 1.41s**。
- **R-02 新增：** OpenAI-compatible 与 Ollama × 普通/流式/工具坏 usage（bool、负数、字符串、复合值）；坏 finish_reason、内容碎片、模型列表/工具参数；API 普通/流式/工具 usage 与未知异常；ChatService 意外异常及日志、DB、异常链。
- **R-03 新增：** Provider `api_key` 与 `clear_api_key` 冲突、未知字段、嵌套 dict/list、顶层标量、text/plain 原始 JSON；检查 422 的精确键集合、安全 loc/type/msg、日志和 DB 不含哨兵，普通错误消息仍保留。
- **R-04 新增：** settings PATCH 的敏感键/别名/嵌套/数组与值形状拒绝；正常设置往返；旧污染行 GET 隐藏且原 DB 行保持不删除。专用 Provider SecretStore 的既有路径未改，相关安全/桌面测试回归通过；本次本机 DPAPI 探针另行覆盖保存后 `has_key=true`、重启读回与删除返回 204。
- **强化：** `tests/test_v2_ai_security.py` 对既有 422 的断言收紧为仅 loc/type/msg，不再接受 `[REDACTED]` 占位反射；没有删除/跳过原测试。
- **关联定向：** `python -m pytest -q` 对 canary、AI/chat/security/tools/tool_calling/lifecycle、DataPort/API/桌面相关测试集 **251 passed, 1 skipped, 2 warnings in 32.93s**，退出码 0。

## 9. 隔离全量回归

命令：先设 `HEPHAESTUS_DATABASE_URL` 指向 TEMP 的独立 `heph-20261228-security-full.db`，再运行 `.venv\Scripts\python.exe -m pytest -q`，工作目录为项目根；无并行 GUI/安装测试干扰。

- **357 passed, 1 skipped, 2 warnings in 255.62s（0:04:15），退出码 0。**
- 1 skipped 为既有条件测试 `test_file_secret_store_fails_closed_without_dpapi`（本机 Windows DPAPI 可用而不触发无 DPAPI 分支）；不是跳过失败用例。
- 2 warnings：既有 Starlette `TestClient` 建议 httpx2 的弃用提示；既有 OpenAPI 重复 operation id `export_notes_api_v2_exports_notes_get`。今日未扩大范围修这些非阻断警告。

## 10. 前端与静态检查

- `.venv\Scripts\python.exe -m compileall -q app desktop tests`：退出码 0。
- 打包运行时自带 Node v24.22.3 `--check` 检查 `static/chat.js`、`static/dataport.js`、`static/note-search.js`、`static/script.js`：四者退出码 0。
- 同一 Node `--test tests/frontend/chat.test.cjs tests/frontend/dataport.test.cjs tests/frontend/note-search.test.cjs`：**20 passed, 0 failed**。
- `mobile/` 既有宿主契约测试（Node `--experimental-strip-types --experimental-sqlite --test tests/contract.test.ts`）：**6 passed, 0 failed**；`mobile/node_modules/typescript/bin/tsc --noEmit -p tsconfig.json` 退出码 0。这是宿主内核测试，不是 Capacitor/Android 原生或 Keystore 验证，不能称今日取得原生证据。
- `git diff --check` 退出码 0。静态敏感信息扫描只命中明确虚构的测试哨兵与检测用正则（新增/修改的测试代码均有 `never-real` fixture）；未发现真实 API key、cookie、oauth token、私钥或用户笔记内容新增入库。未打印/写入任何真实凭据。

## 11. 真实本机验证

今晚取得的是**实际本地无头桌面后端进程 + Windows DPAPI + 隔离 TEMP SQLite + 明确模拟的本机 HTTP Provider** 的端到端证据，详见第 7 节；它验证 FastAPI 验证处理、Provider 错误边界、DPAPI 引用/删除与 SQLite 持久化的真实集成。它**不是**真实第三方模型审计，也不是实际 pywebview/WebView2 GUI、新 EXE/安装包或干净 Windows 机器验收。未发现/安装真实 Ollama 模型；没有调用付费 API、没有模型下载、没有真实用户密钥。今天未修改 UI，未宣称完成安装器重建。

## 12. 真实用户数据库只读检查

唯一允许的检查是在实际用户配置上以 `Get-Item`、`Get-FileHash` 读取元数据/散列，未打开写连接、迁移、备份、恢复、清理或读取笔记正文。路径 `C:/Users/Bobby-Zhang/AppData/Local/Hephaestus/hephaestus.db`：开发前基线至修复后重查均为 size **16384** bytes，LastWriteTimeUtc **2026-12-22T14:20:53.4062325Z**，SHA256 `441F092F52E9C1D98A6363B75460C6243D41BDA49234D5A4AB0C0A946FD8C36C`，前后相同。历史早先观察的散列不同已由前日报告披露，本轮不做归因，也不声称读取其内部笔记。用户数据库未被本次测试/运行探针用作数据目录。V2 发布资产只读 GitHub 核对：`v2.0.2-rc.1` id 489781221 仍 prerelease、五资产与既有 digest/size 相同；`v2.0.0` id 462240213 仍稳定、四资产 digest/size 相同；tags 开列未见 v3。

## 13. 提交 SHA

今日生产修复和对应新测试的主提交为 `3dbc8735714ecfb92175686b5755264271983779`（短 `3dbc873`），父提交 `65d84c55add622c17912d651c674bb73d6dd5532`，主题 `fix(ai): prevent credentials reflecting through errors and settings`。作者与提交者 Bobby Zhang `<jionbobby@gmail.com>`，真实本地时间 2026-12-28 19:12:29 +08:00，本地 SSH 签名校验 Good。GitHub API 关联 `author.login=jionbobby-commits`、签名对象存在但平台 `verification.verified=false / reason=unknown_key`（本地签名公钥未注册），不把本地 Good 误写为 GitHub Verified，也不据此断言邮箱未验证。本报告及 README/CHANGELOG/ROADMAP/V3 状态和图表的同步是随后独立 docs-only 提交，其哈希由最终交付记录给出，不将文档提交冒充生产修复提交。

## 14. 推送与 main/Actions

- 主修复提交在功能分支 `feat/v3-ai-tools-foundation` 上通过普通 `git push` 首次成功；随后切到 `main`，普通 `git merge --ff-only 3dbc...`（无冲突、无 force、未重写历史），再普通 `git push origin main` 成功。今日未用 API 模拟普通推送，也未 force push。
- GitHub API 重查 feature 与 main 的 `refs/heads/...` 均为 `3dbc8735714ecfb92175686b5755264271983779`，默认分支仍 main。待 docs-only 提交再普通 push 并 fast-forward main，最后远端/工作树状态以交付记录为准。
- 两处 Actions（workflow `Tests`）实际均 completed/success：feature run [52282956347](https://github.com/jionbobby-commits/Hephaestus/actions/runs/52282956347)，branch `feat/v3-ai-tools-foundation`，created `2026-12-28T11:12:50Z`，updated `11:14:18Z`；main run [52283001303](https://github.com/jionbobby-commits/Hephaestus/actions/runs/52283001303)，created `2026-12-28T11:13:06Z`，updated `11:14:17Z`。此处是代码提交的 CI 事实，不是发布批准或真实模型验收。

## 15. GitHub 贡献证据（含 snapshot time）

- 认证后 GraphQL `viewer.login=jionbobby-commits`，`contributionsCollection(from: 2026-12-28T00:00:00+08:00, to: 2026-12-28T23:59:59+08:00)` 在 **2026-12-28T11:16:29Z** 查询：`contributionCalendar.totalContributions=1`，日历日 `2026-12-28 contributionCount=1`，`restrictedContributionsCount=0`。这是在主修复已普通推送并 fast-forward 进入默认 main 后的快照；此前未抓取今日初始查询，不能量化增长差额或提前宣称后续 docs-only 提交的计数。
- GitHub API 主提交的 author/committer login 都是 `jionbobby-commits`，且提交在默认 main；同时签名分级是 `verified=false / unknown_key`，两者分开记录。认证 token 权限不含读取已验证邮箱列表（user:email 检查此前后曾返回 404），故不冒充已核对平台邮箱认证真值。未通过空提交/伪日期/重写历史制造贡献；实际贡献日历只报告查询返回。

## 16. 剩余风险/发布门

- **发布门总体 BLOCKED，不允许发布 V3.0。** R-02/R-03/R-04 的修复让 A2 保持 PARTIAL 并关闭这三个具体外泄面，不等于所有凭据处理已经形式化证明；字符串/键名检测是启发式边界，旧明文行可能仍在用户磁盘，只隐藏不自动清理。
- **R-05 未修：** 笔记旧 revision 并发更新可双成功丢更新，需要持久化 owner 层比较并交换/等价原子事务及双连接回归；今天没有改 DataPort 笔记更新。
- **R-06 未修：** 缺 attachments manifest 段的备份可被误当旧 DB-only 格式放行，恢复可能留下附件悬空引用；需可信版本/完整性契约与恢复证据，不得凭空改 schema。
- **D2 未通过：** 无新 V3 EXE/安装包/SHA256/干净 Windows 验收；不能拿 12-21 V2 预发布候选替代。既有 V2 稳定/候选资产未动；签名未注册、真实 Provider 未审计、Android 原生未验收。
- 两项既有非阻断 warning 与 1 既有条件 skip 已在测试节如实列出；没有通过跳过/删除证明来制造全绿。

## 17. 后续建议

1. 保持发布冻结：先让 R-05/R-06 归零并有不依赖时序巧合的回归、真实 TEMP DB 的并发/恢复实测，再进入版本统一与重建；不要把今日模拟 Provider 通过写为真实模型验收。
2. 普通设置旧明文不要静默删，给用户可审计的迁移/备份/明确确认清理路径；密钥只进专用 SecretStore；不要通过增加红黑名单掩盖持久化边界问题。
3. 持续保留「确定性测试 → 本机真实隔离进程 → 真实第三方/Packaged 验收」矩阵，并分别记录 CI、GitHub 贡献及签名可见性；正式发布要等所有窗口、安装、升级、备份恢复/数据与许可证门验收。

## 18. 明日（12-29）任务

按冲刺计划转入数据/恢复主门：优先为 R-05 在 DataPort 归属层补原子 revision 条件更新及双 Session/文件 SQLite 并发冲突回归，验证旧版本不能覆盖新值；为 R-06 明确新备份带附件引用却缺 manifest 的失败闭环、可信旧格式兼容与恢复无悬空引用，并以独立 TEMP DB+虚构附件实测。保留今日 R-02/03/04 安全边界，当天再跑关联与隔离全量；只有实测和门禁满足才推进新候选，明晚仍不得在未通过时发布 V3。
