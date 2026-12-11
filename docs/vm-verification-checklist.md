# 干净 Windows 环境验证清单（V2.0.2-rc.1）

## 状态说明

本清单**尚未在干净虚拟机中执行**。开发机是已安装 Python、Git、Inno Setup 和
WebView2 Runtime 的 Windows 11 家用版，不能代表最终用户环境；本机也没有可用的
Hyper-V 管理工具、第二台测试机或 Windows Sandbox，因此没有伪造“通过”结果。

2026-12-11 只完成了候选包的**本机构建与静态/本机验证**：版本号、SHA256、安装/卸载
数据保留逻辑、WebView2 检测、应用内备份/恢复、跨进程锁和便携包内容。真实干净环境
测试仍为“待执行”，RC 候选不能标记为干净环境验收通过。

已完成的本机验证见：

- docs/release-notes-2.0.2.md
- docs/reports/2026-12-10-v2.0.2-backup-restore-hardening.md
- docs/reports/2026-12-11-v2.0.2-rc-validation-report.md

## 目标环境

- Windows 10 22H2 x64 或 Windows 11 x64，全新安装，未装 Python、Git、Node.js、
  Visual Studio、Inno Setup。
- 建议断开网络或使用快照，避免系统自动更新改变 WebView2 状态。
- 至少 4 GB 内存、2 GB 可用磁盘。
- 分别准备“已含 WebView2”和“不含 WebView2”的系统快照：
  Windows 11 通常预装 WebView2；Windows 10 新装环境更可能缺失。
- AI 用例只使用本地 Mock Provider 或本机 Ollama，不调用收费 API，不使用真实密钥。

## 准备

1. 在宿主机核对候选文件 SHA256，与候选目录的 `SHA256SUMS.txt` 一致。
2. 把以下文件复制到虚拟机：
   - Hephaestus-Setup-2.0.2-rc.1.exe
   - Hephaestus-Portable-2.0.2-rc.1.zip
   - Hephaestus-2.0.2-rc.1-onefile.exe
   - SHA256SUMS.txt
3. 在虚拟机中用 PowerShell 复核：

       Get-FileHash .\Hephaestus-Setup-2.0.2-rc.1.exe -Algorithm SHA256

   预期与候选目录 `SHA256SUMS.txt` 中该文件的记录一致；实际值以 2026-12-11 报告为准，不在清单里硬编码，避免构建更新后过期。
4. 确认系统没有 Python：

       Get-Command python, py -ErrorAction SilentlyContinue

   预期：没有任何输出。
5. 记录 WebView2 状态（同时检查 32 位和 64 位视图）：

       Get-ItemProperty 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}' -ErrorAction SilentlyContinue
       Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}' -ErrorAction SilentlyContinue
       Get-ItemProperty 'HKCU:\Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}' -ErrorAction SilentlyContinue

   记录 pv；0.0.0.0 或 0.0.0 视为缺失。

## 2026-12-05 静态复核结果（V2.0.1 历史）

> 下表是 V2.0.1 候选的历史记录。V2.0.2-rc.1 的版本号、SHA256、安装包内容和备份入口需在候选构建后按同样项目重新核对，结果写入 2026-12-11 报告；不要把 V2.0.1 的“通过”直接沿用为 V2.0.2-rc.1 的通过。

| 检查项 | 结论 | 证据 |
|---|---|---|
| 最终候选包存在 | 通过 | dist/release-candidate/v2.0.1/ |
| SHA256SUMS 匹配 | 通过 | 安装包、Portable、onefile 均校验 OK |
| 版本号 2.0.1 | 通过 | 安装包与 onefile VersionInfo；--version 输出 Hephaestus 2.0.1 |
| 安装包不内嵌真实数据库 | 通过 | [Files] 仅嵌入 onedir、docs/windows-desktop.md、VERSION；数据库位于 %LOCALAPPDATA%\Hephaestus |
| 卸载不删除用户数据库 | 通过 | installer/Hephaestus.iss 无 [UninstallDelete]；数据库在 {app} 之外 |
| 安装目录保护 | 通过 | 拒绝把安装目录设为 %LOCALAPPDATA%\Hephaestus |
| WebView2 缺失提示 | 代码审查通过 | desktop/runtime.py 检测；desktop/main.py 在导入 webview 前检查并返回 2；安装器有中文提示和官方下载页 |
| 便携包不含数据库/密钥/日志 | 通过 | ZIP 102 个条目，无 .db/.sqlite/.key/.pem/.log/token |
| 代码签名 | 未通过 | 安装包、onefile、onedir 均 NotSigned（2026-12-07 复核） |
| 干净 Windows 实机/虚拟机 | 未执行 | 本机无可用 VM 或 Sandbox |

## 基础测试用例

| 编号 | 场景 | 步骤 | 预期结果 | 实际结果 |
|---|---|---|---|---|
| VM-01 | 全新安装 | 双击安装包，使用默认目录完成安装 | 中文向导；无需管理员权限；安装成功 | 待执行 |
| VM-02 | 开始菜单 | 打开开始菜单 | 存在 Hephaestus 快捷方式，图标正确 | 待执行 |
| VM-03 | 首次启动 | 从开始菜单启动 | 独立窗口打开，标题 Hephaestus，界面中文正常 | 待执行 |
| VM-04 | 数据目录 | 查看 %LOCALAPPDATA%\Hephaestus | 生成 hephaestus.db 和 logs 目录 | 待执行 |
| VM-05 | 笔记 CRUD | 新建、编辑、收藏、搜索、删除笔记 | 操作正常，重启后结果保留 | 待执行 |
| VM-06 | 中文输入 | 用微软拼音输入中文标题和正文 | 显示、保存、再次读取均正常 | 待执行 |
| VM-07 | 关闭保存 | 编辑后立即关闭窗口 | 进程正常退出，重新打开后最后一次编辑仍在 | 待执行 |
| VM-08 | 重启应用 | 完全退出后重新启动 | 笔记、标签、主题、收藏状态保持 | 待执行 |
| VM-09 | 重启系统 | 重启 Windows 后启动应用 | 数据仍在，无需重新初始化 | 待执行 |
| VM-10 | 覆盖升级 | 从 V2.0.0 安装包升级到 V2.0.2-rc.1，保持数据库 | 程序文件更新，笔记、标签、收藏、回收站、主题不丢失 | 待执行 |
| VM-11 | 卸载保留数据 | 设置 → 应用 → 卸载 | 程序目录和快捷方式移除；%LOCALAPPDATA%\Hephaestus 保留 | 待执行 |
| VM-12 | 重装读取 | 再次安装 V2.0.2-rc.1 并启动 | 直接看到卸载前的笔记 | 待执行 |
| VM-13 | 自定义目录 | 安装到 D:\Apps\Hephaestus | 安装成功，数据仍写入 %LOCALAPPDATA%\Hephaestus | 待执行 |
| VM-14 | 桌面快捷方式 | 安装时勾选“创建桌面快捷方式” | 桌面出现快捷方式并可启动 | 待执行 |
| VM-15 | 数据目录保护 | 安装时把目录改为 %LOCALAPPDATA%\Hephaestus | 安装程序拒绝并给出中文提示 | 待执行 |
| VM-16 | 便携版 | 解压 ZIP，运行 Hephaestus\Hephaestus.exe | 无需安装即可启动，数据写入默认数据目录 | 待执行 |
| VM-17 | 单文件版 | 运行 Hephaestus-2.0.2-rc.1-onefile.exe | 启动成功；首次启动稍慢；数据持久化 | 待执行 |
| VM-18 | 移动程序 | 把便携版目录移到其他路径后启动 | 程序可启动，数据目录不变 | 待执行 |
| VM-19 | WebView2 存在 | 在含 WebView2 的系统启动 | 正常打开窗口，无错误提示 | 待执行 |
| VM-20 | WebView2 缺失 | 在无 WebView2 的系统启动，并运行 --check-runtime | 中文提示、官方下载链接、退出码 2，不崩溃；--check-runtime 返回非 0 | 待执行 |
| VM-21 | 安装前 WebView2 检测 | 无 WebView2 时运行安装包 | 安装向导中文提示并可打开官方下载页 | 待执行 |
| VM-22 | 单实例 | 应用运行时再次双击 | 不产生第二个后端；提示已有实例 | 待执行 |
| VM-23 | 端口占用 | 占用默认/自动端口后启动 | 自动改用其他空闲端口，窗口正常 | 待执行 |
| VM-24 | 日志隐私 | 写入含敏感文字的笔记，查看日志 | 日志不含笔记正文 | 待执行 |
| VM-25 | 数据库损坏 | 用损坏文件替换数据库后启动 | 给出错误提示，不静默重建或删除原文件 | 待执行 |
| VM-26 | 无 Python 确认 | 全程不安装 Python | 所有功能正常 | 待执行 |

## V2.0.2-rc.1 专项用例：AI

AI 用例只允许本机 Mock Provider 或本机 Ollama。若测试机没有 Ollama，应使用仓库测试
工具启动本地 Mock SSE 服务，不填写真实 API Key，不产生费用。

| 编号 | 场景 | 步骤 | 预期结果 | 实际结果 |
|---|---|---|---|---|
| VM-AI-01 | Provider 配置 | 新建 Ollama 或 OpenAI 兼容 Provider，填写本地地址；重启应用 | 配置保留；密钥不以明文写入数据库或日志；无效地址有明确错误 | 待执行 |
| VM-AI-02 | 流式聊天 | 发送一条消息，观察逐段输出 | 流式显示，完成后消息落库；无重复消息 | 待执行 |
| VM-AI-03 | 停止与重新生成 | 生成中点击停止，再点击重新生成 | 停止及时；不产生重复回答；重新生成结果替换当前回答而非叠加 | 待执行 |
| VM-AI-04 | 生成中关闭窗口 | 流式生成时直接关闭窗口，重新打开会话 | 进程安全退出；重新打开后会话和已生成内容可恢复，无半写坏数据 | 待执行 |
| VM-AI-05 | Provider 离线/异常 | 停掉本地 Provider，或返回异常 SSE | 显示清晰错误；不崩溃、不静默丢消息；恢复后可继续 | 待执行 |
| VM-AI-06 | 会话隔离 | 创建两个会话，分别发送消息 | 消息、状态、停止操作互不串扰 | 待执行 |

## V2.0.2-rc.1 专项用例：数据库备份与恢复

V2.0.2-rc.1 的桌面包包含「备份与恢复」入口；Web 模式只能创建/校验，恢复使用 CLI 或桌面版。
以下用例使用干净环境中的临时笔记库，任何步骤都不得操作真实用户数据库。

| 编号 | 场景 | 步骤 | 预期结果 | 实际结果 |
|---|---|---|---|---|
| VM-BK-01 | 桌面创建与校验 | 新建测试笔记，打开「备份与恢复」创建备份，再点校验 | 生成 `.db` 和 `.db.manifest.json`；完整性校验通过；界面只宣称“完整性已校验” | 待执行 |
| VM-BK-02 | 桌面恢复 | 修改笔记后恢复刚创建的备份，确认 `RESTORE` | 恢复前生成 `pre-restore-*.db`；恢复后笔记回到备份时内容；页面重新加载 | 待执行 |
| VM-BK-03 | CLI 备份/恢复 | 对临时库执行 `python -m app.v2.backup backup|verify|restore` | CLI 输出 JSON；备份、校验、恢复结果一致；不写入真实库 | 待执行 |
| VM-BK-04 | 跨进程锁 | 一个进程持共享锁时，另一进程执行恢复 | 恢复在超时内被拒绝并返回 `database_locked`；目标库 SHA256 不变；释放锁后可恢复 | 待执行 |
| VM-BK-05 | 损坏与篡改拒绝 | 修改备份文件或 manifest，再执行 verify/restore | SHA256 不匹配或 SQLite 完整性失败被拒绝；目标库不变 | 待执行 |
| VM-BK-06 | WAL/sidecar 恢复 | 用 WAL 模式数据库生成备份，再恢复到有 `-wal`/`-shm` 的目标 | 旧 sidecar 不残留；恢复后的库可读且数据一致 | 待执行 |
| VM-BK-07 | 升级/重装保留 | 从 V2.0.0 升级到 V2.0.2-rc.1，卸载后重装 | 笔记、标签、收藏、回收站和主题保留；应用内备份入口可用 | 待执行 |

## 命令行辅助验证

在虚拟机中运行：

    & "$env:LOCALAPPDATA\Programs\Hephaestus\Hephaestus.exe" --version
    & "$env:LOCALAPPDATA\Programs\Hephaestus\Hephaestus.exe" --check-runtime runtime.json
    & "$env:LOCALAPPDATA\Programs\Hephaestus\Hephaestus.exe" --self-test selftest.json --data-dir "$env:TEMP\heph-vm-data"

预期：版本输出 Hephaestus 2.0.2-rc.1；--check-runtime 输出 JSON 并在有 WebView2 时返回 0；
--self-test 报告 ok、health、frozen 为 true，并包含 webview2 字段。把 JSON 文件和
截图一并归档。

## 验收标准

- VM-01 至 VM-26 全部通过。
- VM-20、VM-21 在无 WebView2 快照中通过；若系统无法移除 WebView2，
  至少验证提示文案和 --check-runtime 返回码，并在报告中注明限制。
- VM-AI-01 至 VM-AI-06 全部通过；只使用本地 Mock Provider 或本机 Ollama。
- VM-BK-01 至 VM-BK-07 全部执行；损坏/篡改必须被拒绝，锁竞争必须被明确拒绝并保持目标库不变，不得把“未阻止”或“未执行”写成通过。
- 卸载后用户数据库仍存在，重装后能读取旧笔记。
- 全程未安装 Python 或开发工具。
- 任何失败项记录截图、日志路径和复现步骤，不修改测试结论。

## 结果记录

执行人：____________  日期：____________
虚拟机软件/版本：____________  系统版本：____________
WebView2 版本（如有）：____________
安装包 SHA256 是否一致：____________
基础用例通过项：____ / 26
AI 用例通过项：____ / 6
备份/恢复用例通过项：____ / 7
失败项及说明：________________________________________________

## 当前结论（2026-12-11）

- 本机构建与源码回归：完成，结果见 docs/reports/2026-12-11-v2.0.2-rc-validation-report.md。
- 候选包 SHA256：构建后以候选目录 SHA256SUMS.txt 为准；安装包、onefile、onedir 仍未签名。
- 真实干净环境测试：**未执行（NOT TESTED）**。
- 原因：当前机器没有可用的干净 Windows 虚拟机、Windows Sandbox 或第二台测试机；未启用系统组件，也未伪造结果。
- 因此 V2.0.2-rc.1 **不能**仅凭本清单标记为“干净环境验收通过”。
