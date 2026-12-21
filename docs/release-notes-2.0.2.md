# Hephaestus V2.0.2-rc.1 修复候选发布说明（2026-12-21）

> **预发布候选，不是正式版。** 公开稳定下载仍为 **V2.0.0**。GitHub `v2.0.2-rc.1` Pre-release 原本已存在；本轮更新其同名安装包、便携版、单文件版、校验文件与本说明。没有创建正式版，也没有修改 V2.0.0、v1.3.0 等历史 Release 资产。

## 本轮修复

- **Windows 打包版附件下载。** 原因是 pywebview 的 WebView2 下载桥接默认未启用保存，默认处理器会取消 blob 下载，界面虽然显示下载反馈，文件却没有写到所选位置。桌面入口现已在创建窗口前启用 `webview.settings["ALLOW_DOWNLOADS"] = True`。
- 以真实打包 EXE 重新验收：点击附件下载后出现 Windows 原生“另存为”，保存到独立测试目录，随后核对文件内容/大小/SHA256 与上传源一致，实际落盘。对应下载不需要临时的浏览器调试下载覆盖。
- 保持版本号 `2.0.2-rc.1`、版本资源 `2.0.2.1` 与稳定版元数据不变；基于现有 main 的 `474e786` 工作树重建 onedir、onefile 与 Inno Setup 安装包，重新生成便携 ZIP、校验和及发布说明。未把候选或开发版本号写入稳定版入口。

## 下载与校验（自 v2.0.2-rc.1 Pre-release 下载）

| 资产 | 大小（字节） | SHA256 |
|---|---:|---|
| `Hephaestus-Setup-2.0.2-rc.1.exe` | 22,892,592 | `160c498504f24314be0a1294689f682428ac2031627cb0b127f552c080c8d119` |
| `Hephaestus-Portable-2.0.2-rc.1.zip` | 24,667,721 | `c2705a3d71d9ac092b41414137dfd8f40dcee0b87feb098f7a4adb18ed8aff34` |
| `Hephaestus-2.0.2-rc.1-onefile.exe` | 24,773,184 | `ba0a3cd4920c0489443a93fe6f87b1a7dac02977816997abc7eb9ebeea226ea0` |
| 便携版解压后的 `Hephaestus/Hephaestus.exe`（onedir） | 12,390,376 | `841a29b733d56f044df50ffd7148c2266d6a7a9dbcfb2425cac7bded53e82308` |

`SHA256SUMS.txt` 同时列出安装包、便携 ZIP、单文件 EXE 和便携 ZIP 内的 onedir EXE。安装包内安装出的 `Hephaestus.exe` 与该 onedir EXE SHA256 相同；安装包不应与单文件 EXE 的哈希混为一谈。以上是 2026-12-21 重建产物，旧候选的哈希与“安装后等于单文件”的描述已过时。

## 本机真实打包验收摘要

- **真实窗口与原生桥接**：使用重建后的单文件 EXE、独立临时数据目录与虚构笔记启动。窗口正常加载，`window.pywebview.api` 可用，原生 `capability_token` 往返成功；关闭主窗口后前端状态写入、窗口销毁、后端停止，进程干净退出。
- **工作台**：实际输入创建/编辑/保存笔记，搜索验证多词 AND、命中高亮、无结果提示及 Enter 打开；深浅主题切换和状态持久化；保存后的笔记在关闭重开后仍在。
- **附件与导出**：经原生桥接在编辑区上传虚构附件，核对独立目录实际文件；用默认原生“另存为”下载到测试目录并核对内容/哈希；批量导出 ZIP 经原生保存对话框写出，已核对压缩包可读、包含预期正文/JSON 元数据，附件字节落盘。没有上传或导出真实用户笔记。
- **安装、升级、卸载**：完整测试在独立安装目录驱动真实 Inno Setup 安装包，覆盖首次静默安装、启动后新建笔记、开始菜单快捷方式、覆盖升级、卸载保留数据、重装读取旧笔记；安装后 EXE 与重建 onedir EXE 哈希一致。额外完成 V2.0.0 → 当前候选的覆盖升级数据保留验证。
- **真实用户库保护**：验收全程仅只读核对 `%LOCALAPPDATA%\Hephaestus\hephaestus.db` 的大小与 SHA256，不迁移、不恢复、不写入或删除真实数据。本轮开始前实测 SHA256 为 `B2B6BF7FE2E0A9098D5DADD3D4DFE24FFA4EF8F7F94D58CCDFBF6397275E23B2`（16,384 字节）；该值与更早文档中的 `e16595…` 不同，差异在本轮任何写入前已存在。完整结果与最终只读复核见[本轮验收报告](https://github.com/jionbobby-commits/Hephaestus/blob/main/docs/reports/2026-12-21-v2.0.2-rc.1-windows-acceptance.md)。
- **自动化回归**：完整 Python pytest 为 **221 passed, 1 skipped, 2 warnings，240.97 秒**；唯一 skip 是 Windows 上按条件跳过的无 DPAPI 负向测试（Windows 正常存在 DPAPI），不是本轮新增的跳过。Node 前端单元 **18 passed / 0 failed**，TypeScript typecheck 退出 0，移动端契约 **6 passed / 0 failed**；Python 语法编译与 4 个前端脚本语法检查通过。ZIP 结构、CRC、118 个条目、路径安全性（无绝对路径/`..`）与未包含 `.db` 已检查；“ZIP 安全专项”仍不等于已完成。

## 安装、升级与恢复建议

1. 优先从 Release 下载安装包并先核对 SHA256。安装程序检测 WebView2 Runtime，缺失时给出中文提示和微软官方下载入口；默认按用户安装到 `%LOCALAPPDATA%\Programs\Hephaestus`，不需要 Python。
2. 覆盖升级前先备份或退出正在编辑的窗口。安装目录与数据目录分离，升级不重建或清空用户数据库；本轮已在独立环境验证覆盖安装及 V2.0.0 → 当前候选的数据保留。
3. 卸载默认保留 `%LOCALAPPDATA%\Hephaestus` 中的数据库、附件与日志。需要回退旧版前先备份；不要用源码构建或临时测试数据目录替代真实数据目录做试验。
4. 便携版解压到任意可写目录运行；默认仍使用 `%LOCALAPPDATA%\Hephaestus` 保存数据，可用 `--data-dir` 或 `HEPHAESTUS_DATA_DIR` 指定独立目录。

## 仍存限制

- 本版本是预发布修复候选，未在无 Python、无开发工具的干净 Windows 10/11 虚拟机上复测，也未在真正缺少 WebView2 的机器上重放安装引导；本机通过不等于独立环境通过。
- 构建仍未代码签名，SmartScreen 可能提示未知发布者；没有购买证书或更改系统安全设置。
- 本轮实机验证了上传、默认下载成功保存、导出与关键交互；没有把 Phase E 的隔离清理、恢复、到期删除等破坏性维护流程当作真机验收项，也没有对真实用户数据执行任何维护。
- 附件下载入口的界面反馈发生在原生“另存为”返回前；本轮只证明了成功保存路径，没有声称用户取消对话框后的提示状态已验收。
- ZIP 已验证结构/完整性/内容，但恶意归档等 ZIP 安全专项尚未验收；跨平台原生壳、代码签名与正式稳定发布均不在本轮授权范围。

## 反馈

问题与复现信息请提交到 [GitHub Issues](https://github.com/jionbobby-commits/Hephaestus/issues)。请勿附带真实笔记、附件、密钥、token 或 Cookie；用独立测试目录与虚构数据复现。
