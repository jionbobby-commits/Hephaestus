# Hephaestus V2.0.1 发布候选说明

日期：2026-12-04

状态：**发布候选（Release Candidate），尚未正式发布**

上一稳定版：V2.0.0（2026-11-29）

## 本版本是什么

V2.0.1 是稳定性、安全与文档修订，不改变产品范围，不修改数据库 schema，也不自动迁移真实用户数据库。重点包括：会话锁生命周期、CSP 与安全响应头、Markdown 链接安全、AI 流式异常处理、SQLite 在线备份与受控恢复、数据库 503 错误边界、桌面启动预检，以及 Windows 稳定性回归。

## 版本号

- 应用、桌面端、Windows 文件版本、安装程序和测试断言统一为 **2.0.1**。
- 公开下载清单 app/release.py 仍指向已发布的 **V2.0.0**，避免在 V2.0.1 Release 创建前把网页下载按钮指向不存在的资产。
- FastAPI 应用版本改为读取 app/version.py 的 APP_VERSION。

## 候选产物

候选文件位于仓库的 dist/release-candidate/v2.0.1/，不覆盖 V2.0.0 发布资产，也不代表已经上传 GitHub。

| 文件 | 大小（字节） | SHA256 |
|---|---:|---|
| Hephaestus-Setup-2.0.1.exe | 22,648,672 | 77e8aa79d5f94e11c2c3f6cbab1bb6780bebbaa912e483e3d6baa557d0aa301e |
| Hephaestus-Portable-2.0.1.zip | 24,862,360 | d15ef221d2c4acae3bc28d2e46143762587188643ef50f528cd20fcf52d38d09 |
| Hephaestus-2.0.1-onefile.exe | 24,535,884 | a2c16e3890fbc07907ea24a580d1fbeb008c63f900a43bae485bdf6ef13299d9 |

onedir 入口为 dist/release-candidate/v2.0.1/onedir/Hephaestus/Hephaestus.exe，大小 12,174,810 字节，SHA256 631ad28d47484746986dd2401fc2c57c4f4d8f9d9bd02f89cfa7a52f1828ce72；onedir 目录共 102 个文件、44,285,576 字节。

## 安装与升级

- 安装程序按用户安装，默认目录 %LOCALAPPDATA%\Programs\Hephaestus，不需要管理员权限。
- 支持从 V2.0.0 直接覆盖升级；用户数据库位于安装目录之外。本次已验证笔记、标签、收藏、回收站状态和 /api/state 在升级后保留。
- 卸载默认保留 %LOCALAPPDATA%\Hephaestus 下的数据库、日志和配置；重装后可读回原数据。
- 安装程序继续检测 WebView2 Runtime，缺失时给出中文提示和微软官方下载入口。

## 验证摘要

- pytest：195 passed、1 skipped、1 个既有 Starlette 弃用警告，耗时 255.35s；安装包测试 3 passed（29.56s）。
- Node：聊天 7/7、DataPort 8/8、移动端契约 6/6。
- tsc --noEmit 与 python -m compileall 通过。
- 打包后 AI 验收 28/28；真实 WebView2 UI 验收 22/22。
- 安装包测试覆盖首次安装、覆盖升级、卸载保留数据、重装读取数据，并校验真实用户数据库 SHA256 未变化；安装后的 docs/windows-desktop.md 与 VERSION 和仓库一致。
- 真实用户数据库保持只读：16,384 字节，SHA256 e16595ccf1da0739d40a840ecb71557918d9d416f6a9b470fc9d36bf27aa8ef4。

详细证据见 [2026-12-04 V2.0.1 最终验证报告](reports/2026-12-04-v2.0.1-final-validation-report.md)；更早的构建记录见 [2026-12-02 发布候选报告](reports/2026-12-02-v2.0.1-release-candidate-report.md)。

## 已知限制与发布阻塞

- 安装包和可执行文件**未做代码签名**，Windows SmartScreen 可能显示“未知发布者”。
- **没有干净 Windows 10/11 虚拟机**（无 Python、无开发工具、无 Git）的验收结果；现有验证均在当前开发机完成。
- WebView2 缺失流程通过单元测试和消息检查覆盖，未在真正未安装 WebView2 的机器上执行。
- macOS、Linux、Android、iOS 没有构建或验收；跨平台 AI Bridge 未实现。
- 因此 V2.0.1 保持发布候选状态，不创建正式 Release，不替换 V2.0.0 资产。
- 2026-12-07 复核：main 与 origin/main 均为 c37f883（GitHub Actions Tests 47642847524 成功）；c7985f9 与 d5d405f 的 47641608533、47642525447 也成功；CI 只覆盖 Ubuntu/Python 3.12/pytest。标准 GCM 未识别现有凭据，普通 push --dry-run 失败；候选 SHA256SUMS 仍匹配、三件套 NotSigned；干净 Windows 验收仍为 BLOCKED / NOT TESTED。交付审计见 [2026-12-07 交付状态复核报告](reports/2026-12-07-v2.0.1-delivery-readiness-report.md)。
