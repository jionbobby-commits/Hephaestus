# Hephaestus V2.0.2-rc.1 发布候选说明

> **状态：发布候选（RC），未发布。** 没有对应的 GitHub Release，也没有公开上传的安装包。
> 当前公开稳定版仍是 [V2.0.0](https://github.com/jionbobby-commits/Hephaestus/releases/tag/v2.0.0)。
> 本文件描述候选构建内容，不构成发布承诺，也不要把候选产物当作正式稳定包分发。

## 本版主题

V2.0.2-rc.1 把 2026-12-10 的备份/恢复安全加固推进到可复验的候选包，并补上跨进程数据库锁和完整 schema 校验。
桌面版新增「备份与恢复」入口；Web 模式只能创建和校验备份，恢复需使用桌面版或 CLI。

## 主要变化

- **跨进程数据库建议锁**：正常会话、建表和备份持共享锁，恢复持独占锁；Windows 使用 `LockFileEx`，POSIX 使用 `flock`。锁文件按数据库规范化绝对路径的 SHA256 命名，默认 30 秒超时。
- **完整 schema 校验**：旧版库必须包含 `notes` 七个业务字段和 `frontend_state` 三个字段；V2 库必须包含当前全部 V2 表和列，并通过 `PRAGMA foreign_key_check`。缺列旧库不再被当作兼容。
- **manifest 边界说明**：界面只写「完整性已校验」。SHA256 能发现损坏和文件/manifest 不一致，不能证明备份来源可信；同时伪造数据库与 manifest 的攻击者仍可绕过。
- **恢复安全流程**：验证备份和 manifest → 写临时库并校验 schema → 创建当前库 `pre-restore-*.db` 安全副本 → 处理 `-wal`/`-shm` → 原子替换 → 重新校验；失败自动回滚。
- **桌面与 CLI**：桌面提供创建、校验、恢复入口；CLI 保留 `python -m app.v2.backup backup|verify|restore`。
- **版本身份**：`VERSION`、应用版本、桌面包、Windows 版本资源、PyInstaller 与 Inno Setup 统一为 `2.0.2-rc.1`；Windows 数值版本为 `2.0.2.1`。`app/release.py` 继续指向已发布的 V2.0.0，避免公开下载指向不存在的资产。

## 安装与数据

- 系统要求：Windows 10/11 x64、WebView2 Runtime；无需 Python，无需浏览器。
- 安装包为按用户安装，默认目录 `%LOCALAPPDATA%\Programs\Hephaestus`，固定 AppId，覆盖升级不删除用户数据。
- 用户数据库位于 `%LOCALAPPDATA%\Hephaestus\hephaestus.db`，在安装目录之外；卸载程序没有 `[UninstallDelete]`，默认保留数据库、附件和日志。
- 升级前建议先用应用内「备份与恢复」创建备份；恢复前确认没有第二个 Hephaestus 实例或其他程序在写同一个数据库。
- 已构建的 2.0.2-rc.1 候选包中，备份只包含 SQLite 数据库，不包含 DPAPI 密钥、日志或附件文件；manifest 无密码学签名。
- 2026-12-13 源码已把附件文件纳入同一份备份/恢复，但该增量尚未进入已构建候选包；需要重新构建并完成测试后才能作为候选产物。

## 候选产物

构建到 `dist/release-candidate/v2.0.2-rc.1/`：

| 产物 | 说明 |
| --- | --- |
| `installer/Hephaestus-Setup-2.0.2-rc.1.exe` | 简体中文 Inno Setup 安装包 |
| `Hephaestus-Portable-2.0.2-rc.1.zip` | 解压即用的便携版，顶层目录 `Hephaestus/` |
| `Hephaestus-2.0.2-rc.1-onefile.exe` | 单文件版本 |
| `onedir/Hephaestus/Hephaestus.exe` | onedir 主程序 |

四者的实际大小、SHA256、签名状态和验证结果见
[2026-12-11 V2.0.2-rc.1 验证报告](reports/2026-12-11-v2.0.2-rc-validation-report.md) 与候选目录内的 `SHA256SUMS.txt`。

## 验证状态

- 源码回归、四种候选产物的启动/备份/升级/卸载验证结果以 12-11 报告为准。
- 未在干净 Windows 虚拟机或第二台无 Python 机器上完成验收；该项标记为 NOT TESTED。
- 候选安装包、onedir EXE 和 onefile 未做 Authenticode 签名，SmartScreen 可能提示未知发布者。

## 已知限制

- manifest 无签名，完整性校验不等于来源可信。
- 跨进程锁是协作式建议锁，不能阻止不遵守协议的第三方工具直接访问 SQLite。
- 备份不包含 DPAPI 加密的 AI Provider 密钥；换机或换用户后需要重新配置。
- Web 模式不提供在线恢复，避免在服务运行中替换数据库。
- V2.0.0 与 V2.0.1 历史安装包不包含本版的应用内备份/恢复入口。

## 升级与回退

覆盖安装同一 AppId 的新版本即可升级，数据库和附件目录保持在原位置。回退到旧版本前务必先备份数据库和附件目录；
旧版本可能不认识新增的 V2 表或备份界面，但已存在的笔记数据不应被删除。发布候选阶段不建议在生产环境直接升级。
