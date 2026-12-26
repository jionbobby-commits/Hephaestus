# Hephaestus 2026-12-26 日报：AI 会话生命周期并发栅栏

> 范围：V3 开发中的只读 AI 聊天可靠性。验证分为静态/代码检查、确定性自动化、模拟传输、实际本机无头运行时（隔离数据库、模拟 Provider）；没有把模拟证据写成真实模型、原生 GUI 或 Android 验收。V3 未发布，真实用户数据库未写入。

## 1. 今日目标

在 12-25 已修复“停止后迟到上游失败覆盖终态”的基础上，继续只读审计会话生命周期：重复停止、停止与正常完成竞争、状态转换与停止竞争、迟到结果、断流、并发请求以及中断后读取历史是否一致。先以最小确定性测试确认问题，再在现有 owner/服务结构内作必要修复，保留只读三工具、默认空授权、同步/SSE、昨天取消优先逻辑和已有发布物。

今天实现了 V3 生命周期可靠性加固：AI assistant 生成状态由 SQLAlchemy DataPort 的条件更新栅栏保护，停止与在途 worker 只能有一个持久化终态胜出。没有增加功能范围、前端改动、schema 迁移或发布。

## 2. 基线与 Git 起点

- 工作目录：D:/Users/Bobby-Zhang/Documents/Hephaestus。
- 起始分支：feat/v3-ai-tools-foundation；起始 HEAD = origin/feat/v3-ai-tools-foundation = main = origin/main = ef3de88a252fa41f3bbc378d81eb3d03b1fc07bd，工作树干净。
- 远端实际引用经 GitHub Git Refs API 只读确认：feature 与 main 均从 ef3de88 开始。
- 今天实现主提交（见第 11 节）父提交就是 ef3de88；没有重写历史、强推、重置或清理。
- 昨天修复、只读工具协议、授权 UI 与现有测试作为基线保留；没有重新做或回退 Codex/前序功能。

## 3. 审计范围、已有保护与确认的风险

只读审计 app/v2/ai/chat.py 的停止、同步/SSE 普通聊天、工具循环、消息更新、取消登记与外层流清理，以及 app/v2/dataport.py 的消息 owner 更新。检查了现有取消优先测试、跨实例停止、迟到的超时/普通异常、客户端断开、工具等待取消和对话忙碌保护，并对照 12-23 至 12-25 报告与工具治理设计。

已有保护包括：每回合取消事件、对话级忙碌保护、取消时错误优先让位于停止、保留普通聊天正常停止已有部分文本、工具停止后正文为空、迟到失败不泄出上游正文。尚未覆盖的关键边界是：内存 event 检查与持久化写入不是同一个原子决定；完成写入可能已经被调度但在 stop 之后才提交；stop 也可能在 worker 登记事件之前观察到活动消息。它们是竞态窗口，不因已有取消测试而自动消失。

先新增 tests/test_v2_ai_lifecycle.py 中的 8 个确定性场景（普通/工具 × 同步/SSE，完成写入先被调度或 streaming 转换先被调度，再并发 stop）。修复前实际执行：8 failed、1 warning，全部持久化状态为 complete 而非 stopped。该 RED 结果证明现有行为缺陷，不是仅凭代码形状猜测。后续幂等、终态稳定、真实文件并发与恢复栅栏作为边界回归补充；不把每个新增覆盖都夸大成独立产品缺陷。

## 4. 实际缺陷与复现证据

- 缺陷 A（完成覆盖停止）：worker 通过旧的无条件 update_message 写 complete；即使 stop 已先写 stopped 并设置 event，worker 在暂停点恢复后仍可把 complete 提交到最后，导致取消信号与持久化终态矛盾。普通同步或工具、普通 SSE 或工具 SSE 都受影响，因为终态写入没有预期状态条件。
- 缺陷 B（停止早于 worker 可观察事件）：在 streaming 状态转换处暂停 worker 后调用 stop，worker 再恢复时仍会调用 Provider 并最终写 complete；提前发出的停止没有阻止之后开始的生成写入。
- 复现：FakeTransport 不建立真实网络，独立内存 SQLite；在 owner 写入处按线程与目标状态暂停，真实 ChatService.stop 从另一线程执行，然后释放 worker。期望 stopped、error_code=null；旧代码得到 complete。
- 最小修复并非持有某个内存锁跨越数据库调用（那会改变线性化并可能阻塞 stop），而是把状态转换放进 SQLite owner 的条件 UPDATE，在持久化层决定唯一胜者；失败的一方读取已提交事实。并发的 stop 也由同一 CAS 决定一个赢家。

## 5. 修改的文件

实现主提交 fca4694 包含 12 个文件，+771/-170：

- 生产：app/v2/ai/chat.py（会话生命周期状态与取消登记重构）；app/v2/dataport.py（owner 条件更新方法）。
- 新增测试：tests/test_v2_ai_lifecycle.py（414 行，15 项测试）。
- 文档：README.md、CHANGELOG.md、docs/ROADMAP.md、docs/v3/README.md、docs/v3/tool-governance.md、docs/v3/ai-agent-security.md、docs/v3/architecture-audit.md、docs/v3/delivery-plan.md、docs/v3/platform-roadmap.md。
- 本日报：docs/v3/reports/2026-12-26-daily-development-report.md，为后续独立文档提交，不计入实现主提交 12 文件统计。

未改前端 static/、正式 mobile/、模型、迁移、数据库 schema、desktop 打包入口、requirements、V2.0.0 或 v2.0.2-rc.1 的 Release 资产。未添加数据库、密钥、临时脚本、截图副本或用户数据到提交。

## 6. 实现与设计

- SqlAlchemyDataPort.update_message_if_status(message_id, *, expected_statuses, content/status/error_code) 在同一个 owner SQL UPDATE 中匹配 id 与 status IN (...)；仅在命中时写 revision+1、updated_at 与指定字段。SQLite rowcount=1 时提交；否则回滚、expire 会话并返回 None。旧 update_message 保留给非生成路径，不把 reset/recover 错当聊天竞态修掉。
- ChatService.stop 仅尝试停止 pending/streaming：先条件 UPDATE 到 stopped 并清空 error_code；只有这个 CAS 的赢家查找并设置该回合事件。失败时读取实际消息并返回 stopped=false；重复停止、已 complete 或已 stopped 不改正文、revision 或时间。并发请求因而不会各自宣称停止成功。
- _Turn 拥有预先创建的取消事件，服务在 _begin_send / _begin_regenerate 解析出 Provider 后即登记回合；如果有旧活跃事件冲突则拒绝，不取代别人的所有权。事件清理/释放按对象身份，只在最后一个作用域结束时移除；避免先前 stop 与生成开始之间的未登记窗口，也避免一个调用误删另一个同名回合的登记。
- 活跃 writer 的 streaming、流式部分正文、完成、错误、取消终态均经 _write_active 调用 DataPort 条件更新，预期状态只包括 pending/streaming。旧普通与非工具代码的自然取消/异常分支统一走同一栅栏，不再以多条无条件写路径分别维护。
- CAS 失败抛出内部 _LifecycleLost，携带重读后的消息。同步调用返回实际终态回复，不覆盖；SSE 不再产生失权后的 delta/进度/错误，仅按已持久化终态输出匹配的 stopped 或安全 error 终态，避免“数据库已停止但界面继续出字”。迟到上游内容、异常详情不会成为正文或写入理由。
- 用户成功停止的普通聊天保留此前已 CAS 持久化的部分文本；工具消息按既定行为清正文。若消息已被别的路径恢复/标记错误，条件更新失败并遵循实际记录，不复活旧内容。取消是协作式的，本修复保证已返回的 Provider 结果没有终态写权限，不宣称强杀在途网络请求。
- 此 CAS 仅服务 AI assistant 生命周期；没有把 notes revision 检查、同步、审批/撤销或全部表写入宣称为原子。没有新增写工具、附件读取、持久授权、审计或 API 权限。

## 7. 新增测试

新增 tests/test_v2_ai_lifecycle.py，文件自包含、虚构 Provider/笔记状态，没有 socket 与真实用户数据。15 项：

1. 8 项最小竞态参数测试：普通/只读工具 × 同步/SSE；完成写入先被调度、或 streaming 转换先被调度，随后 stop。验证停止胜出后的 persisted status/error_code/content 与返回/SSE 终态；修复前初始这 8 项全部失败。
2. 1 项重复停止幂等：worker 被阻塞时第一次 stopped=true；第二、第三次以及终态后停止均 stopped=false；快照 revision、正文、error_code 不变，worker 恢复后终态仍一致，无控制台/遗留活跃标记。
3. 4 项已完成回合保护：普通/工具 × 同步/SSE 完成生成后重复 stop（包括显式 assistant id）不改变已提交回复、revision、状态或错误码。
4. 1 项真实文件 SQLite 并发：独立连接/两个服务实例，预置真实在途 streaming 消息，6 线程 Barrier 同时 stop；恰好一个 stopped=true，最终仅 revision+1、正文与 error_code 完好；全部返回消息 revision 一致，无线程异常。
5. 1 项恢复栅栏：旧 stale streaming 被恢复为 error/generation_interrupted 后，迟到 worker 使用 expect active 的 write 返回 None，原恢复状态和正文不被覆盖。

测试还保留并运行既有取消优先、迟到失败、客户端断开、工具等待取消、普通聊天/工具/SSE、真实文件跨实例停止与安全回归。

## 8. 命令与实际测试结果

所有 Python 回归显式将 HEPHAESTUS_DATABASE_URL 指向系统临时目录的隔离 SQLite，未用真实用户库跑测试。下列结果是本轮实际完成执行；模型/Android 的真实外部验收不在其中。

| 检查 | 实际结果 |
| --- | --- |
| RED：.venv/Scripts/python.exe -m pytest -q tests/test_v2_ai_lifecycle.py，修复前 | 8 failed、1 warning，1.41s；均为持久化 status 实际 complete、期望 stopped |
| 生命周期单套件，修复后 | 15 passed、1 warning，1.28s |
| AI 定向：tests/test_v2_ai.py、test_v2_ai_chat.py、test_v2_ai_security.py、test_v2_ai_tools.py、test_v2_ai_tool_calling.py、test_v2_ai_lifecycle.py | 172 passed、1 skipped、2 warnings，11.62s，退出 0 |
| 完整串行：.venv/Scripts/python.exe -m pytest -q，隔离 TEMP 数据库，未并发运行 GUI/安装器 | 313 passed、1 skipped、2 warnings，271.07s，退出 0 |
| Python 编译 | .venv/Scripts/python.exe -m compileall -q app desktop tests，退出 0 |
| 前端语法 | 捆绑 Node v24.22.3 --check static/chat.js、dataport.js、note-search.js、script.js，全部退出 0；今天未改前端 |
| 前端单元 | Node --test tests/frontend/chat.test.cjs、dataport.test.cjs、note-search.test.cjs：20 passed、0 failed |
| 移动宿主基线 | mobile 现有 Node 契约 6 passed、0 failed；捆绑 Node 运行 mobile/node_modules/typescript/bin/tsc --noEmit -p tsconfig.json，退出 0；仅宿主，不是 Android 原生 |
| Git 与秘密检查 | git diff --check 退出 0；扫描本轮变更 12 个实现/文档/测试文件 3,487 行，仅 1 个明确测试假值命中密钥形状（tests/test_v2_ai_lifecycle.py:26 的 synthetic-only FAKE_KEY，注明 never-used）；无真实凭据、私钥、cookie 或用户数据库。日报另以最终回填扫描为准 |

保留的两个 warning 是既有风险提示：FastAPI/Starlette TestClient 关于 httpx 已弃用并建议 httpx2；OpenAPI 中 export_notes_api_v2_exports_notes_get 重复 operation id。它们未导致通过结果失败，也未在本次范围外顺手改依赖/接口。1 个 skip 是既有条件性 DPAPI 不可用测试，当前 Windows DPAPI 可用。完整回归是隔离后端测试，不代表真实桌面 GUI 或真实模型验收。

## 9. 实际本机运行时验证

临时 harness（不入库）通过 .venv/Scripts/python.exe -m desktop.main --headless --data-dir 指向全新 TEMP 数据目录，实际启动 FastAPI/uvicorn、隔离 SQLite 与 DPAPI 临时密钥；另一个仅回环的 ThreadingHTTPServer 是明确标注“联调本地模拟端点（非真实模型）”的确定性 OpenAI-compatible 协议模拟器。生成临时 Capability 随机令牌只在进程内使用，假 API Key 只在临时 DPAPI；证据 JSON 不记录令牌/密钥。没有真实笔记、模型下载、Ollama 或付费 API。

证据：C:/Users/Bobby-Zhang/AppData/Local/Temp/heph-20261226-lifecycle-wire-869cad2f/live-lifecycle-evidence.json（临时运行产物，不提交）。

| 实际场景 | 并发 stop 与最终证据 |
| --- | --- |
| 只读工具同步，显式 list_tags | 两次真实后端→模拟 HTTP 请求：第一次工具定义/工具调用，第二次带工具结果后 Provider 阻塞。4 线程并发 stop HTTP 200 中恰好 1 个 stopped=true、3 个 false；重复 stop=false。最终 status=stopped、error_code=null、content 空、revision=3；Worker 被释放后返回的迟到成功标记未进入发送响应、历史、SQLite 或日志 |
| 普通同步，未授予工具 | Provider SSE 先输出部分文本“部分文字：”，真实后端已 CAS 持久化部分正文后，4 线程并发 stop 仍恰好一个胜者；最终 stopped、error_code=null、content 保留部分文本、revision=4。发送响应中的 assistant 与持久化一致，迟到标记不覆盖 |
| 普通 SSE，未授予工具 | 向真实后端发送带 Capability 的流式请求；同样在持久化部分文本后 4 并发 stop。SSE 事件序列 start、delta、stopped，无 error；最终 stopped、error_code=null、保留部分文本、revision=4；迟到成功内容不再发 delta 或写入 |

后端健康与停止：启动/health 正常，SQLite PRAGMA quick_check 为 ok，三组 assistant 原始行均为 stopped、error_code NULL；后端标准输入 stop 后退出码 0，日志包含“正在停止本地服务”，模拟 HTTP server handler_errors 为空。此证据证明真实本机后端进程、隔离 SQLite/DPAPI 与本地协议模拟器联合工作；它不证明第三方模型能力、原生 GUI 取消体验或 Android。今天未改前端，也未重新构建/发行 EXE 或安装包。

## 10. 真实用户数据库只读检查

只读对象：C:/Users/Bobby-Zhang/AppData/Local/Hephaestus/hephaestus.db。本轮开始与在提交、远端核对后再次读取一致：

- 大小 16,384 字节；最后写入时间 2026-12-22T14:20:53.4062325Z。
- SHA256：441F092F52E9C1D98A6363B75460C6243D41BDA49234D5A4AB0C0A946FD8C36C。
- 没有对真实库执行迁移、恢复、备份覆盖、清理、删除、写入或测试；所有测试/运行时证据使用新的 TEMP 目录与虚构数据/假 Provider。未动真实附件。
- 该哈希与 12-24/12-25 交付记录一致；更早记录中曾出现不同基线，已如实保留历史，不归因于本轮。

## 11. 提交与签名

- 实现主提交：fca46943dca08bbf59c0fa71618499e8063a10bf，短 SHA fca4694，提交信息 “fix(ai): fence assistant lifecycle writes across concurrent stops”。
- 作者/提交者：Bobby Zhang <jionbobby@gmail.com>；author date 与 committer date 均为真实执行时间 2026-12-26T21:27:14+08:00（不是回填/伪造贡献时间）。父提交 ef3de88a252fa41f3bbc378d81eb3d03b1fc07bd。
- 12 文件，+771/-170：2 个生产文件、1 个新测试文件、9 个更新文档；不含二进制、密钥、用户数据或临时产物。
- Git 本地签名验证 %G? = G（Good）；仓库配置使用专门 SSH 私钥签名，不把私钥提交。GitHub API verification.verified=false、reason=unknown_key，因为该公钥未注册到 GitHub；本地签名 Good 不等于 GitHub 已验证。API 的 author.login 与 committer.login 均为 jionbobby-commits。OAuth 缺 user:email 权限，未独立读取 GitHub 已验证邮箱列表，因此不把提交邮箱本身写成已由 GitHub 验证。

## 12. 推送、默认分支与最终代码状态

- 先正常执行 git push --porcelain origin HEAD:refs/heads/feat/v3-ai-tools-foundation，退出 0：ef3de88..fca4694，update refs/heads/feat/v3-ai-tools-foundation；这是普通 Git HTTPS 推送，不是 API 伪称。
- 在提交已实际推送、父提交精确匹配且完整回归通过后，正常执行 git push --porcelain origin HEAD:refs/heads/main，退出 0：ef3de88..fca4694，update refs/heads/main。是快进而非 force push/历史重写，不含未完成功能开关风险、权限扩大、schema 或发布变化。
- 推送后 GitHub API 再次读取两个远端 ref 均为 fca46943dca08bbf59c0fa71618499e8063a10bf；本地 main、origin/main、feature、origin/feature 同步到该 SHA（本报告后续文档提交另行按实际记录）。
- 实现已进入默认分支 main，仍是 V3 未发布源码开发；“进入 main”不等于完成 V3 或完成真实 Provider/Android 验收。未合并 PR（本轮不需要 PR）、未新发 Release/tag、未重写既有 V2 资产。

## 13. GitHub Actions

主提交实际推送触发两个 Tests 工作流，按 GitHub Actions API 在当天轮询到终态：

- run 51954269669：head_sha=fca4694，event=push（feature 分支），completed / conclusion=success，创建于 2026-12-26T13:26:55Z。链接：https://github.com/jionbobby-commits/Hephaestus/actions/runs/51954269669
- run 51954327632：head_sha=fca4694，event=push（main），completed / conclusion=success，创建于 2026-12-26T13:27:26Z。链接：https://github.com/jionbobby-commits/Hephaestus/actions/runs/51954327632

这两条是 GitHub CI 的实际结论，不代替第 8 节本机隔离详细回归。后续仅为日报/回填的文档提交会触发新的流水线，最终交付按 GitHub 实际查询汇报，不把主提交的绿色写成其之后所有提交自动绿色。

## 14. 今日 GitHub 贡献证据（快照）

- GitHub GraphQL 以已认证账号 jionbobby-commits 查询 2026-12-26T00:00:00+08:00 至当日结束的 contributionsCollection：实现提交推送之前 contributionCalendar 当日 contributionCount=0、totalContributions=0、restrictedContributionsCount=0。
- 正常推送主提交到 feature 并快进 main、GitHub API 确认 commit author.login=committer.login=jionbobby-commits 后，再次查询同一范围：当日 contributionCount=1、totalContributions=1、restrictedContributionsCount=0。该增长是当日实际贡献账户关联与默认分支纳入的观察证据，不是本地伪造 author 或空提交。
- 签名边界：本地 Good；GitHub verified=false / unknown_key，未冒充 verified=true。邮箱关联 API 权限不足，不声称已完成邮箱验证查询；贡献计数由 GitHub 自己的时间/账户/分支规则计算，并可能延迟或刷新。
- 此数为实现主提交 fca4694 后的快照。本报告及后续文档回填是独立提交，可能使最终贡献计数继续增长；最终值与主提交证据以交付时再次查询为准，不用预期代替实际。

## 15. 仍然存在的缺口与风险

- 真实 Ollama 不可用：本机 Get-Command ollama 无命令、127.0.0.1:11434 未监听；未下载模型、未用真实 API key 或付费模型。今天只是协议级 fake transport 与本机模拟 HTTP 后端验收，不是模型工具能力/长时生成/真实取消行为验收。
- Android 原生仍未验证：没有新增 Java/JDK、Android SDK、Gradle/ADB、模拟器/真机或 Capacitor 构建；现有 mobile 只有宿主 TS 契约与 tsc 证据。没有 APK、原生 SQLite 事务/文件、Keystore 或真机结果。
- 取消是协作式：在途网络调用/阻塞模拟 worker 可能直到返回才退出，本修复保证返回后不能改终态、不再发 delta/错误；不保证第三方库立即中止 socket。若需要释放资源或后台超时取消，继续在 provider 传输层实现并测试。
- CAS 仅覆盖 AI assistant 生成生命周期与 stop 写入。notes 的通用 revision 原子性、同步/outbox、写工具持久批准/审计/撤销仍未实现；未运行长时间压力/断电/多进程模糊测试，仅覆盖指定 8 项竞态、重复/终态、6 线程文件 DB 并发与恢复栅栏。
- 保留两个既有测试 warning；今天不扩大范围修依赖或 OpenAPI 重名。GitHub 公钥未登记造成 signature API unverified，贡献计数可能延迟；如需 verified 展示要在账户添加签名公钥，不生成或上传新凭据绕过。

## 16. 下一步

优先继续保持只读、默认空授权与失败可见。下一阶段建议在用户明确允许且有可用本地模型的前提下，用独立数据库/虚构笔记对真实 Ollama 或显式同意的小探针做工具定义、调用、参数/回传、取消与错误验收；现有本地模拟证据不能替代。若继续纯本地可靠性，可补 SSE 客户端断开与 stop 同时到达、重新生成/幂等发送全组合的运行时覆盖，以及传输层协作式中止指标。Android 需先补真实 JDK/SDK/模拟器或设备环境；V3 写入/持久治理/同步尚未实现，不在本轮顺手开放或发布。
