# Hephaestus V3.0｜2026-12-31 最终项目收尾报告

> **最终结论：B — 保留本机 V3.0.0-rc.1 候选，正式发布延期。** 本轮完成候选产物冻结核验、真实用户日志写入偏差的根因调查、自动化入口隔离保护及最终文档；没有重新构建或改动候选文件，没有创建正式 V3 Tag/Release，没有删除或清理真实日志或数据库。项目收尾不等于正式发布。

## 1. V3 项目阶段性成果

- 在既有 Windows 本地优先知识工作台上形成可运行、可打包、可隔离验收的 V3.0 RC.1：FastAPI + SQLite + pywebview/WebView2，原前端保留，本地数据与配置文件分离，支持笔记、搜索、附件、备份/恢复与导出。
- AI 从普通聊天扩展到显式、逐轮授权的受控只读工具调用（search_notes / get_note / list_tags）；默认无工具、无写入工具、无附件内容读取。覆盖 OpenAI-compatible 与 Ollama 原生协议形状，处理多轮/多调用、预算、异常响应、取消、迟到响应与并发终端状态；真实 Ollama 兼容仍未实测。
- 发布可靠性方面，前几轮关闭了 R-02 凭据错误边界、R-03 校验回显、R-04 设置密钥隔离、R-05 笔记 CAS、R-06 备份附件完整性、R-07 对话 CAS；12-30 实际安装验收又修复系统主题首击无效与 SSE 开始前停止无效。Windows 附件路径安全通过隔离文件树验证。
- 候选具备 SHA256、安装/覆盖升级/卸载保留/重装读回、模拟 Provider 可见 GUI、恢复与损坏拒绝的本机证据。它仍是有明确未完成验收的候选，不是已签名的正式稳定发布。

## 2. RC.1 候选产物及哈希

路径前缀为 D:/Users/Bobby-Zhang/Documents/Hephaestus/dist/workspace-release-3.0.0-rc.1/；仅本地忽略目录，未提交到 Git、未上传到 GitHub Release。2026-12-31 收尾开始与测试后重新计算，大小/SHA256 与 12-30 日报逐项一致。

| 候选文件 | 字节数 | SHA256（小写） |
| --- | ---: | --- |
| installer/Hephaestus-Setup-3.0.0-rc.1.exe | 22935777 | ecbe76574d544ab3d34a450a219a4799f5f2c15148bcec570c99d612218ae108 |
| Hephaestus-Portable-3.0.0-rc.1.zip | 24636459 | 2431eb634d33ddededa1dbc992a89dd71564df212f8324229a5b114669d51136 |
| Hephaestus-3.0.0-rc.1-onefile.exe | 24817657 | 1de8bfbfecc90adae7f1041e674ecc5896973a3b7aef32923a1e0086b31f8b8d |
| onedir/Hephaestus/Hephaestus.exe | 12429626 | a50c56c7b6ffe2f9c4392cf73217f80c70f966b883daaacb2e6c2dc2bf9ea189 |

- 候选版本为 3.0.0-rc.1（Windows 数值版本 3.0.0.1），未签名。产生这些二进制及打包配置的生产代码提交是 **443ec6b54f54d2cbc1cb510af90978b15af11133**；其后 eeebadaac9ee7abb5f9a738f3da787fd8a8621e6 只修平台/密钥测试夹具，文档回执不改候选。
- 本轮未改版本号、未重构建、未改任何 RC.1 文件；基线、全量回归、静态检查后四份哈希均未变化。新隔离保护是冻结后的源码提交，**没有进入当前 RC.1 二进制**。

## 3. 测试结果

本节全部是本轮 2026-12-31 实际执行；历史验收入口不等同于今天又跑过 GUI。

| 检查 | 实际结果 |
| --- | --- |
| 新隔离回归（修复前） | tests/test_desktop_automation_isolation.py：**5 failed / 1 passed，10.80s**。合成 LOCALAPPDATA 下，漏写 --data-dir 的 selftest 返回 0、创建目录/日志/数据库并启动后端；headless 同样返回 0；继承环境变量也被接受并初始化；两个直接函数边界测试触发了日志/后端调用。唯一通过的是“显式临时目录且忽略继承覆盖”的对照。 |
| 新隔离回归（修复后） | **6 passed，5.07s**。缺失路径在日志/准备环境/后端之前返回 2；自检报告 ok=false/code=explicit_data_dir_required，db/log=null；继承变量不冒充显式参数；显式 TEMP 配置健康并只写选中目录。 |
| 定向桌面回归 | test_desktop_automation_isolation.py + test_desktop.py + test_healthcheck.py：**50 passed，41.88s**。正常窗口默认配置在合成环境中的既有测试保留通过，无旧行为回归。 |
| 完整 pytest | 用隔离的 HEPHAESTUS_DATABASE_URL 指向 TEMP 的新 SQLite 文件，项目 .venv 下 python -m pytest -q：**432 passed / 1 skipped / 2 warnings，309.24s**。较 12-30 的 426 passed 增加 6 项隔离保护；无删除/弱化/跳过既有测试。 |
| 跳过与警告 | skip 是既有 DPAPI 可用条件下的条件用例；warning 是既有 Starlette/httpx/testclient 弃用提示和 app/v2/api.py export_notes 重复 OpenAPI operation id（本次报 export_notes_api_v2_exports_notes_head）。不影响本轮通过结论，未伪装为零 warning。 |
| 编译与语法 | python -m compileall -q app desktop tests exit 0；Node 24.22.3 --check 检查 static/chat.js、dataport.js、note-search.js、script.js、theme.js 全部 exit 0。 |
| 前端/移动宿主 | Node 前端测试 chat/dataport/note-search/theme **28 pass / 0 fail**；移动端既有 Node 宿主 DataPort 契约 **6 pass / 0 fail**、TypeScript tsc --noEmit exit 0。只是宿主契约，不是 Android/iOS 原生验收。 |
| 差异/凭据扫描 | git diff --check 通过；暂存代码与测试的常见令牌/私钥样式扫描 0 命中；没有真实数据、日志内容、密钥、Token、Cookie 进入提交。 |

隔离确认：完整回归与静态检查结束后只读重算真实日志/数据库元数据，均与收尾开始快照相同；没有残留 Hephaestus 进程。测试只使用 TEMP 的虚构配置/SQLite；没有重新安装到真实用户配置，也没有为了复测读取真实笔记/日志正文。

## 4. Windows 实际验收范围

以下为 2026-12-30 已执行、证据保留的安装候选实际 Windows 本机验收，不是今天新增重跑：

- 安装重建后的 3.0.0-rc.1 到同一主机独立 TEMP 目录，从该安装启动真实可见 pywebview/WebView2 窗口，连接本机 FastAPI 后端，加载 Hephaestus 工作台，原生桥 capability_token 可达。
- 使用虚构笔记验证创建、编辑、保存、关键词搜索、深浅主题切换与 persisted 状态。附件上传后核对隔离 data/attachments 落盘与 SHA256，执行实际原生“另存为”下载并核对字节一致。
- 使用明确标注“验收模拟端点（非真实模型）”的本地确定性 HTTP 模拟端点验证聊天、显式授予 list_tags、工具进度、结果、无授权无工具、快速停止与状态持久化。不是 Ollama 或第三方模型验收；没有真实 Provider 密钥。
- 对同一候选执行备份校验与实际恢复到新 TEMP 目标，核对 DB、元数据、附件 SHA256；篡改复制备份的侧车后 HTTP 422 attachment_size_mismatch，目标 DB/附件未变。正常关窗后主进程 exit 0、日志含关闭/停止标记、后端退出。

**未覆盖**：真实第三方模型、干净 Windows VM/独立机、实际缺失 WebView2 Runtime 的机器、Authenticode 受信任签名、新隔离保护进入候选后的 GUI。今天没有重新进行 UI 操作或触碰真实用户配置。

## 5. 升级与卸载验证

- 12-30 在 TEMP 隔离安装 V2.0.2-rc.1，实际启动并写入虚构笔记、48B 虚构附件与一个模拟 Provider 密文；关闭 V2 后覆盖安装 V3.0.0-rc.1。同 schema 无需迁移：SQLite 文件 122880B、哈希 a70ddf1d4490869ddaabc972bd1cd83ac193fdae761d5be72b2e5a68ec1271c4 与迁移行在升级前后相同，笔记正文/分类/revision 保留。
- V3 下附件 API 下载得到相同 48B 与 SHA256 51c7279e786d36ee5832ec31fe6aa6ff24e84407327035fbd1628b76339e7278；Provider 列表显示同一模拟 Provider 且 has_key=true，不返回密钥；隔离密钥文件字节未变，数据库没有模拟明文。成功启动后正常退出。
- 卸载隔离 V3 仅移除应用安装目录/快捷方式；TEMP 数据目录 DB、附件、密文文件哈希保持不变。重装 V3 后再次读回相同虚构笔记、附件、Provider has_key。本轮完整回归中的现有 installer/升级/卸载测试也使用 TEMP，均随 432 passed 通过；没有执行或模拟对真实用户应用的卸载。

## 6. 真实模型验证缺口

**BLOCKED。** 2026-12-31 复查未找到 ollama 命令，127.0.0.1:11434 无连接；此前已确认没有既有可用本地模型。本轮没有下载任何大模型、没有真实第三方 API Key、没有付费接口。我们实际验证的是协议形状/序列化/错误边界/预算/取消的确定性假传输、本地 HTTP 模拟端点和真实本地桌面到该 mock 的集成；它们不能证明真实 Ollama 或第三方响应的模型端到端兼容。该缺口独立阻断正式发布。

## 7. 干净 Windows 验收缺口

**BLOCKED。** 实际 GUI、恢复、升级、卸载证据均来自同一 Windows 开发机的 TEMP 隔离数据目录，不是干净 Win10/11 VM，也不是未装 Python 的独立机器。本机读取到 WebView2 Runtime 158.0.4370.61；WebView2 缺失提示路径有代码/模拟测试，但没有在真实缺少该 Runtime 的干净环境执行。没有用静态检查或本机结果冒充这些环境已通过。

## 8. 代码签名缺口

**BLOCKED。** RC.1 的 EXE、onefile 与安装包没有 Authenticode 签名，SmartScreen 信任未建立。本机没有购买代码签名证书或修改 Windows 安全策略。Git 提交使用既有本地 SSH 密钥签名（本地显示 Good signature），但 GitHub 对 f36fedf 的 API 验证仍为 verified=false、reason=unknown_key；它不是安装包签名，也不把 GitHub 未验证伪报为已认证。

## 9. 真实日志写入偏差及处理结果

### 事实与只读证据

- 2026-12-30 的一次早期候选默认配置自检没有提供 --data-dir，向真实用户目录的既有桌面日志追加启动记录。只读元数据：%LOCALAPPDATA%/Hephaestus/logs/hephaestus-desktop.log，**25744 字节，SHA256 f1c07962464f788c96e393443655d96e603b4624941ed4595d51a110ecd9db0f，mtime 2026-12-30T14:33:39.2549902Z**。本轮没有读取/输出/上传日志内容，没有删除、清理、回滚或覆盖。
- 同轮及本轮开始/全量测试后只读核对真实 hephaestus.db：**16384 字节，SHA256 441f092f52e9c1d98a6363b75460c6243d41bda49234d5a4ab0c0a946fd8c36c，mtime 2026-12-22T14:20:53.4062325Z**。元数据不变；没有打开真实库写入、迁移、恢复或清理附件。

### 根因

- 12-30 候选入口的 --data-dir 默认 None；自检 run_self_test 与无窗口 run_headless 直接 resolve_paths(args.data_dir)。resolve_paths(None) 走 _default_root：优先继承 HEPHAESTUS_DATA_DIR，否则 LOCALAPPDATA/Hephaestus，最后 home 下默认；没有任何“自动化不得走默认目录”的边界。
- run_self_test 在调用 prepare_environment 前就 setup_logging(paths.log_file)，因此只要漏写 --data-dir，日志已可能在真实目录创建/追加；随后 prepare_environment 还创建目录、配置 DB/附件/密钥并初始化后端。run_headless 同样缺保护。正常窗口使用默认用户目录是预期行为，但自动化/自检不能继承该默认。

### 红绿复现与最小修复

- 只在 pytest 临时目录构造虚构 LOCALAPPDATA，清除可能继承的 HEPHAESTUS_*；用旧代码运行新增测试：5 failed/1 passed（见 §3）。旧 selftest/headless 返回 0，在虚构“用户目录”实际创建 logs、hephaestus.db 等并 bootstrap；继承变量也被当作可用回退。没有把真实日志作为复现目标。
- 源码提交 **f36fedfa7581156dd04ce0b421affb948b696cf3** 在 desktop/paths.py 新增 resolve_automation_paths(root)：只接受非空显式参数，不调用 _default_root；缺参抛明确异常。desktop/main.py 的 run_self_test/run_headless 在任何日志、目录、DB、后端动作之前调用该 guard；缺参返回 2，稳定错误 code=explicit_data_dir_required，自检只把失败诊断写到调用者明确给出的 REPORT，不初始化日志。帮助文字与 docs/windows-desktop.md 同步说明。正常窗口启动仍按原契约使用默认配置，未改变 UI/业务。
- 验证结果：新增 6 项全部通过（含子进程缺参/环境回退/直接函数边界/显式 TEMP 正例）；定向 50 passed、全量 432 passed。收尾开始及完整回归结束后的真实日志 SHA/大小/mtime 与 DB 元数据一致；红测只在合成 LOCALAPPDATA 的临时目录进行。本轮没有再向已保护入口省略 --data-dir 运行真实程序，也没有以日志恢复到旧大小为目标。
- **剩余安全边界**：该保护只在冻结后的源码中；现有 RC.1 二进制仍是旧行为，按本轮要求未重建/未修改。新候选/未来发布必须纳入此提交并重验，不能把当前 RC.1 自检漏参说成已修复。

## 10. GitHub 和 CI 状态

- 开发起点：仓库 D:/Users/Bobby-Zhang/Documents/Hephaestus，分支 feat/v3-release-rc-20261230，工作区干净；HEAD=origin/feature=main=origin/main=**89c87be49325ed10ba114af63aee30661bcf3ea4**。GitHub API 核实 feature/main 同名 refs 同为该 SHA；未创建新的 V3 tag（v3 matching-refs 空）。
- 本轮安全保护提交 **f36fedfa7581156dd04ce0b421affb948b696cf3**，父 89c87be，作者/提交者 Bobby Zhang <jionbobby@gmail.com>，真实时间 2026-12-31T21:59:16+08:00，subject “fix(desktop): require explicit temp profile for automation”。修改 desktop/main.py、desktop/paths.py、docs/windows-desktop.md，新增 tests/test_desktop_automation_isolation.py（4 文件 +209/-10）。本地 SSH 签名 Good。普通 git push origin feat/v3-release-rc-20261230 成功，远端 feature SHA 精确一致；GitHub API author/committer=jionbobby-commits、verification=false/unknown_key。
- 该提交触发的 GitHub Actions Tests **run 52977563183**（job 164028519803，名 test）completed/success，updated 2026-12-31T14:01:07Z。地址 https://github.com/jionbobby-commits/Hephaestus/actions/runs/52977563183 。此前 main 的 Tests/Windows Build Validation 和 C1 测试兼容修正的成功记录保留在 12-30 文档，不把它们写成今天重新跑的结果。
- 当日贡献基于 GraphQL 实际日历读取：推送安全保护前今日计数 2（restricted=0，均来自已有文档提交）。只推 feature 后尚未变化；只有进入默认分支后才按 GitHub 真实日历体现。本次正式收尾提交及最终 main/Actions/贡献数在交付回执给出，未预设“已点亮”或伪造贡献。
- **文档提交实测回执（提交后回填）**：本报告与 release-readiness.md 的文档提交为 **73a6830a4eb20d54658abb881d6cb98415447e00**，父 f36fedf，作者/提交者 Bobby Zhang <jionbobby@gmail.com>，实际时间 2026-12-31T22:05:24+08:00，subject “docs(v3): record frozen RC closeout and automation isolation fix”，本地 SSH 签名 Good。普通推送 feature 成功；feature Tests run **52978474194** success（updated 14:07:10Z），随后普通 fast-forward main 并普通推送成功，main Tests run **52978823491** success（updated 14:09:23Z，job 164032654972）。API 核实 feature/main refs 均为该 SHA，author/committer=jionbobby-commits，GitHub verification=false/unknown_key。该推送仅改文档，按 windows-build-validation.yml 的 build/**、installer/** 路径过滤不触发 Windows Build Validation；不把未触发的运行列为通过，也不把它当今日新构建。
- 同日 GraphQL 实测贡献：安全保护 F 合入前今日计数 2；G 进入 main 后今日 **4**，restricted=0。增加的 2 条对应实际进入默认分支的代码保护提交与文档提交，未为贡献制造空提交。本节以上证据来自本报告 G 提交后的只读 API 查询；随后仅回填这些结果的收据提交不改变代码、候选或发布结论。
- 本报告和更新后的 release-readiness.md 是安全保护提交之后的文档提交；不含候选二进制、真实日志/DB、密钥或临时脚本。没有 force push、reset、clean、rebase、历史重写或空提交。

## 11. V2 资产保护情况

- GitHub API 在收尾读取的实际 Release 列表仍只有 v2.0.2-rc.1（ID 489781221，prerelease=true/draft=false）、v2.0.0（ID 462240213）、v1.3.0（ID 454393314）；无 V3 Release。
- v2.0.2-rc.1 现存 5 个资产保持：安装包 22892592B / sha256 160c498504f24314be0a1294689f682428ac2031627cb0b127f552c080c8d119，便携 24667721B / c2705a3d71d9ac092b41414137dfd8f40dcee0b87feb098f7a4adb18ed8aff34，onefile 24773184B / ba0a3cd4920c0489443a93fe6f87b1a7dac02977816997abc7eb9ebeea226ea0，release-notes.md 6697B / 42167b51bbf14c95f4b6ea46e691579b8133ff719de27d8b4da720dc4faba8e6，SHA256SUMS.txt 391B / 92cbf612dfa8c8542c96188eadf53d3a063320cd702164301f04f2ca841db6b2。
- v2.0.0 的 4 个资产保持：Setup 22645118B / d8cb302e652eb40915fd960e1ff52586e4bf260d4a78720407b61f552badc4f7，Portable 24347230B / 6aea8d945e933251e60706fb2b23bd4ce3d0d34b2e60eb0dd882fc3684df76bf，onefile 24527279B / 134d3939ac9a136c1b9392f99a68e400ef84c4ece8b1d8c8f3bafca0e21b2a0c，SHA256SUMS.txt 410B / b626b913ddd02e9a3916f44c338fa79c006fdb8f7a7d583ad7e00864d43db93b。v1.3.0 ID/四个资产亦保持。
- 在 G 合入 main 后再次读取 GitHub Releases API（分页 per_page=100）：仍仅 v2.0.2-rc.1、v2.0.0、v1.3.0 三项，ID/名称/大小/SHA256 digest 与收尾基线逐项相同；v1.3.0 的 4 个资产及 digest 也保留。v3 tags 查询仍为空，无正式 V3 Tag/Release。本轮只推 feature 与 docs/main，不调用任何 release/assets 修改接口，未重建或上传候选。

## 12. 最终发布结论

**B — 仍有发布阻断项，保留 RC.1，正式发布延期。** 理由：A-REAL 真实模型验收 BLOCKED；D-CLEANVM 干净 Windows/独立机 BLOCKED；D-WV2 真实缺失 Runtime 环境 BLOCKED；D-SIGN 签名 BLOCKED；F-LICENSE 法务/许可证边界 BLOCKED；F-RELEASE 正式发布材料和受控新构建未齐。此外，本轮源码已加自动化隔离保护并通过红绿回归，但冻结 RC.1 不含它（S-RC BLOCKED），不能宣称冻结制品已经修复或立即作为正式版发布。已经通过的本机候选成果保留，不被项目收尾/日期压力降格成正式发布。

## 13. 后续工作优先级

1. **先保持冻结与安全**：保留当前四份候选原状，不清理真实日志来掩盖偏差；授权新构建时让新候选包含 f36fedf 隔离 guard，重跑自检/全量及隔离安装，把新哈希与旧 RC.1 分清。
2. **真实模型验收**：在授权且已有本地模型的机器验证 Ollama 原生工具/tool_name 多轮与错误边界；若要第三方，另获凭据/费用授权，使用虚构数据。
3. **干净 Windows 验收**：在干净 Win10/11 VM 或不含 Python 的独立机验证安装/启动/升级/卸载保留；单独覆盖真实无 WebView2 Runtime 的提示与安全退出。
4. **发布信任与法务**：决定并完成 Authenticode 签名、SmartScreen 评估；完成许可证/第三方声明独立审查、项目许可证决策与正式 Release Notes。
5. 上述门禁均以新证据转 PASS 后才考虑冻结新候选并创建正式 V3 Tag/Release；否则继续保留候选/预发布阶段，不压缩验收标准。
