# Hephaestus V3.0 发布冲刺日报（2026-12-29）

本报告记录 2026-12-29 实际执行的数据完整性修复：R-05 笔记 revision 原子 CAS 与 R-06 备份附件清单/实际文件树完整性、恢复验证。所有探针只使用临时数据库与虚构笔记、标签、附件；没有对真实用户数据库做迁移、恢复、清理或修复。

## 1. 今日目标

按第三日发布门范围只关闭 R-05、R-06：先在隔离独立 SQLite 上证实旧 revision 并发可同时成功、失败更新仍落盘与备份完整性可绕过，再做 owner 层最小修复、回归、真实文件系统隔离恢复演练。保留 R-02/03/04 凭据/校验/设置修复和既有 AI 生命周期，不碰 UI、授权、schema、V2 资产或正式 V3 Release。

## 2. 开发前 Git 基线与发布状态

- 仓库 [Hephaestus](../../../README.md)，工作目录 `D:/Users/Bobby-Zhang/Documents/Hephaestus`，GitHub `jionbobby-commits/Hephaestus`。开发前 `feat/v3-ai-tools-foundation` 与 `main`、`origin/main` 均为 `345751460cedbb617df1dc4232a3cbb4bbe09991`，工作树干净；前日为 `3dbc873` 安全修复与 `3457514` 文档。
- `VERSION` 仍为 `2.0.2-rc.1`；发布清点未改 V2 包/资产，也未创建 V3 Tag/Release。既有 `v2.0.2-rc.1`（489781221）、`v2.0.0`（462240213）、旧 `v1.3.0` 仍在，本轮没有创建可下载的 V3 资产。
- 新测试在原始基线临时 detached worktree 上真实运行，未把新测试当旧行为，也未通过修改旧断言伪造复现。

## 3. 审计范围与证据分层

| 发布门 | 修复前实际状态 | 今日结果 | 证据边界 |
| --- | --- | --- | --- |
| R-05 笔记更新并发 revision | FAIL：线程双连接并发旧版本可双成功并同号覆盖 | 已修复；8 项新增回归及 HTTP 409 通过 | 独立文件 SQLite 双引擎/线程、TestClient；非大量压测或全 DataPort 并发证明 |
| R-06 备份附件清单与恢复 | FAIL：真实 V2 备份删除 attachments 段及侧车仍可通过验证并恢复 | 已修复；21 项新增回归、隔离文件恢复和损坏拒绝通过 | 真实本地文件系统 + TEMP SQLite；非新 EXE 安装/恢复或干净 Windows 机 |
| R-02/03/04 安全边界 | 前日已修复 | 41 项哨兵回归复跑通过，无回退 | 合成 secret + fake transport/隔离 SQLite，不是第三方模型 |
| A1 真实模型/D1 新 GUI/D2 V3 构建/F 发布材料 | 既有缺口 | 今日不扩大范围，仍为未完成/阻塞 | V3 候选发布总体仍 BLOCKED |

包含 R-05/R-06 的定向新套件在原始 `3457514` 上 **11 failed、16 passed、1 warning（3.55s）**。其中 R-05 并发回归实际观测两个 writer 均成功（断言期望恰一个成功）；无效标签更新失败却留下部分字段；R-06 的缺失清单/侧车、额外文件、部分链接与回滚边界失败。基线两 Session 预载用例也通过：旧 ORM 第二次查询会刷新，不能把它单独宣称为原竞态复现；真正的并发反例来自屏障后的独立连接。修复后同一新套件 **29 passed、1 warning**。

## 4. R-05 根因与最小修复

**根因：** `app/v2/dataport.py` 的 `update_note` 先 `_note()` 读 ORM 与 revision 比较，再在内存改字段并 `commit`；没有数据库层 `WHERE revision=:expected` 的原子条件。两个请求都先读 rev1，于是均通过检查并各自写 rev2，后写覆盖先写。失败路径中 ORM 对象与事务一致性的边界也不足，无效标签的补丁回滚后仍可能有字段落盘。

- `update_note` 改为首个写操作就是含 `id` 与可选期望 `revision` 的 SQLAlchemy 条件 `UPDATE`，成功路径 `revision=NoteV2.revision+1`、仅写实际 PATCH 字段，对成功行在同事务内重新校验并替换标签；没有 SELECT 后再覆盖整行。
- 更新未命中则回滚并重新读取区分：不存在保持 404，旧 revision 明确 `ConflictError` / HTTP 409，当前版本可继续合法更新。数据库异常整笔回滚。无效标签与失败 PATCH 保持标题、正文、分类、标签、收藏、revision、时间戳均不落盘。
- `favorite/trash/restore` 改成原子条件状态 UPDATE，只接触状态、对应时间与 revision；旧缓存 Session 的状态动作不覆盖较新的正文/标题，重复 trash/restore 幂等不涨 revision。收藏等路由契约未改。无 revision 的旧 PATCH 仍兼容，但版本号从数据库当前值原子递增。`update_conversation` 的并发形态不在本轮修改/证明范围。
- [app/v2/dataport.py](../../../app/v2/dataport.py) 与 [tests/test_v3_note_cas.py](../../../tests/test_v3_note_cas.py) 为 owner 修复与回归；未改表结构，不自动迁移真实数据库。

## 5. R-06 根因与最小修复

**根因：** `app/v2/backup.py` 把缺失或 `None` 的 manifest attachments 段当 `included=False`，只对 `included=true` 检查侧车/文件；对合法的 V2 备份，攻击者/损坏可直接删附件清单段及附件目录，校验仍通过，恢复后数据库引用附件但目录缺失。旧 DB-only 备份兼容不能成为带附件引用新备份的绕过入口。

- 缺失 attachments 段只允许真正的旧 DB-only 形态：没有附件侧车目录，且备份数据库的附件引用为零；其他缺段、非字典/未启用段、零声明但仍引用附件均拒绝。空附件正常备份仍通过，legacy 零附件备份保留兼容。
- manifest 校验增强：附件 ID 非空/无首尾空白/≤64/唯一；stored path 规范化且必须等于原路径，拒绝绝对路径、`..`、重复路径；SHA256 小写格式、非负大小/总计、逐文件大小/哈希/存在性；校验实际侧车树与声明一一对应，拒绝额外文件/目录、少声明、非普通文件、符号链接/Windows junction、拒绝后目标与 backup 目录不被改。
- `create_backup` 的安全副本改为包含完整 DB 与附件 sidecar 并生成/验证 manifest，能作为真实验证过的回退点；不把只含 DB 的快照当可恢复附件。
- `restore_backup` 在替换任何现有目标前，先验证原备份、检查目标链接边界并验证暂存副本与附件；替换后再核验目标 DB 引用与文件树。暂存复制损坏、复制失败或替换后验证/写入故障会回滚原 DB 与附件，保留安全副本，整个损坏包不被“半恢复”。
- [app/v2/backup.py](../../../app/v2/backup.py) 与 [tests/test_v3_backup_integrity.py](../../../tests/test_v3_backup_integrity.py)；未改 DB schema/备份版本资产或正式用户备份。

## 6. 修改文件与提交层次

- 代码主提交 `59db3f8`：`app/v2/backup.py` +166 行、`app/v2/dataport.py` +142 行；新增 `tests/test_v3_backup_integrity.py` 349 行、`tests/test_v3_note_cas.py` 258 行，合计 4 文件 `+850/-65`。
- 测试可移植性追加 `354464d`：只改 `tests/test_v3_backup_integrity.py` 5 行新增/2 行删除，针对 Linux/POSIX 根链接安全拒绝码差异；未放宽非 junction 精确断言、未改生产代码。
- 发布状态 [docs/v3/release-readiness.md](../release-readiness.md)、V3 索引/README/ROADMAP、CHANGELOG 与本报告为独立文档提交。未提交真实用户数据、永久日志、临时探针、数据库、安装包或凭据。

## 7. 新增测试、边界与定向结果

| 套件 | 覆盖与结果（项目 `.venv` Python 3.15.2，TEMP DB） |
| --- | --- |
| `tests/test_v3_note_cas.py` | 8 项：两预载 Session、线程屏障+独立 SQLite 引擎、恰好一个 winner/一个 conflict、成功者内容留存且其他笔记未被改、revision 单调；无效标签/失败更新整笔回滚；旧 Session 的 favorite/trash/restore 不覆盖新标题正文；重复状态操作幂等；HTTP 旧版 409→重读→当前 200→favorite→404。 |
| `tests/test_v3_backup_integrity.py` | 21 项：真实 DB+附件 backup→verify→restore 新目标与完整安全副本再恢复；删文件、改内容 SHA、改声明大小、额外文件/目录、子/根 junction 或 symlink、`..`/绝对路径、重复 ID/路径、总大小/ID 类型、空声明仍引用 DB 等损坏参数；缺 manifest 段有/无侧车；零附件合法 bundle 与真正旧 DB-only 兼容；暂存复制损坏/替换后故障回滚；目标附件根为链接拒绝。 |
| 收尾执行 | `python -m pytest -q tests/test_v3_note_cas.py tests/test_v3_backup_integrity.py --tb=short`：**29 passed, 1 warning in 4.98s**，退出码 0。 |
| 关联回归 | `tests/test_v2_dataport.py`、`test_v2_api.py`、`test_v2_backup.py`、`test_v2_backup_api.py`、`test_v2_backup_ui.py`：**39 passed, 1 warning in 15.82s**；12-28 安全哨兵 `tests/test_v3_security_canary.py`：**41 passed, 1 warning in 1.39s**。 |

**CI 发现的真实测试问题（不是产品放行）：** 主修复 `59db3f8` 首次 Linux Actions `52533570043` 为 `failure`，测试步骤日志为 `1 failed, 377 passed, 9 skipped, 2 warnings`，唯一失败是新参数 `junction_root` 断言错误码必须为 Windows 的 `attachment_path_invalid`，POSIX 却在更早的既有根链接检查返回 `unsafe_path`。两条路径都拒绝损坏备份且目标未改，因此只修改新测试让该用例接受这两个安全错误码；其后的收尾执行 29 passed。追加提交的 Linux `Tests` run `52534257657` **success，378 passed、9 skipped、2 warnings（65.68s）**。未删测试、未降低安全校验，如实保留首轮 red→修正 green。

## 8. 最终隔离全量回归

- 项目 `.venv/Scripts/python.exe -m pytest -q`，`HEPHAESTUS_DATABASE_URL=sqlite:///C:/Users/Bobby-Zhang/AppData/Local/Temp/heph-r05-r06-full-final3.db`，工作树为最终代码提交 `354464d`，无并发 GUI/安装测试。
- 结果：**386 passed, 1 skipped, 2 warnings in 308.00s (0:05:08)**，退出码 0。
- 1 skipped 为既有条件测试 `tests/test_v2_ai_security.py::test_file_secret_store_fails_closed_without_dpapi`（本机 Windows DPAPI 可用而不触发无 DPAPI 分支），并非跳过失败用例；2 warnings 为既有 Starlette `TestClient` 建议 httpx2 弃用提示和重复 OpenAPI operation id `export_notes_api_v2_exports_notes_get`，未扩大范围修噪音。

## 9. 真实隔离备份恢复演练与损坏拒绝

临时探针 `heph-r06-drill-20261229.py` 用实际 `SqlAlchemyDataPort`、SQLite 文件、附件写入和 `create_backup/verify_backup_details/restore_backup`，仅在 TEMP 的虚构 profile 中执行；结果文件不入库。

- 正常：创建 mode `v2`、integrity `ok`、附件 included=true、count=1、511 字节、SHA256 `f6b0a08ef8ce497f2a27bcdd3ae8bd2aebd243f08e61429ac1a56726344b8d8f` 的备份，verify 通过；恢复到全新目标后笔记、关联与附件实际落盘，文件字节/哈希、数据库引用/记录一致。
- 损坏 1 删除备份附件文件：verify 与 restore 均 `attachment_missing`，原恢复目标 raw bytes 不变。
- 损坏 2 修改备份附件字节：两路径 `attachment_checksum_mismatch`，目标不变。
- 损坏 3 删除 manifest attachments 段与 sidecar：两路径 `attachment_manifest_mismatch`，目标不变、不会生成新安全副本假通过。
- 回滚/链接回归：注入暂存复制损坏在替换前拒绝；注入替换后验证失败时旧数据库逻辑行与附件字节恢复，安全副本 restore 可读回更新后的状态；新目标的根 junction 被拒绝且外部附件未被改。该演练是本地算法/文件系统集成，不是新 EXE 或干净 Windows 安装验收。

## 10. 静态、前端和移动端宿主检查

- `.venv/Scripts/python.exe -m compileall -q app desktop tests`：退出码 0（最终 Python 改动后）。
- 自带 Node v24.22.3 `--check` 检查 `static/chat.js`、`static/dataport.js`、`static/note-search.js`、`static/script.js`：均 0。
- `node --test tests/frontend/chat.test.cjs tests/frontend/dataport.test.cjs tests/frontend/note-search.test.cjs`：**20 passed, 0 failed**。
- `mobile` 宿主 Node24 `--experimental-strip-types --experimental-sqlite --test tests/contract.test.ts`：**6 passed, 0 failed**；`mobile/node_modules/typescript/bin/tsc --noEmit -p tsconfig.json`：退出码 0。**仅为 TypeScript/Node 宿主契约**；无 JDK/Android SDK/设备，未生成/安装 APK，未验证 Android 原生 SQLite、SAF、Keystore，不能计入原生验收。
- 最终 `git diff --check` 与改动/新增文件合成敏感模式扫描结果见交付回执；无真实密钥、私人笔记、日志或凭据进入暂存/提交。

## 11. 真实用户数据库与证据限制

- 真实 `C:/Users/Bobby-Zhang/AppData/Local/Hephaestus/hephaestus.db` 仅做只读 file length、mtime、SHA256；全程未打开为 SQLAlchemy 写连接、未 migrate/backup/restore/clean，也未访问真实附件。
- 开发前只读基线：size `16384` 字节，mtime `2026-12-22T14:20:53.4062325+08:00`，SHA256 `441F092F52E9C1D98A6363B75460C6243D41BDA49234D5A4AB0C0A946FD8C36C`。收尾再读比对见最终回执。
- 证据最高到确定性假 transport/TestClient、真实独立 TEMP SQLite 和本地真实文件系统/独立脚本；无真实 Ollama/第三方付费模型，不声称新 V3 桌面/安装包、真实恢复 GUI、干净第三方环境或全仓库安全证明。

## 12. Git 提交、推送、合并与 Actions

- 主修复 `59db3f881a1a3f61bba68b991020b3a11265fe16`，父 `3457514`，author/committer `Bobby Zhang <jionbobby@gmail.com>`，实际日期 `2026-12-29T21:44:10+08:00`；本地 `git verify-commit` Good ED25519（专用 SSH signing key）。普通 `git push origin feat/v3-ai-tools-foundation` 成功 `3457514..59db3f8`。
- 测试可移植性修正 `354464d28d40b6df2180391cc03a044517f8c138`，父 `59db3f8`，实际日期 `2026-12-29T21:48:20+08:00`，本地签名 Good；普通 push 功能分支成功 `59db3f8..354464d`。
- `354464d` 的功能分支 Linux Tests `52534257657` **success（378 passed、9 skipped、2 warnings、65.68s）**；随后实际执行普通 `git merge --ff-only feat/v3-ai-tools-foundation` 与 `git push origin main`，成功 `3457514..354464d`，无非强制/历史重写。远端 API `refs/heads/main`、`origin/main` 与本地 HEAD 均为 `354464d28d40b6df2180391cc03a044517f8c138`。
- 合并后 main Actions run `52535261233`：**completed/success**，Linux 日志 **378 passed、9 skipped、2 warnings、65.96s**。URL `https://github.com/jionbobby-commits/Hephaestus/actions/runs/52535261233`。首轮 `52533570043` 诚实为失败；只有追加测试可移植性修正并 green 后才合并。
- GitHub commit API 对两代码提交均返回作者账号 `jionbobby-commits`、`verification.verified=false` / `reason=unknown_key`：本地签名存在且可验证，但公钥未注册到 GitHub（前日已选择暂用本地签名）；不能用本地 Good 宣称平台 verified。
- 本报告/状态文档随后单独 docs-only 提交并同步到远端；代码提交使用普通 git push，文档提交因普通推送被网络重置而经核验对象一致后使用 GitHub Git Data API 非强制更新，详见第 17 节，不修改代码提交或 force push。

## 13. GitHub 贡献与发布资产实查

- 使用认证 GitHub GraphQL viewer `jionbobby-commits`，窗口 `2026-12-29T00:00:00+08:00` 至 `23:59:59+08:00`：文档/代码合并到 main 前实际 `totalContributions=0, restrictedContributionsCount=0`；代码提交成为 main 历史后实测 `totalContributions=2, restrictedContributionsCount=0`；首份文档提交同步后实测 `totalContributions=3, restrictedContributionsCount=0`（第 17 节）。这是 GitHub 当日实际日历计数增长，不靠伪造日期/邮箱/空提交；本节回执提交的最终实测在交付回复单列。
- GitHub Releases 只读清点仍为 `v2.0.2-rc.1`（预发布，5 资产）、`v2.0.0`、`v1.3.0`；未改动任何资产 ID、标签、SHA256 清单，未创建 V3 tag/release 或新 Windows EXE/installer。

## 14. 仍存在风险与发布门判定

- **R-05、R-06：已修复并关闭为具体阻断项**；证据范围如上。不将测试通过扩大成全 DataPort 并发、所有备份攻击或所有文件系统均已证明。
- `update_conversation` 的相似读后提交形态之前审计但未今日独立复现/修复；不宣称全 DataPort 并发无缺陷。建议下一轮优先作独立复现与 owner CAS。
- 其他未定级候选：跨平台 Keyring/SecretTool delete 吞错；Windows 附件维护 `os.sep` 与规范化 `/` 前缀的匹配风险；备份 `_unique_path` 非原子候选未复现。
- A1 真实模型、D1 新候选 GUI、D2 可复现新 V3 构建/安装/升级/卸载保留数据与 F 发布材料/许可证/最终 SHA256 均未今日完成。**总体 V3.0 发布门仍 BLOCKED；不发布、不改旧资产。**

## 15. 12 月 30 日优先任务

下一日（12-30）按计划只进入 AI/数据/桌面候选冻结与验收准备：优先检查未测的 `update_conversation` 相似 CAS，若复现则 owner 修复并回归；同时确认候选版本和打包证据是否齐备，准备全新隔离自检与真实安装/升级/卸载保留数据。不得为凑 12-31 日期把未构建/未真实验收的 V3 正式发布；真实模型/Android 原生仍单列 BLOCKED，不用测试或模拟证据替代。

## 16. 最终交付问答（截至本报告提交前实测）

R-05 是否解决：是，在笔记更新及收藏/回收站/恢复状态并发边界；R-06 是否解决：是，在所列附件清单/恢复完整性边界。旧缺陷是否实际复现：是，原始基线新套件 11 failed/16 passed；目标与全量是否通过：29 passed，最终隔离全量386 passed/1 skipped/2 warnings；真实隔离备份恢复是否完成：是；损坏备份是否被拒绝并保留目标：是，三类演练与参数回归；12-28 安全回归是否通过：41 passed；GitHub 是否已同步：是，两代码提交为普通 git push，首份文档提交为对象核验后的 API 非强制更新，详见第17节；Actions：首轮功能失败→追加测试修正后功能 success、main 代码与文档 success；贡献：代码合入后实测从0增到2、首份文档同步后3，restricted0；真实DB是否未改：只读收尾见第17节与最终回执；剩余发布门：仍 BLOCKED；12-30建议：先独立验证会话 CAS 与候选打包，不提前发布。

## 17. 交付回执与最终复核（文档提交 8757cd5 后实测）

- 文档/报告提交 `8757cd55194caf888061ca15adf1c35a5853bea4`，父 `354464d`，仅修改 CHANGELOG.md、README.md、docs/ROADMAP.md、docs/v3/README.md、docs/v3/release-readiness.md 并新增本报告（6 文件 +153/-12）。实际 author/committer 为 `Bobby Zhang <jionbobby@gmail.com>`、日期 `2026-12-29T22:02:08+08:00`；本地 SSH 签名 Good。
- 首份文档提交普通 `git push origin main` 退出128：`Recv failure: Connection was reset`。仅在验证作者/提交者/时间/消息/父与本地一致后，用已授权仓库 GitHub Git Data API 创建六个 blob（远端 SHA 逐一等于 git 本地对象）、以父树为基础生成精确等于本地 `010bd5e1ec54b11346587e2af2d03e4db39fecf6` 的树、以本地原始 SSH 签名创建精确等于本地 `8757cd5` 的远端提交，再 `force:false` PATCH main；未重写历史或调用 git push 冒充此传输。实测远端 main=本地 HEAD=main=origin/main=`8757cd5`，工作树干净，feature 分支仍指向已包含于 main 的 `354464d`。GitHub commit API author.login=`jionbobby-commits`，verification.verified=false / unknown_key。
- 该文档提交的 Tests run [`52537232729`](https://github.com/jionbobby-commits/Hephaestus/actions/runs/52537232729) 为 completed/success，Linux 日志 **378 passed、9 skipped、2 warnings、70.78s**。认证 GraphQL 此后实测当日 `totalContributions=3`、restricted=0。
- 最终只读真实用户库：16384 字节、SHA256 `441F092F52E9C1D98A6363B75460C6243D41BDA49234D5A4AB0C0A946FD8C36C`、mtime UTC `2026-12-22T14:20:53.4062325Z`，与开发前一致；未运行命中该真实目录的写入。GitHub Releases 仍仅既有 v2.0.2-rc.1/v2.0.0/v1.3.0，资产 ID/大小未改，无 V3 tag/Release/新包。**回执对报告的格式补充另为新 docs-only 提交，不改代码、测试、发布门或上述业务证据。**
