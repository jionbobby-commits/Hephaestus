# Hephaestus V3.0 发布就绪矩阵（2026-12-30 RC 验收）

> **结论：B — BLOCKED，尚不能进入 V3.0 正式发布。** 本机已生成并验收一个未签名候选 `3.0.0-rc.1`，但它不是 GitHub Release，也未上传任何 V3 资产。本轮只做候选构建与本机隔离验收；未修改 `v2.0.0`、`v2.0.2-rc.1` 或既有资产。

## 状态口径与判定规则

- 本表只使用 **PASS / BLOCKED / NOT APPLICABLE**。PASS 仅指“范围内、已执行证据覆盖”的结论，不表示所有平台或真实第三方服务已验收。
- BLOCKED 表示缺少必要证据或存在明确发布阻断，不等同于已证实的代码故障。NOT APPLICABLE 表示不属于已批准的 Windows V3.0 发布范围，不能据此宣称原生能力可用。
- 代码、自动化、打包 EXE、实际安装 GUI、隔离数据演练分别记录；不把模拟 Provider 当作真实模型验收，不把本机运行当作干净 Windows VM 验收。
- 证据入口：[12-30 日报](reports/2026-12-30-daily-development-report.md)、[真实本机安装候选截图](assets/2026-12-30-rc1-tool-ui-light.png)、仓库 `tests/` 与 `dist/workspace-release-3.0.0-rc.1/SHA256SUMS.txt`。

## 当前门禁

| ID | 范围 | 状态 | 已执行证据与剩余风险 | 阻断正式发布 |
| --- | --- | --- | --- | --- |
| A-01 | Provider、受控只读工具、聊天生命周期、CAS 的自动化回归 | PASS | 最终测试兼容提交后本机串行隔离全量 **426 passed / 1 skipped / 2 warnings，313.64s**。覆盖普通/工具、同步/SSE、停止/迟到失败、重复停止、会话并发 CAS；skip 为既有条件 DPAPI 用例，warnings 为既有 Starlette/httpx 弃用和重复 OpenAPI operation id。远端首轮 Linux 5 失败已以仅测试补提交 C1 修正；feature C1 Tests run 52785272143 **success（415 passed / 12 skipped）**，Linux 多出的 skip 包含 3 个明示 Windows-only junction。 | 否（仅自动化证据） |
| A-02 | 真实 Ollama / 真实第三方模型端到端验收 | BLOCKED | 本机无可用 Ollama 命令、11434 未监听、无既有合适模型；未下载模型、未使用真实密钥或付费 API。安装候选的聊天验收使用明确标注“非真实模型”的本地确定性 HTTP 模拟端点。 | **是** |
| A-03 | R-02/R-03/R-04：密钥/错误边界、422 校验、普通设置防凭据落库 | PASS | 既有合成哨兵与全量回归继续通过；无真实 API Key。未把测试通过扩展为第三方安全认证。 | 否 |
| B-01 | AI 权限切面：仅显式授予的 `search_notes/get_note/list_tags`，默认无工具 | PASS | 最终安装 GUI 验证仅授予 `list_tags` 时服务器收到当轮工具并返回设计/阅读；发送后复位；无授权请求 `tools=[]`、无轨迹；持久化仅最终角色/文本，无 toolEvents。 | 否 |
| C-01 | R-05/R-06 既有数据完整性修复保留 | PASS | 全量包含笔记/状态 CAS 与备份完整性套件；未改 schema。最终候选安装文件完成备份恢复实测，见 C-04。 | 否 |
| C-02 | R-07 会话并发更新原子性（发现并修复） | PASS | 两个独立文件 SQLite 连接同读旧 revision 时，基线两者都成功、后写覆盖；改为 owner 单条条件 UPDATE，含 system_prompt 的 JSON 表达式保留扩展键。新套件 7 passed，复验并发仅一个成功/一个显式冲突，异常回滚不污染 Session；最终全量通过。 | 否（本轮已关闭） |
| C-03 | Windows 附件路径/越界/链接安全 | PASS | 新增 33 项隔离真实文件树/SQLite 测试：混合分隔符与大小写归一、24 类畸形路径、实际 junction、API 读/删、扫描分类。没有发现需修改的附件生产代码；外部哨兵文件未删改。Windows 33 全执行；Linux CI 明确跳过 3 个 junction 用例、其余 30 项执行通过，POSIX 大小写敏感断言修正为正确平台语义。仅 Windows 可据实际 junction 结果作保证。 | 否 |
| C-04 | R-06 打包候选备份校验、恢复与损坏拒绝 | PASS | 安装候选真实本地文件：备份含虚构笔记+附件，恢复至新目标目录后 DB、元数据、46B 附件 SHA256 一致；篡改备份侧车后 HTTP 422 `attachment_size_mismatch`，目标 DB/附件前后哈希不变、后续编辑仍在。 | 否 |
| D-01 | 安装候选真实 Windows 桌面/后端/落盘验收 | PASS | 最终重建安装包的可见 pywebview/WebView2 窗口：加载、桥能力、虚构笔记增改+持久化、搜索、深浅主题及重启、上传、原生另存为下载、模拟聊天+只读工具、停止、备份/校验、正常关窗与后端退出均实测。主题 system 与快速停止缺陷已修并重建，详见日报。 | 否（本机范围） |
| D-02 | 安装/覆盖升级/卸载保留/重装找回；V2→V3 数据与密钥兼容 | PASS | 临时 V2 `2.0.2-rc.1` 安装写入虚构笔记、附件、模拟 Provider key；覆盖 V3 后同 schema 实际无需迁移，DB/迁移行/附件/密文文件字节一致，API has_key 与重装后读回成功。最终 V3 卸载保留数据，旧应用安装目录移除后重装仍能读回；最后卸载隔离测试安装，仅保留 TEMP 虚构数据。 | 否（本机范围） |
| D-03 | 从冻结源码复建候选、版本/哈希/打包边界 | PASS | `3.0.0-rc.1` / 数值 `3.0.0.1`；onedir、onefile、便携 ZIP、Inno 安装包与 SHA256SUMS 一致；候选产物只在被忽略的 `dist/workspace-release-3.0.0-rc.1/`，不提交二进制、不包含真实用户数据；便携 ZIP 无 `.db`。 | 否 |
| D-04 | 干净 Windows VM / 独立机器验收 | BLOCKED | 本轮只有本机 TEMP 隔离安装与虚构数据，没有干净 Win10/11 VM、无 Python 独立机、无 WebView2 缺失环境实测。 | **是** |
| D-05 | Authenticode 签名与 SmartScreen 信任 | BLOCKED | 候选 EXE/安装包未签名。未购买证书、未改系统安全设置、未申请管理员权限绕过。 | **是** |
| E-01 | Android APK / iOS 原生 / Linux 安装包 / 同步 / E2EE / AI 自动写入 | NOT APPLICABLE | 不属于已批准 Windows V3.0 发布范围；本机此前探针缺 JDK/SDK/设备，仅有 Node 宿主 DataPort 契约/类型检查，不是原生验证。没有这些能力的发布声称。 | 不适用；不可宣称已交付 |
| F-01 | 依赖许可清单、发布说明与远程记录 | BLOCKED | 仓库保留 `THIRD-PARTY-NOTICES.md` 与 `licenses/` 30 个许可文件，现有清单未作独立法律审计；V3 候选未生成/上传正式发布说明、GitHub RC 或正式版。代码/文档/测试提交已普通推送，feature Linux CI 已由首轮失败修正为成功，main 经授权仅快进到测试兼容提交；实际提交/贡献见日报第 11 节。正式发布前仍需打包说明与资产冻结。 | **是（正式发布阶段）** |

## 历史门禁归并（只保留当前结论）

- **R-01（12-27，PASS）**：自定义桌面 profile 的 DB/附件/密钥目录隔离修复已验证；当前全量包含相关回归。
- **R-02/R-03/R-04（12-28，PASS）**：Provider/错误/422/settings 合成密钥边界已关闭；真实模型协议兼容仍归 A-02 BLOCKED。
- **R-05/R-06（12-29，PASS）**：笔记 revision CAS、备份附件清单/完整性/原子恢复已关闭；候选实际安装恢复见 C-04。
- **R-07（12-30，PASS）**：会话并发更新原子性本轮发现并修复。主题与快速停止是候选实际 GUI 验收新发现，已修复并重建，无新增待确认 P0/P1 代码缺陷。
- **仍不作为 PASS**：没有真实模型、干净 VM、WebView2 缺失实测或签名证书；没有创建 V3 tag/Release，也没有上传任何候选资产到 GitHub。

## 发布建议与下一步

**建议 B：暂缓 V3.0 正式发布，保留本机 RC 候选供验证。** 本地安装候选已覆盖笔记、搜索、附件、备份恢复、V2 密钥/数据兼容与受控 AI 模拟流程，自动化和打包证据显著补齐；但在 A-02、D-04、D-05 及正式发布材料完成前，不能把本机验收写成 V3.0 可公开发布。

下一阶段依次：1）在授权且已有本地模型的环境做真实 Provider 兼容/工具调用验收；2）隔离干净 Win10/11 VM 复测安装、WebView2、原生下载/关停与升级；3）决定签名与正式发布说明/资产冻结节奏；4）只有所有必要门绿灯后才 Release V3.0。若继续开发，先保留这些边界，不新增写入/同步/移动功能来替代验收。

**验收后回填（2026-12-30）**：首轮 Linux Actions 真实失败 5 项，均定位为新增测试的 Windows 大小写/`_winapi` junction/宿主 keyring 假设；生产未改，C1 `eeebada` 仅修正两测试文件并普通推送。修正后本机最终全量 426 passed，远端 feature Actions 成功（415 passed/12 skipped）。随后普通 ff-only 将 main 快进到 C1 并推送，合并的是已验证 RC 源码与测试，不是正式 V3 Release；签名仍是本地 Good/GitHub unknown_key，真实模型/干净 VM/签名等阻断未因此消失。回填文档 D `0c396fe` 因两次普通 feature push 与普通 main push 网络失败，经 Git blob/tree/parent/完整签名 commit SHA 一致校验后仅用授权 Git Data API 非强制快进；最终 Tests 两分支成功，日报与矩阵记录更正一处基线缩写及最终贡献日期归属。

---

历史状态仅通过 Git 查看：本文件在 2026-12-30 重写为当前 RC 矩阵；前几日的开发与修复事实保存在 `docs/v3/reports/2026-12-2x-daily-development-report.md`，不回写历史结果。
