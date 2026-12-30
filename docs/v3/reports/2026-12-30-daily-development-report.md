# Hephaestus V3.0 RC 验收与 2026-12-30 开发日报

## 1. 今日目标与结论

目标：在不降低发布标准、不碰真实用户数据的前提下，完成 V3.0 发布候选门禁审计，修复必要缺陷，冻结/构建隔离 Windows 候选，并用实际安装候选验证桌面、AI 模拟链路、附件与数据恢复、V2→V3 升级。

**结论：本机候选 `3.0.0-rc.1` 已构建并完成本机安装验收；正式发布建议为 B — BLOCKED。** 真实 Ollama/第三方模型、干净 Windows VM、签名与正式发布材料仍未满足，不创建 V3 tag/Release、不上传 V3 资产。本轮实际发现并关闭三项候选问题：会话更新并发覆盖、`system` 主题首次点击无视觉变化、SSE 尚未开始时的快速停止无效。另新增附件路径边界回归，未发现需修改的生产接口缺陷。候选首次远端 Linux CI 发现新增测试自身的平台假设（不是生产失败），以独立测试补提交修正并重跑通过，详见 §3.6、§5 和 §11。

范围口径：本文区分静态/自动化、**实际安装的打包候选+真实本地窗口/后端/SQLite**、以及真实第三方模型；本机聊天验收使用明确标记“非真实模型”的确定性 HTTP 模拟端点。

## 2. 开发前基线与审计入口

- 仓库：`D:/Users/Bobby-Zhang/Documents/Hephaestus`，远端 `https://github.com/jionbobby-commits/Hephaestus.git`。
- 起始 `main` 与 `origin/main` 均为 `ddfe0e520d562824679ba3f56ca0c46dbac6dbeb`，工作区干净；新建并只在 `feat/v3-release-rc-20261230` 开发，不改历史、不 force push。
- 读取 [发布门矩阵](../release-readiness.md)、[12-29 日报](2026-12-29-daily-development-report.md)、[V3 基线](../README.md)、README/CHANGELOG/ROADMAP、版本元数据、PyInstaller/Inno 配置；审计 R-02 至 R-06 的既有证据，不把昨日报告当作今日候选已通过。
- GitHub 读取远端分支/Releases：`main` 起点一致；既有 Releases `v2.0.2-rc.1`（id 489781221，5 资产）、`v2.0.0`（462240213，4 资产）、`v1.3.0`（454393314，4 资产）均保留原 digest/大小，无 V3 Release。

## 3. 模块审计与根因

### 3.1 R-07：两个会话更新都成功并静默覆盖

- 原实现：`SqlAlchemyDataPort.update_conversation` 先读 ORM、比较传入 revision，再修改并 `commit()`；检查与写入不是同一原子条件。`update_conversation` 是公开 DataPort 能力，不仅是被测试的孤立函数。
- 复现：新增 `tests/test_v3_conversation_cas.py`，以独立文件 SQLite、两个独立 Session/连接和屏障同时读同 revision、更新不同标题。基线初跑 **4 failed / 3 passed**：其中并发双方都返回成功且 revision 都为 2，最终只留下后写标题；另一项注入提交异常后，Session 中仍保留未回滚的标题/Provider/prompt/时间，而数据库原始快照未变。另 2 项是探针最初对旧错误文本/API 信封的假设有误，修正探针后才计为产品证据；未放松最终断言。
- 修复：owner `update_conversation` 的首个 DB 操作改为含 id（及可选 expected revision）的单条条件 `UPDATE ... revision = revision + 1`，同句只改实际提供字段；`system_prompt` 用 SQLite JSON 有效性与 `json_set/json_remove` 表达式保留 `extra_json` 其他键；不需要先 SELECT。rowcount 非 1 时回滚并重新读取：不存在为 `NotFoundError→404`，旧版本为 `ConflictError→409`（明确提示当前 revision），不产生仍留有 dirty 状态的 Session；其他数据库异常也回滚/重建状态后再抛出。成功提交后过期缓存并重新读取。
- 结果：新套件最终 **7 passed**；两个独立连接并发仅一个成功、旧正文/时间/revision 不被覆盖；提交失败无脏写；无 revision 的兼容调用、清理/恢复 system_prompt 保留其他键、HTTP 409/404/422、消息状态 CAS 均通过。今日最终全量包含此套件与 40 项 R-07/附件新回归（提交前复验 `40 passed, 1 warning, 3.70s`）。

### 3.2 附件路径安全：覆盖边界但未发现生产修复点

- 审计 `attachment_store.py`、`attachments.py`、`attachment_maintenance.py`：规范存储名、resolve containment、已验证读取、引用计数删除、扫描排除链接等属于生产路径。
- 新增 `tests/test_v3_attachment_paths.py` 33 项：混合斜杠/反斜杠、大小写归一、24 类畸形名称（穿越、绝对/盘符/UNC、控制字符/NUL、ADS、尾点/空格、保留名等）；真实 Windows junction 多种拼写；生产 `prepare_attachment_content`/`delete_attachment` 对越界拒绝并保留外部文件；扫描区分 junction_not_allowed/file_missing/normal；正常附件读写删仍可用。全部通过，**未改附件生产代码**。仅声明已覆盖 Windows 路径边界；未将此扩展成其他平台或所有 TOCTOU 的保证。

### 3.3 候选实跑发现：`system` 主题首击不可见

- 实际安装候选的 V3 设置默认值是 `system`，前端数据层原样传给旧 UI；旧 `applyTheme` 只认 `dark/light`，`[data-theme=dark]` 才命中暗色。因此系统偏好暗时 `data-theme=dark` 视觉为暗，但状态是 `system`；首次点击把状态设为 `dark`，画面/图标不变，随后 Store 才缓存为显式 dark。不是探针点击失败，点击处理器没有抛错。
- 最小修复：新增 `static/theme.js` 纯函数 `resolveTheme(theme, prefersDark)` / `nextTheme(theme, prefersDark)`；浏览器仍由既有脚本加载顺序初始化，首次点击从当前有效外观切到相反显式值，之后显式深浅交替；不改整体主题设计。`tests/frontend/theme.test.cjs` 3 项和脚本接线检查通过。最终 GUI 元数据由 `system/dark 呈现` 切到显式 `light` 并持久化，截图可见真实浅色界面。

### 3.4 候选实跑发现：SSE 开始前快速停止无效

- 实际安装候选聊天中，发送后立即点停止，前端写入的仍是乐观 `local-assistant-<uuid>`；当时 SSE `start` 尚未到，`stopGeneration` 直接用该本地 ID 调后端，后端返回 `404/not_found`，真实生成未被取消并最终保存为 `complete`、含迟到正文。原有后端停止/CAS 回归不等于此端到端窗口可用。
- 最小修复只在 `static/chat.js`：`stopTargetId(message)` 排除非 assistant、乐观或 local ID，只接受已识别的服务器消息 ID；`requestStopWhenReady` 在有界重试窗口（默认 100 次×50ms，可注入）内仍按用户意图发送 `stopAIGeneration(conversationId, 无本地 ID)`，`stopped=true` 或流结束就返回；若从未生效则界面显示可重试提示，不谎称停止。`stopGeneration` 保留请求去重、同一 port/conversation 保护与 `正在停止…`。未改后端权限/状态机。
- `tests/frontend/chat.test.cjs` 新增 5 项：忽略 local/optimistic/无 ID、先 `{}` 后真实 ID、已知 ID 只发一次、流已结束不再发/异常传播、有界重试 false。最终 GUI 实际点击停止后约 600ms SSE/界面为 `stopped`、空正文、发送恢复/停止隐藏，数据库重启后最后 assistant 状态 `stopped` 且无迟到正文；过程轨迹仍非持久化。

### 3.5 其他门禁

- R-02/R-03/R-04 既有合成哨兵、权限默认关闭/只读授予、R-05/R-06 均纳入最终全量；本轮未发现需要扩大修改范围的新问题。未改 schema、迁移、AI 写入或 Provider 权限。
- 版本元数据从 V2 候选更新到 `3.0.0-rc.1`，EXE 数值 `3.0.0.1`；`app.release` 的既有公开下载清单保持历史，不伪称 V3 已发布。

### 3.6 Linux CI 首轮失败：新增测试的 Windows-only 假设

- 首轮 feature Actions `Tests` [run 52783198019](https://github.com/jionbobby-commits/Hephaestus/actions/runs/52783198019) 对应代码提交 A，在 Python 3.12.16 Linux 上真实结果 **5 failed / 413 passed / 9 skipped**；不能因 Windows 426 passed 就称远端全绿。逐项读任务 163377136454 日志：1 项把 POSIX 路径当 Windows 大小写不敏感文件系统；3 项无条件导入 Windows `_winapi.CreateJunction` 来测试 junction；1 项 HTTP 夹具只覆盖 DB，却让不涉及 Provider 密钥的路由构造 `ChatService` 时初始化宿主系统密钥存储，Linux runner 无可用 keyring/secret-tool。
- 修正仅改两个新增测试文件，没有修改生产、schema、候选二进制或降低 Windows 覆盖：混合分隔符归一在两种平台都断言，大小写别名只对 Windows 断言同一文件，POSIX 明确断言不会错误指向另存拼写，同时用实际大小写路径正常读取/删除附件；3 个 Windows junction 用例在非 win32 由 `skipif` 标记，Windows 仍全部执行；HTTP CAS 夹具注入内存 SecretStore 并清理覆盖，仍执行真实 FastAPI/路由/SQLite 409/404/204/CAS。独立签名提交 C1 `eeebadaac9ee7abb5f9a738f3da787fd8a8621e6` 父为 B，时间 `2026-12-30T23:52:19+08:00`，普通 push 成功。
- 复验：本机定向 `40 passed, 1 warning in 3.41s`；本机最终串行全量 **426 passed, 1 skipped, 2 warnings in 313.64s**。修正后 feature Actions [run 52785272143](https://github.com/jionbobby-commits/Hephaestus/actions/runs/52785272143) **success**，远端日志 **415 passed / 12 skipped / 2 warnings in 61.49s**；Linux 相对 Windows 多出的 11 项 skip 含本轮 3 个 Windows-only junction，不能当作 Linux 执行了该 3 项。首轮失败保留可审计，没有通过删测、跳测制造 Windows 通过结果。
- 生产代码自 A 起未因 CI 再改；C1 只纠正测试平台假设。候选重建/实际安装验收在 A 的冻结生产源码上完成；提交后的全量复验包含同一生产源码及最终测试。

## 4. 修改文件

- 生产/版本：`VERSION`、`app/version.py`、`app/v2/dataport.py`、`desktop/__init__.py`、`desktop/main.py`、`build/Hephaestus.spec`、`build/version_info.txt`、`installer/Hephaestus.iss`、`static/chat.js`、`static/script.js`、`static/index.html`，新增 `static/theme.js`。
- 测试：`tests/frontend/chat.test.cjs`、新增 `tests/frontend/theme.test.cjs`、`tests/test_desktop.py`、`tests/test_release_metadata.py`、新增 `tests/test_v3_conversation_cas.py` 与 `tests/test_v3_attachment_paths.py`。共 18 个代码/测试/版本路径。
- C1 仅再改 `tests/test_v3_attachment_paths.py` 与 `tests/test_v3_conversation_cas.py` 的跨平台断言/夹具；不改上述生产路径。文档回填仅改本日报与发布门矩阵。
- 文档：更新 [发布就绪矩阵](../release-readiness.md)、README、CHANGELOG、ROADMAP、V3 README，新增本文与 [最终隔离候选截图](../assets/2026-12-30-rc1-tool-ui-light.png)。截图是 TEMP 虚构数据、实际安装候选、浅色切换后界面，明确显示“验收模拟端点（非真实模型）”，SHA256 `a30b7b7361f8c651a83de2817838d40fe01f3b775a4e470f3a6e623330ab4d9c`。
- 真实用户库、真实附件、既有 V2 Release 资产、正式 `mobile/` 未修改。`dist/` 被忽略，二进制不提交。

## 5. 自动化测试与静态检查（实际执行）

- 最终代码重建后、CI 夹具修正前串行全量：隔离 `final-full-pytest.db`，候选相关环境指最终 onedir/installer，**426 passed, 1 skipped, 2 warnings in 318.76s**。修正后最终一次串行全量：隔离 `final-ci-fix-full.db`，**426 passed, 1 skipped, 2 warnings in 313.64s，exit 0**。两次均未并发运行 GUI。
- 既有 skip：`test_file_secret_store_fails_closed_without_dpapi` 条件用例（Windows DPAPI 可用时跳过）。既有 warnings：Starlette TestClient 的 httpx 弃用提示（建议 httpx2）、`app/v2/api.py` `export_notes` 的重复 OpenAPI operation id（本轮最终运行显示 head 变体，先前显示 get，属同一个既有重复 ID）。未删测/跳测制造通过。
- 今日新增：后端 40 项（R-07 7、附件路径 33；Windows 全执行，Linux 3 个 junction 明示平台跳过、37 执行）；前端 +8（主题 3、快速停止 5）。R-07/附件在版本更新前关联定向曾实测 `272 passed, 1 skipped, 1 warning in 28.77s`；清理测试文件尾空行后及 CI 夹具修正后各复验新 40 项通过，最终串行全量覆盖最终测试。
- `compileall -q app desktop tests` exit 0；bundled Node v24.22.3 `--check` 检查 `static/chat.js`、`dataport.js`、`note-search.js`、`script.js` 以及本轮 `theme.js` 接线均通过；前端 Node 单测最终 **28 passed / 0 failed**（chat、dataport、note-search、theme）。
- 正式 `mobile/` 未改，只重跑 Node 24 宿主契约 **6 passed** + bundled `tsc --noEmit -p tsconfig.json` exit 0；这只是宿主 TS/SQLite 基线，不是 Android/Capacitor 原生结果。代码与文档暂存差异 `git diff --check` 通过，新增文本凭据样式扫描 0 命中（未输出/提交凭据）；C1 最终测试差异已用临时隔离库复验。
- 必须保留的探针修正：原生 SaveAs 现代 WebView2 文件名 Edit 文本为空，旧辅助脚本选错控件；探针改按 id1001/空初值填 TEMP 目标后实际保存成功，不是绕过产品。恢复损坏包最初误断言409，产品实际422 `attachment_size_mismatch` 是正确拒绝。升级首次脚本误以为 DB hash 必须改变，实际 schema 未变字节一致是正确保留。这些探针期望已纠正，不记作产品缺陷或测试通过来源。

## 6. 实际安装候选的 Windows GUI 验收

- 最终重建的安装包静默安装到 **TEMP 独立目录**，用该安装的 `Hephaestus.exe --data-dir <TEMP>/gui-v3-final/data --port <random>` 启动；浏览器侧仅通过回环 WebView2 调试观察真实窗口用于验收，未用无头浏览替代。启动约 2.223s，`document.title` 为 Hephaestus 记事本，桌面原生桥能力探针返回 string（只记录类型/长度，不输出凭据），隔离 DB 自动创建。没有连接真实用户库。
- 虚构笔记 `V3 RC 验收虚构笔记 QA127`：实际 UI 创建/编辑，正文“星河校验码…”持久化，revision3；API `/api/v2/notes` 按虚构关键词可读。UI 搜索命中、无命中空态、清除恢复通过。
- 实际点击主题：从 `system`（显示暗）切到显式 `light`，新截图是浅色界面，图标/ CSS 一致；重启后仍浅色；再切 dark 也通过并持久化。该截图保存在 `docs/v3/assets/`。
- 附件 `验收附件.txt` 46B：UI 上传后元数据/落盘侧车/候选后端下载实际字节 SHA256 都为 `47604e3c9b964a0344261b7aee3b76e69c5d92f2539ef7e37a3daa0fbcf3624f`；实际点击下载，在现代原生另存为对话框通过测试辅助输入 TEMP 目标路径，`downloads/downloaded-fixture.txt` 成功落盘且大小/哈希一致。
- 聊天使用明确标记 `验收模拟端点（非真实模型）` 的本地确定性 HTTP 服务（模型名 `hephaestus-fake:test`），不是真实 Ollama。仅授予 `list_tags` 一轮：UI 摘要“已选 1 项（仅下一轮）”，模拟服务实际收到 tools=[list_tags] 非流式，再收到 assistant tool 历史+tool 结果后最终回复，界面动作 running→done，最终纯文本引用虚构标签设计/阅读。发送后复选框复位且摘要默认不授权。下一轮未授权请求实际 tools=[]、stream=true、无工具轨迹，直接回复。持久化消息仅有 user/assistant 最终文本与状态，无 toolEvents；多轮工具调用/安全假传输由自动化测试覆盖，不声称真实模型兼容。
- SSE 开始前点击停止的回归场景：最终成功观测本地乐观 ID 被真实服务器 ID 替换，停止按钮请求被接受，约600ms进入 stopped/清空正文/恢复发送。读回6条消息的角色 user,assistant×2,user,assistant×2，最终 assistant stopped，重启可见状态一致；模拟服务初段正文未成为最终持久化答案。停止后的迟到失败回归继续由全量测试覆盖。
- UI 实际创建备份（含1附件）并点校验：显示已创建/完整性校验通过；API verify 与列表确认附件计入。最后对 TEMP 窗口发原生 WM_CLOSE，进程退出码0，日志含收到窗口关闭事件/窗口已关闭/正在停止本地服务，DB 存在，无残留 Hephaestus 进程。

## 7. 备份/恢复与损坏拒绝实际演练

- 独立 TEMP 新目标目录，用安装候选 headless 和隔离 token/data；复制的是上一节自己生成的虚构文件备份。恢复前0笔记的目标库122880B；API 校验 valid/integrity、混合 DB+附件完整性，恢复带确认词 `RESTORE` 成功自动保存安全副本并 `safety_verified=true`、`rolled_back=false`。恢复后目标 DB `fe86bcfcbe2c708019322ac379abb7ce3477f2a52fae9d6dff17fecb20ca389f`（122880B），关键词返回1条虚构笔记、revision3、附件元数据1个46B；后端实际下载46B且SHA256同上。
- 随后正常编辑恢复笔记标题到 revision4，再创建第二个备份；仅篡改**复制到隔离恢复源的备份侧车**追加一字节。恢复返回422 `attachment_size_mismatch`，目标 DB 前后均 `0c657b8806f0f6cf366b0372bdfe47bffd3a7bb22155e3a6b6b7b65a291b5fbc`，1个附件文件前后不变，笔记仍为 revision4 的后续修改。演练结束退出码0，只读 SQLite 核验恢复后的附件元数据/磁盘哈希与目标内容；证据保存在 TEMP，未上传私人文件。

## 8. V2→V3 覆盖升级、卸载保留与重装找回

- 独立 TEMP 安装真正的既有 `Hephaestus-Setup-2.0.2-rc.1.exe`（不是模拟 API）。V2 安装运行后写入虚构笔记 `V2→V3升级保留虚构笔记 QA127`、正文标记、分类、虚构附件 `升级验收附件.txt` 48B SHA256 `51c7279e786d36ee5832ec31fe6aa6ff24e84407327035fbd1628b76339e7278`、一个 OpenAI-compatible 临时配置（假地址/假模型/仅合成 API key 由测试生成，**不输出/不提交 key**）。显式将 DATA_DIR/SECRET_DIR/env 指向 TEMP，避免读写真实 profile/secrets。secrets 下假密文记录484B，normal settings/DB 不含明文哨兵，列表仅 has_key=true。
- 关闭 V2后记录文件快照，再用最终 V3 安装包覆盖同一目录静默升级，退出码0，安装 EXE SHA256与最终 onedir一致。V3 启动通过：同一条笔记/文本/分类/revision1、附件下载48B同SHA、磁盘侧车哈希一致；DB仍122880B且前后字节SHA `a70ddf1d4490869ddaabc972bd1cd83ac193fdae761d5be72b2e5a68ec1271c4` 一致，`v2_schema_migrations` 同样一条且 `PRAGMA user_version=0`；此版本无新 schema 需要迁移，字节不变才是正确保留。secrets 文件484B/lock1B及哈希一致，DB和密文文件均不含合成明文；Provider 列表同 id、has_key=true、无密钥值。
- 实际运行 V3 的隔离卸载器 exit0，应用目录/EXE移除；DB、附件、secrets字节快照再次保持一致。重新安装最终 V3 后再次启动，同一笔记/附件/Provider has_key 可读、内容哈希相同；退出0，最后卸载隔离测试安装，只留下 TEMP 虚构数据。没有在真实 `%LOCALAPPDATA%` 安装、升级或卸载。

## 9. 候选构建产物与 SHA256

产物只在 gitignored 的 `dist/workspace-release-3.0.0-rc.1/` 本机保存，**未上传 GitHub**。重建自最终修复源码；SHA256SUMS 四行已与实际文件逐一计算一致。安装/升级/恢复用的是同一最终重建哈希。

| 产物（相对候选目录） | 字节 | SHA256 |
| --- | ---: | --- |
| `installer/Hephaestus-Setup-3.0.0-rc.1.exe` | 22,935,777 | `ecbe76574d544ab3d34a450a219a4799f5f2c15148bcec570c99d612218ae108` |
| `Hephaestus-Portable-3.0.0-rc.1.zip` | 24,636,459 | `2431eb634d33ddededa1dbc992a89dd71564df212f8324229a5b114669d51136` |
| `Hephaestus-3.0.0-rc.1-onefile.exe` | 24,817,657 | `1de8bfbfecc90adae7f1041e674ecc5896973a3b7aef32923a1e0086b31f8b8d` |
| `onedir/Hephaestus/Hephaestus.exe` | 12,429,626 | `a50c56c7b6ffe2f9c4392cf73217f80c70f966b883daaacb2e6c2dc2bf9ea189` |

- onedir104个文件合计44,656,511B；便携 ZIP 105个条目，`testzip()` None，无绝对/`..`/反斜杠条目、无 `.db` 或 data 目录；已列出/实际读回候选体积。`SHA256SUMS.txt` 412B SHA256 `26a6cccbb487885e40b336d0ea3d628d279c9aff66469831b3aa62091883fc18`。
- 构建用现有 `.venv`（Python3.15.2）、PyInstaller 与 Inno Setup6 中文安装脚本；使用 TEMP --workpath，仅输出到新 workspace-release 目录。PyInstaller 只给出若干可选模块缺失 warning（pycparser.lextab/yacctab、tzdata、pysqlite2、MySQLdb、psycopg2）；实际安装启动已验证，不保证所有可选跨驱动功能。无签名证书。

## 10. 安全、敏感信息与数据边界

- 代码及文档只包含合成/虚构哨兵，无真实密钥、token、cookie、用户笔记、附件或日志被提交；不输出 GCM 凭据。最终差异已 diff-check/凭据样式扫描后提交，见 §11。
- **真实默认 profile 边界复核**：只读 DB 元数据始终为大小16384B、SHA256 `441f092f52e9c1d98a6363b75460c6243d41bda49234d5a4ab0c0a946fd8c36c`、mtime `2026-12-22T14:20:53.4062325Z`，与开发前用户基线一致；未迁移/读取笔记/写入或清理真实附件/数据库。
- **需要明确披露的偏差**：早期一次候选默认自检未给 `--data-dir`，向真实既有桌面日志 `%LOCALAPPDATA%/Hephaestus/logs/hephaestus-desktop.log` 追加了启动记录（只读元数据大小25744B、mtime变为 `2026-12-30T14:33:39Z`）；未读/导出日志内容，未提交日志，DB与 attachments 哈希/元数据未变。这是本轮隔离执行偏差，不是数据迁移/损坏；之后自检、GUI、升级、恢复全部使用 TEMP profile/明确 SECRET_DIR。
- 没有真实 Ollama/付费 API/真实 key；没有下载模型；没有购买证书/改系统安全/启停系统服务；没有 reset/clean/rebase/force/history rewrite；没有修改既有 V2 Releases 资产、没有创建 V3 Release/Tag。

## 11. 提交、推送、GitHub Actions 与贡献记录

- 主代码/版本/回归提交：`443ec6b54f54d2cbc1cb510af90978b15af11133`，父 `ddfe0e520d562824679ba3f56ca0c46dbac6dbeb`，作者 Bobby Zhang <jionbobby@gmail.com>，时间 `2026-12-30T23:40:41+08:00`，18 文件 +694/-49。普通 `git push -u origin feat/v3-release-rc-20261230` 成功；本地 SSH签名 Good，GitHub 签名验证预计仍为 unknown_key（公钥未注册，不能把本地 Good 写成平台 verified）。
- 验收/文档记录提交 B：`929e0096fded3ff14640d1734aab005c500d1dd0`，父 A，作者/时间同上（2026-12-30 23:45:25 +08:00），7 文件 +174/-86，本地签名 Good。首次单独 push 返回 `Recv failure: Connection was reset`，远端未变化；随后普通 push C1 成功同时送达 B 与 C1，不需要改用 API 写 ref。
- CI 测试兼容提交 C1：`eeebadaac9ee7abb5f9a738f3da787fd8a8621e6`，父 B，作者 Bobby Zhang <jionbobby@gmail.com>，`2026-12-30T23:52:19+08:00`，仅两测试文件，本地签名 Good；普通 `git push origin feat/v3-release-rc-20261230` exit 0，remote feature 指向 C1。
- 合并资格：本机最终串行全量通过且 C1 的 Linux `Tests` run 52785272143 success；feature 包含起点 main 全部历史、无冲突、无生产变更在 CI 修正中。以普通 `git merge --ff-only eeebada…` 将本地 main 从 `ddfe0e5` 快进到 C1，再普通 `git push origin main`（`ddfe0e5..eeebada main -> main`）成功；未 force、未重写历史。只合并 RC 验证代码/文档到默认分支，**没有创建 V3 Tag/Release 或上传候选资产**。
- GitHub API 核验 A/C1 作者账号关联 `jionbobby-commits`，提交 `verification.verified=false`、`reason=unknown_key`：本地 SSH `Good signature` 不等于 GitHub 验证通过，专用公钥尚未登记。平台时间与提交作者日期均为真实 2026-12-30。
- 实际贡献证据：在 main 快进并普通推送 **eeebada** 后查询 `viewer.contributionsCollection`（`2026-12-30T00:00:00+08:00` 至 `23:59:59+08:00`），日历当天 **3（restricted=0）**，这是当日仅位于 feature 时读到 0 后，合入默认分支才出现实际增长。记录时它是代码 A、文档 B、测试 C1 三条可计提交；后续文档回填及再次合入可能再增，不预先把尚未发生的增长写入本表。
- 默认分支 C1 的远端 Actions 最终均 **completed / success**：Tests run [52786337503](https://github.com/jionbobby-commits/Hephaestus/actions/runs/52786337503)（job 163387941379，Run tests 成功，2026-12-30T16:00:15Z）；Windows Build Validation run [52786337501](https://github.com/jionbobby-commits/Hephaestus/actions/runs/52786337501)（job 163387941724，Build onedir and verify version、Build installer and record evidence、Run Windows package tests 等全部成功，2026-12-30T16:00:27Z）。它们是合并后实际完成的 CI 证据，不代替本机限制披露。
- 最终回填提交是本节之后新增的 docs 提交，只改本日报/矩阵，不改代码、测试、候选资产或门禁结论。系统时钟已跨过新加坡时区午夜，回填提交使用实际 2026-12-31 时间并由本地 SSH 签名，没有回填日期；§11 的贡献 3 是 **2026-12-30 当日**快照，跨日提交不能冒充昨日贡献。Git 历史保留该提交的准确 SHA。
- 验收回填提交 D：`0c396febe09aea099410ba29992598339a903594`，父 C1，作者/提交者 Bobby Zhang <jionbobby@gmail.com>，实际时间 `2026-12-31T00:02:25+08:00`（跨新加坡午夜，不回填为30日），本地 SSH 签名 Good。D 的两次普通 feature push 均连接重置，普通 main push 连接失败（约21秒），每次均先确认远端 ref 尚未变化；随后按授权改用 GitHub Git Data API，先上传与本地 Git blob SHA 相同的两份内容，创建 tree `a86809ffc281c43a9fecd24c1a371d26f2e78c43` 完全一致（父树 `f2043b78e59fd492af10710e96ee62fc0392f9e9`），带本地签名创建 commit 返回 SHA 与本地 D 完全一致且签名/消息/父 SHA 核对一致，再 `force:false` 仅快进 feature 与 main 的 ref。未改写已有对象，不把 API 传输称为普通 git push。
- 回填后的远端 Actions：D 的 feature Tests run 52787627796 **success**；main Tests run 52787804190 job 163392919526 **success**（2026-12-30T16:08:15Z）。D 仅 docs，未触发 Windows Build Validation；C1 的该工作流已成功，不能用 D 的文档 CI 替代候选打包验证。
- 最终贡献复核使用当前账号 GraphQL：2026-12-30 当日日历 **3**、restricted 0（当日晚间为 feature-only 时曾为0，合并 main 后增加）；跨日后 2026-12-31 日历读到 **1**（回填 D），restricted 0。它们分别归属本地/平台日期，未混写为免费30日贡献；账号 `jionbobby-commits` 关联 D，签名验证 false/unknown_key 未变。
- 文档校验更正：上述精确40位基线 `ddfe0e520d562824679ba3f56ca0c46dbac6dbeb` 先前在两处误写为少一个 `d` 的缩写，导致 `git merge-base --is-ancestor` 查找失败；实际 `git show 443ec6b^` 与 `git rev-parse 443ec6b^` 均返回该完整对象，父链存在且基线是 HEAD 祖先。仅修正文档/校验命令，不改历史；最终清账错误由后续 docs 提交记录，SHA 以 Git 历史为准。

## 12. 剩余风险与正式发布建议

- **仍阻断**：真实本地/第三方模型验收（BLOCKED，无模型）；干净 Windows VM/独立环境（BLOCKED，未执行）；Authenticode 签名与 SmartScreen（BLOCKED，未签名）；正式发布说明/资产冻结未做。详见 [发布门矩阵](../release-readiness.md)。
- 仅本机 Windows 范围通过；不包含 macOS/Linux/Android/iOS 原生、同步/E2EE、AI 写入/自治代理。没有声称所有崩溃/断电点可恢复；备份成功/损坏拒绝已实测，Windows 删除/独占锁等竞态仍是工程风险。
- PyInstaller 可选依赖 warnings 及既有 httpx 弃用/重复 operation id 未清理，不影响本次实测但应在后续依赖维护中处理。

**建议 B — 暂缓正式发布。** 保留本机 RC 候选及已完成的本机验收；只有先解决或由用户明确接受发布风险边界（尤其真实模型/干净VM/签名）后才走正式 Release。不可把本机通过测试自动等同于公开发布授权。

## 13. 下一步

1. 在已有合适本地模型且授权范围内验证真实 Provider 协议/工具/停止/错误；本轮没有替换模型下载或真实 API。
2. 在干净 Win10/11 VM 重跑安装、WebView2 缺失、实际下载、关闭与 V2→V3 数据兼容，留存独立证据；不把本次 TEMP 验收冒充该门。
3. 决策签名与正式发布说明/资产清单，完成后再创建正式 V3 Release；否则继续候选验证，不新增范围来掩盖未完成门。
