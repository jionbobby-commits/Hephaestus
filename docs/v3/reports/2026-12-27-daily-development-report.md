# Hephaestus 2026-12-27 日报：V3.0 发布冲刺首日

> 结论：今天完成并交付一项可验证的 P1 修复（自定义桌面配置的 API Key 存储隔离）；发布门审计同时确认多项同日**未修复的 P1**。代码与完整回归已通过并合入 `main`，但这不等于 V3.0 可以发布。当前正式判定仍为 **BLOCKED**，无新 EXE、安装包、Tag 或 Release。

## 1. 今日目标

在 2026-12-31 的 V3.0 发布冲刺内担任技术、质量与发布责任：先只读审计既有代码、测试、文档和实际产物，建立带证据的发布就绪矩阵；选择一天内可交付的最高优先级问题，先复现再最小修复；执行定向及隔离全量回归、实际本机运行验证；如实记录未验证的平台、真实模型与剩余风险，再按实际贡献要求提交并推送 GitHub。

## 2. 开发前 Git 基线

- 仓库 `D:/Users/Bobby-Zhang/Documents/Hephaestus`；分支 `feat/v3-ai-tools-foundation`，起始 `HEAD`、本地 `origin/feat/v3-ai-tools-foundation`、本地 `main`、`origin/main` 与检查到的 GitHub `main` 均为 `bc0d5568fdd8ffed3eca59163c4fd485a96e9930`，工作树干净。
- 基线包含 12-24/25/26 的只读工具协议与错误边界、停止后迟到失败修复、会话终态持久化 CAS；不重复实现，也不把这些通过当作 V3 发布验收。
- 起始 `VERSION` 仍为 `2.0.2-rc.1`，本轮检查无 `dist` 下新 V3 候选；未改动 V2.0.0 / V2.0.2-rc.1 的稳定/预发布资产或发布说明。

## 3. 审计范围与方法

- 发布门矩阵见[release-readiness.md](../release-readiness.md)：覆盖 A Provider/流式/取消/密钥、B 只读工具、C DataPort/事务/备份恢复/附件/导出、D pywebview/安装/升级/卸载、E 原生与范围外平台、F CI/版本/许可证/发布说明。状态只用 PASS / PARTIAL / FAIL / BLOCKED / NOT IN SCOPE。
- 只读发布清点核对实际版本号、源码、旧 V2 候选包、工作流过滤/测试入口与许可证；只读审计代理分别检查密钥输出面和 DataPort/备份恢复。未让代理编辑仓库；复现探针用合成 sentinel、Fake transport、TestClient/内存或临时数据库。
- 审计线索只是假设；下文列出的确认问题均有实际探针结果。未将“没找到测试”说成产品缺陷，也未将旧 V2 打包验收当作新 V3 包验收。

## 4. 今日审计的实际模块状态

| 模块 | 状态 | 实际证据与边界 |
| --- | --- | --- |
| A1 Provider、普通/工具聊天、流式与非流式 | PARTIAL | 既有协议、取消和持久化 CAS 回归在本轮完整套件通过；本轮 AI/安全/桌面定向 70 passed、1 skipped。真实 Ollama/付费 Provider 未验收。 |
| A2 API Key、脱敏、日志、设置输入边界 | FAIL | R-01 的配置隔离子集已修并有真实 DPAPI 读回；畸形 usage 日志、422 反射、settings 任意键持久化仍由合成值探针确认。 |
| B 只读工具授权/预算/注入边界 | PASS（仅已实现的三工具切片） | 默认空授权、当轮显式 grant、3 个只读工具上限、越权/未知拒绝、轮次/调用/字符/上下文/超时与取消回归。无 AI 写入、附件读取、持久批准/审计/撤销。 |
| C1 DataPort/附件/导出/恢复事务 | PARTIAL | 既有事务、附件、备份恢复回滚与导出回归通过；独立审计复现旧 revision 覆盖，恢复后附件完整性的另一门为 FAIL。 |
| C2 备份恢复完整性、旧格式与附件维护 | FAIL | 正常临时 DB 备份 included=true/count=1；带附件引用的备份移除 attachments manifest 段和侧车后仍校验 PASS、恢复成功但附件不存在。Windows 附件维护路径分隔符问题尚为静态 P2 线索。 |
| D1 Windows 桌面启动/窗口/桥/退出 | PARTIAL | 今日实际无头 `desktop.main` + SQLite + DPAPI 成品配置验证通过；没有新的 V3 GUI/EXE 验收，不能沿用旧 V2 候选的 GUI 证据。 |
| D2 可复现构建、安装/升级/卸载保留数据 | BLOCKED | 尚无一致 V3 版本号和新包；旧安装测试可解析旧候选或跳过，不能证明新构建。未生成 V3 哈希清单或发布资产。 |
| E Android/Capacitor 原生 | BLOCKED | 正式 mobile 仍为 TS 契约内核；本机无 Java/JDK、Android SDK、adb、模拟器/真机。Node 宿主契约 6 passed 与 tsc 通过不是原生 SQLite/SAF/Keystore 验收。 |
| E iOS/Linux/云同步/AI 写入 | NOT IN SCOPE | 本轮无相应交付，不宣称支持。 |
| F CI、许可证、发布说明 | PARTIAL | 常规 `Tests` 工作流对本次提交实际运行成功；Windows 构建验证工作流仍含旧包/路径假设，不能作为新 V3 候选自动证明。仓库根 LICENSE 仍缺，V3 候选说明/最终验收与哈希未完成。 |

## 5. 今日阻断项与优先级

最高优先且今日已处理的是 **R-01：桌面自定义数据目录的密钥存储跨配置泄漏**。其余是对发布有实质影响的确认问题，不因今天其他测试全绿而消失：

- **R-02（P1，未修）**：`app/v2/ai/adapters.py:593-599` 直接用上游 `usage` 构造 `AIChatUsage`；上游正常文本搭配错误类型的 `usage.prompt_tokens`（合成探针值等于临时 API Key sentinel）时，Pydantic `ValidationError` 含 `input_value`。普通非流式 `app/v2/ai/chat.py:433-441` 与普通流式 `:818-834` 的 `logger.exception` 捕获 traceback 含该 sentinel。探针响应体不含 key，但服务端日志含；工具路径已有不打 traceback 的处理，普通/流式遗漏。
- **R-03（P1，未修）**：`app/v2/ai/validation.py:43-50` 仅对字典/列表中的已知敏感字段脱敏。顶层 JSON 字符串、`text/plain` 原始对象或额外未知键 `openai_api_key` 的校验错误 `details.errors[*].input` 可回显合成秘密；常规字段对象/list 已被脱敏，这是输入形状边界而非全接口都泄漏。
- **R-04（P1，未修）**：`AppSettings`/`AppSettingsPatch` 的 `extra=allow` 与 DataPort 原样序列化，使 `PATCH /api/v2/settings` 接受任意 `api_key`（合成 sentinel）；响应/GET 回显且 SQLite `v2_settings.value_json` 落明文。当前设置入口不在 AI capability 授权中间件下；正常 UI 不发送该字段，但安全边界需要收紧。
- **R-05（P1，未修）**：`app/v2/dataport.py:198-223` 的 `update_note` 使用实例缓存比较 revision 后提交，不是带旧 revision 条件的 UPDATE/行锁。两个 Session 都载入 rev1，A 更新标题后 rev2，B 仍用旧 rev1 调用也“成功”，最终保留 B 的旧覆盖内容，A 编辑丢失。`update_conversation`（约 615-639）形状相同，但未独立复现，不冒称已证实。
- **R-06（P1，未修）**：`app/v2/backup.py:692-694` 将缺失 attachments 字段判为未包含，`:930-949` 只在 included=true 时交叉核对。实际临时 V2 DB 备份中删除 manifest attachments 和侧车后，校验仍 PASS，恢复到新目录得到数据库附件引用但无对应文件。需要区分真正无附件的旧库与不完整/被改的清单；不能靠删除既有兼容测试掩盖。
- **R-07（P2/待证）**：非 Windows keyring 删除异常/非零返回被吞，可能遗留孤立密钥；Windows DPAPI 默认后端未掩盖删除错误。Windows 附件维护路径分隔符不匹配仅静态确认候选，未执行实际删除。备份 `_unique_path` 同微秒竞争未复现。
- **发布/环境门**：V3 版本与可复现安装/升级链未完成；无真实干净 Windows V3 安装、无真实 Ollama 模型、无 Android 原生实机验证；本轮不宣称已经解决。

## 6. 今日修复与实际结果

**最小修复：选中配置拥有并固定自己的密钥目录。** `desktop/paths.py` 为 `AppPaths` 增加 `secrets_dir = root / "secrets"`；`desktop/main.py:prepare_environment` 在设定数据库和附件后，将进程的 `HEPHAESTUS_DATA_DIR`、`HEPHAESTUS_SECRET_DIR` 固定为本次解析的配置根与密钥目录，再启动本地服务。即使调用方继承默认/诱饵 `LOCALAPPDATA`、`HEPHAESTUS_DATA_DIR` 或 `HEPHAESTUS_SECRET_DIR`，`--data-dir` 的 DB、附件、密钥也不跨配置；默认根同样固定到解析后的目录。不改 Web 模式默认位置、不迁移/删除任何真实数据、不改加密算法或 API。

- **复现先行**：`-k prepare_environment` 修复前 4 failed、25 deselected；分别暴露缺失环境钉住及密钥后端实际使用模拟默认目录/继承目录。修复后同范围 4 passed、25 deselected，耗时 1.04s。
- **真实本地进程**：另起 `.venv` 无头 `python -m desktop.main --headless --data-dir <独立临时配置>`，携带诱饵 DATA/SECRET_DIR 和模拟 LOCALAPPDATA，Windows 文件 DPAPI 后端真实执行。通过实际本机 API 创建/更新/删除只含虚构 key 的配置供应商：创建 `has_key=true`，DPAPI 密文中不含虚构明文，重启后 `has_key=true`，删除后隔离的 `ai-secrets.json` 明文容器中的秘密映射为空；所有诱饵/默认目录不存在，临时配置的数据库在选中根下，两次优雅退出码均 0。
- **边界**：这个运行验证真实 Windows 文件 DPAPI、uvicorn/FastAPI 与临时 SQLite，但 Provider 仅作配置读写，没有调用第三方模型、没有使用真实 Key、没有启动新 GUI/EXE。它证明 R-01 配置隔离，不证明 R-02/03/04 的输出面安全。

## 7. 本轮修改文件

- 产品代码：`desktop/paths.py`（+5）、`desktop/main.py`（+4），仅配置路径与启动环境。
- 测试：`tests/test_desktop.py`（+101），新增 3 项并强化既有 `test_prepare_environment_sets_database_env`。
- 发布门/用户文档：`README.md`、`CHANGELOG.md`、`docs/ROADMAP.md`、`docs/SECURITY.md`、`docs/windows-desktop.md`、`docs/v3/README.md`、`docs/v3/delivery-plan.md`、新增 `docs/v3/release-readiness.md`。状态均保留未发布/有剩余阻断的警示。
- 本日报 `docs/v3/reports/2026-12-27-daily-development-report.md` 及合入后的状态回填单独随文档提交发布，不含临时探针脚本、数据库、日志、Key、令牌、真实笔记或附件。产品主修复共 11 个文件 +198/-3，见下文提交。

## 8. 新增测试及覆盖

1. `test_prepare_environment_isolates_api_key_store_for_explicit_data_dir`：显式临时配置下，真实 `default_secret_store()` 选择该根的 `secrets` 文件，而不是模拟 LOCALAPPDATA。
2. `test_prepare_environment_pins_credentials_to_cli_profile_over_inherited_overrides`：继承诱饵 DATA/SECRET_DIR 不改变选中配置的密钥路径/环境。
3. `test_prepare_environment_keeps_default_profile_and_secret_store_together`：默认配置（无 --data-dir）时 DB/附件/秘密目录仍在同一解析根。
4. 强化 `test_prepare_environment_sets_database_env`：清理继承变量后核对新固定的 DATA_DIR 与 SECRET_DIR；前三项隔离测试替换 DPAPI 加解密为纯测试前缀，不读写真实密钥，不用实际凭据。

## 9. 测试命令与实际结果

- 修复前 RED：`.venv\Scripts\python.exe -m pytest -q tests/test_desktop.py -k prepare_environment` → **4 failed, 25 deselected**；修复后 GREEN → **4 passed, 25 deselected in 1.04s**。
- 定向：环境变量 `HEPHAESTUS_DATABASE_URL=sqlite:///C:/Users/Bobby-Zhang/AppData/Local/Temp/heph-20261227-targeted-actual.db`，`.venv\Scripts\python.exe -m pytest -q tests/test_desktop.py tests/test_v2_ai_security.py tests/test_v2_ai.py` → **70 passed, 1 skipped, 2 warnings in 33.92s**。
- 隔离全量（无并行 GUI/installation）：`.venv\Scripts\python.exe -m pytest -q`，数据库指向 `C:/Users/Bobby-Zhang/AppData/Local/Temp/heph-20261227-full-actual.db` → **316 passed, 1 skipped, 2 warnings in 300.75s（退出码 0）**。跳过的是有 DPAPI 环境时不走的既有缺失 DPAPI 失败关闭条件测试；警告是既有 Starlette httpx/testclient 弃用提示（建议 httpx2）与 `app/v2/api.py` 重复 OpenAPI operation id `export_notes_api_v2_exports_notes_head`。未删除/跳过新测试。
- `.venv\Scripts\python.exe -m compileall -q app desktop tests` 退出码 0；bundled Node v24.22.3 `--check` 覆盖 `static/chat.js`、`dataport.js`、`note-search.js`、`script.js` 全部退出码 0；`node --test tests/frontend/{chat,dataport,note-search}.test.cjs` → **20 passed, 0 failed（约 230ms）**。
- `mobile` 目录下 bundled Node `--experimental-strip-types --experimental-sqlite --test tests/contract.test.ts` → **6 passed, 0 failed（约 249ms）**；bundled Node 运行本地 `typescript/bin/tsc --noEmit` 退出码 0。仅宿主契约，不是 Android。
- `git diff --check` 退出码 0；改动文件凭据样式扫描无真实秘密，探针代码不入仓；文档旧占位/临时标记扫描 0。实际 pytest 全量只读本地用户目录哈希前后相同；不把静态/单元/模拟说成真实模型或新安装包验收。

## 10. 实际本机运行验证

临时脚本（未入库）在隔离根下启动真实无头桌面入口，使用本次源码与既有 `.venv`。第一次尝试将 Provider kind 写成不合法/远端无效地址收到契约校验 422，未写 key；改用仅回环地址的 `ollama` 类型虚构 Provider 配置、虚构 Key A/B、无模型调用。实际 Windows DPAPI 加密、DPAPI 解密回传更新、重启读取和删除后的文件检查全部符合预期：`profile_isolated`、`dpapi_roundtrip`、`restart_readback`、`delete_cleanup`、`decoy_paths_absent`、`plaintext_absent`、`database_under_profile` 为真，优雅退出 `[0,0]`，`all_passed=true`。证据保存在本机临时目录 `heph-20261227-keys-2zhbwpmw` 的 `acceptance.json`（不连同可能含随机进程令牌的原日志上传）。

没有调用真实 Ollama/付费 Provider，没有下载模型或真实 Key；这不是原生 GUI 窗口或打包 EXE 验收。V3 的新安装包/升级链仍需后续日期真实构建和验收。

## 11. 真实用户数据库只读检查

仅用文件只读元数据/流式哈希检查 `C:/Users/Bobby-Zhang/AppData/Local/Hephaestus/hephaestus.db`，测试前后均：**16,384 字节，SHA256 `441F092F52E9C1D98A6363B75460C6243D41BDA49234D5A4AB0C0A946FD8C36C`，mtime `2026-12-22T22:20:53.4062325+08:00`（`2026-12-22T14:20:53.4062325Z`）**。未打开为可写、未迁移、恢复、覆盖、删除或清空该数据库/附件；全部写入探针用 TEMP 独立根和虚构记录。历史上外部基线不同，不是本轮读写导致，也不声称掌握其内容。

## 12. 提交 SHA

- **主修复提交 A：`be2399e9e72e8440814fa8008c79327eb17f8382`**，parent `bc0d5568fdd8ffed3eca59163c4fd485a96e9930`，tree `fd7fab069b45764d4eb9c07e4e7b33d1f80c846d`，subject `fix(desktop): isolate API key storage per data profile`；作者/提交者 Bobby Zhang <jionbobby@gmail.com>，实际时间 `2026-12-27T21:04:51+08:00`。它只含产品/测试/文档 11 文件。本地 SSH 签名 `git log --format=%G?` 为 `G`。GitHub API 的 `verification.verified=false, reason=unknown_key`（公钥未注册到账号），不冒称平台 Verified。
## 13. 推送与合入 main

- 普通 `GIT_TERMINAL_PROMPT=0 git push --porcelain origin HEAD:refs/heads/feat/v3-ai-tools-foundation` 实际失败：`Recv failure: Connection was reset`。未强制，也未把 API 传输说成普通 git push；改用已授权的 GitHub Git Data API，对本地每个新 blob 的原始字节做内容哈希核对、生成远端 tree/commit，要求远端返回 SHA 与本地 A 完全相同（含 parent、消息、时间、SSH 签名），再非强制更新功能分支引用。GitHub 记录为同一提交。
- 功能分支先触发 `Tests` 成功；确认 `main` 起点是基线且无冲突后，非强制 fast-forward `main` 到 A。随后 `main` 的工作流也实际成功（见下节）。本地 `HEAD`、`main`、远端跟踪功能与 main 均为 A，工作树干净。日报与合入后文档状态单独 docs-only 提交，不改产品 SHA、不绕过全量验证。

## 14. GitHub Actions

- 功能分支同 SHA `be2399…`：`Tests` run `52113074854`，event `push`，`completed/success`，完成 `2026-12-27T13:08:12Z`。链接：https://github.com/jionbobby-commits/Hephaestus/actions/runs/52113074854 。
- fast-forward `main` 后同 SHA：`Tests` run `52113275621`，event `push`，`completed/success`，完成 `2026-12-27T13:10:05Z`。链接：https://github.com/jionbobby-commits/Hephaestus/actions/runs/52113275621 。
- 这两次是常规测试工作流；没有将旧 Windows 构建/安装工作流的通过当作今日 V3 新包验收，也没有创建 Release 或发布包。

## 15. GitHub 今日贡献证据

- 以存储的 Git Credential Manager 会话只读查询 GraphQL，不打印/写入令牌。推送前实际查询 viewer `jionbobby-commits`、日期 `2026-12-27` 为 **0**；API 非强制 fast-forward `main` 后查询为 **1**，`restrictedContributionsCount=0`。这是当天日历实际增长，不是以提交数冒充贡献。
- `GET /commits/be2399…` 的 `author.login`、`committer.login` 均为 `jionbobby-commits`，提交作者名/邮箱/日期为真实本地配置；A 已在默认分支 `main` 且两次常规 CI 成功。GitHub 签名验证为 `verified=false / unknown_key`；本地 `G` 与平台 Verified 明确区分。后续纯文档提交可能触发新工作流但不增加真实产品贡献的承诺。

## 16. 仍未解决的问题与风险

R-02～R-06 的确认 P1 均不在今天提交的修复范围，当前不应发布或把就绪表改成 PASS；完整定位、危害、证据与下步见[发布就绪追踪](../release-readiness.md)。R-07 仍需实际复现/补测。V3 仍缺统一版本与新鲜 Windows 安装/升级/数据保留验证、SHA256/许可证/发布说明；本轮不改变任何旧 V2 资产。无真实 Ollama/付费模型验收，无 Android/iOS/Linux 原生验收、无同步/AI 写入，均为明确边界。今日真实本地探针只测试密钥配置隔离，不是完整安全性或第三方模型可用性认证。

## 17. 明天（2026-12-28）最重要任务与结论

**可以进入 12-28 的定向安全修复阶段，但还不能进入发布阶段。** 第一优先级按已复现 P1 处理 R-02/R-03/R-04：上游 usage 结构安全解析与普通/流式日志不泄凭据；422 对非常规输入形状仍按白名单脱敏/不回显输入；限制设置只接受已知非秘密字段并回归确认任意秘密键不入响应、不进 SQLite。每项先写会失败的合成探针/断言、再最小修复并重跑 AI/安全/设置定向与完整回归，保留 12-24～12-27 的协议、取消、CAS 与配置隔离修复。随后尽快安排 R-05 的真实持久化条件更新 CAS、R-06 区分旧库与不完整备份并拒绝 dangling 恢复，确认安全/数据硬门通过后才统一版本、重建安装包并验收；若不能在截止日前满足，宁可延期，不带已知严重缺陷发布 V3。
