# Hephaestus V3.0 发布就绪矩阵（2026-12-31 最终收尾）

> **结论：B — 仍有发布阻断项，保留 V3.0.0-rc.1，正式发布延期。** 本轮只做只读候选核验、真实日志写入偏差调查、最小源码保护与最终文档收尾；未重建或修改候选二进制，未创建正式 V3 Tag/Release，未上传 V3 资产，未操作用户数据库或日志。

## 状态口径

- 状态列只使用 **PASS / BLOCKED / NOT APPLICABLE**。PASS 仅指所述范围有已执行证据，不代表其他平台、真实模型或未执行的验收也已通过。
- BLOCKED 表示正式发布所需的证据或制品尚未齐备，不等于所有 BLOCKED 项都是功能故障。NOT APPLICABLE 不代表相关平台能力已经交付。
- 证据来源分为代码审查、自动化测试、模拟 Provider、本机打包实跑、历史验收记录与文档。今天没有把 12-30 的实际 GUI/安装演练重新执行，也没有读取真实日志内容。
- 详细证据：[2026-12-31 最终收尾报告](reports/2026-12-31-final-project-closeout.md)、[2026-12-30 RC.1 验收日报](reports/2026-12-30-daily-development-report.md)、[2026-12-30 安装候选截图](assets/2026-12-30-rc1-tool-ui-light.png)。

## 最终门禁

| ID | 核对项 | 状态 | 检查结论与证据边界 |
| --- | --- | --- | --- |
| R-02 | 凭据泄露边界 | PASS | 12-28 的 Provider 错误/畸形响应/异常/日志/SSE/数据库合成哨兵套件保留并随回归通过；外部错误不包含原始上游正文，真实第三方模型未验收。 |
| R-03 | 请求参数校验回显 | PASS | 422 统一安全错误结构，不返回原始输入或整段请求体；嵌套/未知字段/敏感字段的合成金丝雀测试保留。 |
| R-04 | 普通设置与 API Key 隔离 | PASS | 非专用密钥接口拒绝或忽略敏感设置，不落库、不回显；FileSecretStore 保存/更新/删除/重启读回与 has_key 回归保留。 |
| R-05 | 笔记更新 CAS | PASS | 12-29 已修复并验证双 SQLite 连接同读旧 revision 仅一成功、另一显式冲突，失败不改正文/时间/revision。 |
| R-06 | 备份附件清单与完整性 | PASS | 清单/SHA256/大小/路径校验与原子恢复已修复；12-30 安装候选真实本地恢复伪造附件成功，篡改侧车被拒绝且目标 DB/附件不变。 |
| R-07 | 对话并发更新 CAS | PASS | 12-30 修复为 owner 单条条件 UPDATE；双独立连接同 revision 仅一成功，显式 409 冲突，异常回滚不污染会话，保留 system_prompt 扩展键。 |
| C-ATT | Windows 附件路径安全 | PASS | 33 项隔离真实文件树/SQLite 测试；Windows 全执行含 junction 逃逸与外部哨兵不删改。Linux CI 明确跳过 3 个 Windows-only junction 用例，不据 POSIX 结果宣称 Windows 链接保证。 |
| D-STOP | AI 停止生成流程 | PASS | 12-30 修复 SSE 开始前的快速停止：忽略乐观本地 ID，等待真实消息 ID/支持无 ID 的停止请求，受预算约束重试；安装候选可见窗口实测停止并持久化 stopped，原有迟到响应/取消竞态修复回归通过。测试为本地模拟 Provider，不是实际第三方模型。 |
| D-GUI | 本地 Windows 桌面 GUI | PASS | 12-30 安装候选可见 pywebview/WebView2 窗口实跑：原生桥、虚构笔记增改/搜索/主题、附件上传/原生下载、受控只读工具、停止、备份与优雅关停。范围仅本机 TEMP 隔离配置；今日未重复操作真实配置，也未重建入新保护。 |
| D-INST | 安装与覆盖升级 | PASS | 同一主机 TEMP 隔离目录：静默安装/快捷方式/更新安装；V2.0.2-rc.1 到 V3 RC.1 虚构笔记、附件、模拟 Provider 密文和 has_key 读回一致，DB 字节与迁移行未变。是本地安装包演练，不是干净 VM 验收。 |
| D-UNINST | 卸载/重装数据保留 | PASS | V3 卸载仅移除隔离安装目录程序文件，TEMP 数据目录 DB/附件/密文仍在；重装后虚构笔记、附件、Provider has_key 再次读回一致。最终卸载隔离测试安装，仅保留 TEMP 虚构数据。 |
| A-REAL | 真实 Ollama/第三方模型验收 | BLOCKED | 12-31 复查无 ollama 命令、127.0.0.1:11434 未监听；未用既有真实模型、真实密钥、付费 API 或下载模型。仅协议/错误边界的确定性模拟与本地 HTTP 模拟端点证据，不能宣称真实模型端到端通过。 |
| D-CLEANVM | 干净 Win10/11 VM / 独立机 | BLOCKED | 仅有同一开发机 TEMP 隔离验收；无干净 VM、无未装 Python 的独立机证据。 |
| D-WV2 | WebView2 缺失环境 | BLOCKED | 本机检测到 WebView2 Runtime 158.0.4370.61；缺运行时中文提示/退出逻辑只有自动化模拟，没有在真实缺失 Runtime 的干净环境实跑。 |
| D-SIGN | Authenticode 与 SmartScreen 信任 | BLOCKED | RC.1 EXE/安装包未做 Authenticode 代码签名；未购买证书、未改变 Windows 安全设置。Git 的本地 SSH 提交签名是另一件事，GitHub 当前仍为 unknown_key/未验证，也不替代 EXE 签名。 |
| F-LICENSE | 许可证清单/法律边界 | BLOCKED | 仓库现有 THIRD-PARTY-NOTICES.md（4273B）与 licenses/ 30 个文件，未完成独立法律审计/项目对外许可证决策；不声称法务已通过。 |
| F-RELEASE | 正式发布说明与资产冻结 | BLOCKED | 无正式 V3 Release Notes、无 V3 Tag/Release、无上传 V3 候选资产；后冻结源码新增隔离保护未进入既有 RC.1 二进制。正式发布前需要新的受控构建和发布材料核验。 |
| S-AUTO | 自动化默认目录隔离（源码保护） | PASS | 12-31 红绿复现后新增 resolve_automation_paths：自检/headless 缺少显式 --data-dir 时在日志/数据库/后端初始化前退出 2，不接受环境变量回退；新 6 项测试通过，完整回归含全量 432 passed。正常桌面窗口默认目录不变。 |
| S-RC | 冻结 RC.1 是否已包含新隔离保护 | BLOCKED | RC.1 生产代码对应 443ec6b54f54d2cbc1cb510af90978b15af11133，早于 12-31 保护提交 f36fedfa7581156dd04ce0b421affb948b696cf3；按收尾要求未重建、未改四份产物。旧候选在自检漏写 --data-dir 时仍有默认日志回退，不能把源码已修复写成冻结候选已修复。 |
| E-PLATFORM | Android/iOS/Linux/云同步/E2EE/AI 自动写入 | NOT APPLICABLE | 不属于本轮 Windows V3.0 发布范围或明确未开放；没有这些能力的交付声明。 |

## 本轮最终核对

- **候选冻结**：四份 RC.1 文件在收尾前后重算的大小与 SHA256 逐项一致，等于 12-30 记录；未创建新版本号、未重新构建。RC.1 二进制由代码提交 443ec6b（后续 C1 eeebada 仅测试兼容，D/E 为文档回执）产生；之后新增的源码保护与文档提交不改变这些文件。
- **真实目录保护**：只读复核真实 %LOCALAPPDATA%/Hephaestus/logs/hephaestus-desktop.log 为 25744B、SHA256 f1c07962464f788c96e393443655d96e603b4624941ed4595d51a110ecd9db0f、mtime 2026-12-30T14:33:39.2549902Z；未读内容、未删除/清理/覆盖。真实 hephaestus.db 为 16384B、SHA256 441f092f52e9c1d98a6363b75460c6243d41bda49234d5a4ab0c0a946fd8c36c、mtime 2026-12-22T14:20:53.4062325Z；收尾前后一致，全程未打开真实库做 SQL/迁移/恢复/写入。
- **测试与隔离**：新隔离套件先 5 failed/1 passed，修复后 6 passed；新增套件+desktop+healthcheck 为 50 passed（41.88s）；完整 pytest 在 TEMP SQLite URL 下 432 passed / 1 skipped / 2 warnings（309.24s）。两个 warning 是既有 Starlette/httpx 弃用与重复 OpenAPI operation id；skip 为既有条件 DPAPI 用例。全量前后真实 DB/日志元数据不变、无残留 Hephaestus 进程。
- **仓库/CI**：安全保护与测试提交 f36fedf 已普通推送 feature，Tests run 52977563183 success，本地签名 Good、GitHub verification=false reason=unknown_key。随后仅文档/本矩阵提交，最终 HEAD、main/feat 同步、Actions 与当日真实贡献数由最终交付回执列明；不把未经验证的预计值写成通过。

## 最终发布建议

**保留 RC.1 作为本机候选，不创建 V3.0 正式 Tag/Release，不公开推荐为正式稳定版。** 下一轮若继续：先重建新候选以纳入自动化隔离保护并做干净 Windows（包括真实缺失 WebView2）验收；完成真实模型可用性验证；决定许可证/法律与代码签名；冻结并核验新的候选哈希/发布说明后，才重新判断是否解除 BLOCKED。不得为了日期以当前 RC.1 直接正式发布。

历史验收与修复事实在 git 历史及 12-27 至 12-30 日报中留存；本文件只维持当前最终门禁表，不回写历史结果。
