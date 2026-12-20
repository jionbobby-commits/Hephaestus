# Hephaestus

**本地优先的 Windows 笔记应用：数据只保存在你自己的电脑上。**

Hephaestus（赫淮斯托斯）是一个使用 Python、FastAPI、SQLite 和 pywebview 构建的本地笔记项目。它提供浏览器中的 Web 版，也提供无需浏览器、双击即用的 Windows 桌面版；V2.0.0 在 Windows 桌面端加入 AI 工作区、助手人格和本地 AI 会话。笔记、标签和界面状态默认写入本机 SQLite 数据库，不上传云端。

> **当前稳定版仍是 V2.0.0；V2.0.2 处于 RC 候选阶段。** main 分支已完成 V2.0.2 备份/恢复加固：跨进程数据库锁、完整 schema 校验、manifest 完整性边界、桌面/CLI 恢复保护，版本元数据为 **2.0.2-rc.1**。候选产物位于 `dist/release-candidate/v2.0.2-rc.1/`，用于本机验收，不覆盖 V2.0.0 或 V2.0.1 的历史资产，也**不是**正式发布。V2.0.0 Release 资产未改动，公开下载仍指向 V2.0.0；未创建 V2.0.2 GitHub Release。完整 pytest、四种候选产物和安装/升级/卸载验证结果见[2026-12-11 RC 验证报告](docs/reports/2026-12-11-v2.0.2-rc-validation-report.md)。当前 main 另有 2026-12-13 附件备份/恢复源码增量，以及 2026-12-14、2026-12-15 的 Phase E 附件管理、生命周期、并发与移动端 DataPort 源码增量，还有 2026-12-16 手动附件存储维护工具、2026-12-17 Windows 桌面「附件维护」入口和 2026-12-18 桌面维护后台任务/状态反馈；这些增量尚未进入候选包，也尚未执行测试。干净 Windows 虚拟机验收和代码签名仍未完成。

[![Tests](https://github.com/jionbobby-commits/Hephaestus/actions/workflows/tests.yml/badge.svg)](https://github.com/jionbobby-commits/Hephaestus/actions/workflows/tests.yml)
[![Version](https://img.shields.io/badge/version-2.0.0-1f7a4a)](https://github.com/jionbobby-commits/Hephaestus/releases)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D4)](https://github.com/jionbobby-commits/Hephaestus/releases)

![Hephaestus 历史主界面截图](docs/assets/screenshot-main.png)

## 目录

- [核心特色](#核心特色)
- [下载 Windows 桌面版](#下载-windows-桌面版)
- [Web 版使用](#web-版使用)
- [Windows 安装步骤](#windows-安装步骤)
- [主要功能](#主要功能)
- [技术架构](#技术架构)
- [数据存储与安全](#数据存储与安全)
- [备份、迁移与恢复](#备份迁移与恢复)
- [开发环境与本地运行](#开发环境与本地运行)
- [测试](#测试)
- [项目目录结构](#项目目录结构)
- [常见问题](#常见问题)
- [版本更新记录](#版本更新记录)
- [许可证](#许可证)
- [开发协作与致谢](#开发协作与致谢)

## 新版工作台

当前源码提供绿色主题的三栏工作台，包含导航、可独立滚动的笔记列表和编辑区。支持深浅色切换、搜索快捷键、分组设置及窄窗口布局。操作说明见[工作台使用指南](docs/workspace-guide.md)。

本地 `dist/Hephaestus.exe` 已按当前源码重新构建，仅供本地验收。公开下载仍为 [V2.0.0](https://github.com/jionbobby-commits/Hephaestus/releases/tag/v2.0.0)，尚未发布新版安装包。构建步骤见[开发指南](docs/DEVELOPMENT.md#windows-构建)。

## 核心特色

- **本地优先**：默认使用本机 SQLite，不依赖云服务，不需要注册账号。
- **两种形态**：同一套前端既能在浏览器中运行，也能封装为独立 Windows 桌面窗口。
- **桌面体验**：V2.0.0 延续固定应用外壳，只有笔记列表和编辑区内部滚动，页面整体不随滚轮移动。
- **完整笔记操作**：创建、编辑、搜索、分类、标签、收藏、回收站、导入导出。
- **Windows AI 工作区**：本机 Ollama 或在线 Provider；流式输出、停止、重新生成、会话恢复、助手人格。
- **可离线使用**：安装桌面版后无需浏览器和网络；首次安装只需要系统具备 WebView2 Runtime。
- **可验证的构建**：提供 Inno Setup 安装包、便携版 ZIP、单文件 EXE 和 SHA256 校验值。
- **安全加固**：应用页面使用严格 CSP（禁止内联脚本和 eval）、同源连接和浏览器安全响应头；AI Markdown 只允许 http/https/mailto/页内锚点链接。
- **可恢复的数据**：桌面版内置「备份与恢复」入口，使用 SQLite 在线备份 API 生成带 manifest 的快照，并在同一次逻辑备份中复制 `v2_attachments` 登记的附件文件；恢复前分别为数据库和附件目录创建并校验安全副本，替换后校验失败会自动回滚。Web 模式只允许创建和校验，恢复必须使用桌面版或开发者 CLI。
- **附件管理（V2 数据模式源码）**：编辑区支持添加、列表、安全图片预览、下载和带确认的移除附件；文件按生成的 UUID 存储并计算 SHA256，下载前验证大小和哈希。永久删除笔记会清理不再被任何笔记引用的附件元数据，并在数据库提交后删除对应文件；共享附件保留，回收站软删除不触发清理。移动端 TypeScript DataPort 已提供对应的附件上传、列表、下载、内容读取和删除接口（NodeAttachmentStore 仅作开发适配器）。单文件默认上限 20 MiB；该能力尚未进入 2.0.2-rc.1 候选包，也未执行测试。

## 下载 Windows 桌面版

> **Windows 桌面版，下载安装后即可离线使用。** 数据保存在本机，不需要安装 Python。

[**下载 Hephaestus-Setup-2.0.0.exe**](https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.0/Hephaestus-Setup-2.0.0.exe)

| 文件 | 大小 | SHA256 |
|---|---:|---|
| Hephaestus-Setup-2.0.0.exe（推荐） | 22,645,118 字节（21.6 MB） | D8CB302E652EB40915FD960E1FF52586E4BF260D4A78720407B61F552BADC4F7 |
| Hephaestus-Portable-2.0.0.zip | 24,347,230 字节（23.2 MB） | 6AEA8D945E933251E60706FB2B23BD4CE3D0D34B2E60EB0DD882FC3684DF76BF |
| Hephaestus-2.0.0-onefile.exe | 24,527,279 字节（23.4 MB） | 134D3939AC9A136C1B9392F99A68E400EF84C4ECE8B1D8C8F3BAFCA0E21B2A0C |

安装包、便携版和单文件版都来自同一份 V2.0.0 源码构建。完整校验值也见 [Release 页面](https://github.com/jionbobby-commits/Hephaestus/releases/tag/v2.0.0) 和 [SHA256SUMS.txt](https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.0/SHA256SUMS.txt)。

V2.0.2-rc.1 的 Windows 候选包只构建在本机 `dist/release-candidate/v2.0.2-rc.1/`，没有上传到 GitHub；在正式 Release 和签名完成前，不要把它当作公开稳定版分发。

**系统要求**：Windows 10/11 x64；Microsoft Edge WebView2 Runtime（Windows 11 通常已内置，Windows 10 如缺失会提示官方安装地址）；约 100 MB 磁盘空间。安装程序本身不要求管理员权限。

## Web 版使用

Web 版适合在本机浏览器中使用，也便于开发调试。

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

打开 http://127.0.0.1:8000 。接口文档位于 http://127.0.0.1:8000/docs 。

Web 模式默认把数据库放在项目下的 data/hephaestus.db；桌面模式使用 %LOCALAPPDATA%\Hephaestus\hephaestus.db，两者互不覆盖。可以通过环境变量 HEPHAESTUS_DATABASE_URL 指定其他 SQLite 地址。

网页右上角的「Windows 版」入口会读取 /api/release 中的版本和大小，并跳转到对应的 GitHub Release 安装包；桌面窗口会自动隐藏这个入口。

## Windows 安装步骤

1. 从 [Release 页面](https://github.com/jionbobby-commits/Hephaestus/releases/tag/v2.0.0) 下载 Hephaestus-Setup-2.0.0.exe。
2. 双击安装包。安装程序默认按当前用户安装到 %LOCALAPPDATA%\Programs\Hephaestus，无需管理员权限。
3. 选择是否创建桌面快捷方式；开始菜单会创建「Hephaestus」入口。
4. 安装完成后启动 Hephaestus。首次启动会在 %LOCALAPPDATA%\Hephaestus 创建数据库、附件和日志目录。
5. 如果系统缺少 WebView2 Runtime，程序会显示中文提示并给出微软官方下载地址，不会静默退出。

静默安装示例：

```powershell
Hephaestus-Setup-2.0.0.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /DIR="D:\Apps\Hephaestus" /TASKS=""
```

**升级**：直接运行新版本安装包覆盖安装即可。安装程序使用固定 AppId，程序文件被替换，%LOCALAPPDATA%\Hephaestus 中的数据库不会被覆盖。

**卸载**：从「设置 → 应用」或开始菜单卸载。卸载默认保留用户数据库、附件和日志；如需彻底清理，请在确认已备份后手动删除 %LOCALAPPDATA%\Hephaestus。

更完整的安装、升级、备份和故障排查说明见 [docs/windows-desktop.md](docs/windows-desktop.md)。

## 主要功能

| 功能 | 说明 |
|---|---|
| 笔记管理 | 新建、编辑、删除、恢复；列表与网格视图 |
| 富文本编辑 | 标题、加粗、斜体、下划线、删除线、链接、图片、表格、列表、任务清单 |
| 搜索 | 工作台支持标题、正文和标签多词匹配，Ctrl + K 聚焦，Enter 打开结果 |
| 分类与标签 | 分类筛选、标签管理、标签颜色 |
| 收藏与回收站 | 收藏筛选、/notes/favorites、软删除与恢复 |
| 导入导出 | Markdown / TXT 导入，笔记导出 |
| 附件管理（V2 开发） | 编辑区添加、列出、下载、移除附件；仅安全位图图片可内联预览，其他格式一律作为下载；永久删除笔记清理无引用附件，共享附件保留；移动端 DataPort 接口已补齐；源码功能，未进入 RC 包、未测试 |
| 界面状态 | 深色/浅色主题、布局和排序等前端状态持久化到 SQLite |
| 桌面封装 | 独立窗口、自动端口、健康检查、优雅关停、单实例、WebView2 检测 |
| AI 工作区 | 会话管理、Markdown、代码高亮、SSE 流式输出、停止/重新生成、Provider 与模型选择（Windows 桌面端已完成 C3 验收） |
| 助手人格 | 默认「赫淮斯托斯」；专业/简洁/友好/学术/创意风格、自定义提示词、长度偏好、持久化 |
| 数据兼容 | 旧版 SQLite 结构可直接读取；桌面模式可安全导入旧数据库并先备份 |

## 技术架构

```text
┌──────────────────────────────┐
│  static/ 原生 HTML/CSS/JS 前端 │
│  笔记 UI + AI 工作区 chat.js   │
│  localStorage + /api/state     │
└──────────────┬───────────────┘
               │ HTTP (127.0.0.1)
┌──────────────▼───────────────┐
│  FastAPI (app/main.py)        │
│  routers/notes.py             │
│  routers/state.py             │
│  services/notes.py            │
│  app/v2/  数据层、AI 与迁移    │
└──────────────┬───────────────┘
               │ SQLAlchemy
┌──────────────▼───────────────┐
│  SQLite                       │
│  Web:    data/hephaestus.db   │
│  Desktop:%LOCALAPPDATA%\...   │
└──────────────────────────────┘

Windows 桌面版：
pywebview (WebView2) → 本地 FastAPI 服务 → SQLite
PyInstaller 打包为 onedir / onefile；Inno Setup 生成安装包
```

主要技术：

- 后端：Python 3.10+、FastAPI、Pydantic v2、SQLAlchemy 2、SQLite
- AI：Ollama / OpenAI 兼容 Provider、SSE 流式输出、Windows DPAPI 密钥存储
- 前端：原生 HTML、CSS、JavaScript，无前端框架和构建步骤
- 桌面：pywebview 6、pythonnet、WebView2 Runtime
- 打包：PyInstaller 6（onedir / onefile）、Inno Setup 6
- 测试：pytest、httpx、FastAPI TestClient

## 数据存储与安全

**默认位置**

| 模式 | 数据库 | 其他文件 |
|---|---|---|
| Windows 桌面版 | %LOCALAPPDATA%\Hephaestus\hephaestus.db | attachments\、logs\、config\、backups\ |
| Web 版 | data/hephaestus.db | 项目目录下 data\ |

- 数据库、附件、日志和备份都在本机，不包含上传或云同步逻辑。
- AI 请求只会发送到用户选择的 Provider：本机 Ollama 不离开设备；在线 API 由用户明确配置。
- AI Provider 密钥由系统密钥存储保管，不写入前端存储、URL、日志或 Git；capability token 只在本机内存和桌面原生桥中存在。
- 日志只记录启动、端口、健康检查和错误信息，不记录笔记正文或密钥。
- 桌面版只监听 127.0.0.1，不对外网开放。
- 当前版本是**单用户、单工作区**设计，没有登录、权限和多用户隔离。不要直接部署到公网。
- 应用页面启用严格 CSP：`script-src 'self'`、`connect-src 'self'`、`object-src 'none'`、`frame-ancestors 'none'`，不使用 `unsafe-eval`；仅保留 `style-src 'unsafe-inline'` 以兼容现有界面样式属性。
- 同时发送 `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`、`Permissions-Policy` 和同源隔离头。
- 安全模型、CSP 取舍、AI SSRF 防护和漏洞报告方式见 [docs/SECURITY.md](docs/SECURITY.md)。
- 安装包不包含数据库、个人笔记、日志、密钥或开发环境文件。

## 备份、迁移与恢复

**应用内备份与恢复（Windows 桌面版）**

1. 打开右上角「…」菜单，选择「备份与恢复」。
2. 点击「创建备份」，应用会在数据库同级的 `backups` 目录生成带时间戳的 `.db`、配套 `.db.manifest.json` 和同名 `.db.attachments\` 目录。备份包含数据库以及在 `v2_attachments` 中登记、且能在附件根目录找到的附件文件；未被任何记录引用的散落文件不会进入备份。
3. 点击「校验」会重新检查备份的 manifest、数据库大小与 SHA256、SQLite 完整性、schema 结构，以及每个附件的相对路径、大小和 SHA256；同时交叉核对 manifest 附件清单与备份数据库 `v2_attachments` 记录（ID、路径、大小、SHA256、名称和 MIME）。缺失、损坏、无法读取或与数据库记录不一致的附件会让备份创建或校验明确失败，不会生成“看似完整”的备份。
4. 恢复时先点击「恢复」，确认覆盖提示，再输入 `RESTORE`。应用会阻止新的数据库写入、等待现有请求结束，先完整校验数据库和全部附件，再创建并校验 `pre-restore-*.db` 和附件目录安全副本，然后才替换。
5. 数据库和附件会作为一个整体恢复：备份包含附件时，附件根目录会被整体替换；失败时先回滚数据库，成功后恢复旧附件目录，若仅部分完成，界面会显示回滚状态。只有完全缺少附件段的旧备份才按仅数据库备份恢复，且不会删除当前附件目录；显式标记为未启用附件段的 manifest 会被拒绝。成功后会重新加载页面。

应用内恢复只在 Windows 桌面版开放；Web 模式会拒绝恢复。恢复会对数据库文件加操作系统级独占锁，正常会话和备份持共享锁，桌面端还叠加进程内写闸门。锁是按数据库绝对路径生成的**协作式**建议锁：它能阻止其他同样使用本模块的 Hephaestus 进程（桌面、Web、CLI）在恢复期间读写，但不能阻止完全绕过本模块的第三方程序；因此恢复前仍应关闭其他可能打开该数据库的工具。

**备份目录与安全副本**

- 默认位置：`%LOCALAPPDATA%\Hephaestus\backups\`，可用环境变量 `HEPHAESTUS_BACKUP_DIR` 覆盖。附件根目录默认是 `%LOCALAPPDATA%\Hephaestus\attachments\`，可用 `HEPHAESTUS_ATTACHMENT_DIR` 覆盖。
- 备份文件：`hephaestus-YYYYmmdd-HHMMSS-ffffff.db`，配套 manifest 为同名 `.db.manifest.json`，附件为同名 `.db.attachments\` 目录。三者必须一起移动或归档。只有 manifest 中没有附件段的旧备份才按仅数据库备份处理；新版备份若缺少附件目录或任一附件，会被校验拒绝。
- 恢复前安全副本：数据库为 `pre-restore-YYYYmmdd-HHMMSS-ffffff.db`；附件目录为同级的 `.attachments.pre-restore-*`。安全副本不会被自动删除；恢复失败时也会保留，供人工排查或再次恢复。
- 应用不会自动清理旧备份，也不会执行定时备份；请按磁盘空间自行归档或删除。

**命令行备份与恢复（开发者/离线场景）**

```powershell
# 备份：默认写入数据库同级的 backups\，先校验源库，再生成带 manifest 的数据库和附件副本
python -m app.v2.backup backup "$env:LOCALAPPDATA\Hephaestus\hephaestus.db"

# 校验备份（会核对 manifest、数据库大小/SHA256/SQLite/schema，以及全部附件路径/大小/SHA256）
python -m app.v2.backup verify "$env:LOCALAPPDATA\Hephaestus\backups\hephaestus-20261130-120000.db"

# 恢复：必须先退出应用；恢复前自动把当前库另存为已验证的 pre-restore-<时间>.db
python -m app.v2.backup restore "$env:LOCALAPPDATA\Hephaestus\backups\hephaestus-20261130-120000.db" "$env:LOCALAPPDATA\Hephaestus\hephaestus.db"
```

备份通过 SQLite 在线备份 API 创建数据库快照，不直接复制正在使用的数据库文件；数据库先写 `.partial`、`fsync`、执行 `PRAGMA integrity_check`，再从该快照读取 `v2_attachments`，逐个校验路径、大小和 SHA256 并复制到 `.attachments.partial`。数据库、附件目录和 manifest 依次原子发布，最后按 manifest 整体复核。备份全程持跨进程共享锁。

恢复先获取跨进程独占锁，再验证数据库、schema 和全部附件；在临时位置准备并校验数据库和完整附件目录，创建当前数据库的安全副本，并把当前附件目录移动到同卷的安全位置，检查 `-wal`/`-shm` 后替换数据库和附件目录，最后重新校验数据库和每个已安装附件。替换前的任何失败都不会改动目标；替换后的失败会先回滚数据库，成功后恢复旧附件目录；若数据库回滚不可用或失败，则保留新数据库、已安装附件和旧附件安全副本，并报告需要手工处理。旧版仅数据库备份恢复时不会改动当前附件目录。锁是协作式的，只有使用同一锁实现的进程会互相阻塞。

**当前备份能力边界**：备份包含 SQLite 数据库，以及在 `v2_attachments` 中登记、位于附件根目录下的附件文件；不包含未被数据库引用的散落文件、`secrets/ai-secrets.json` 或日志。manifest 记录格式版本、应用版本、创建时间、数据库文件名/大小/SHA256、schema 和笔记数量，以及附件目录名、附件数量/总大小和每个附件的相对路径/大小/SHA256，用于一致性校验，但**没有密码学签名**。

- **完整性不等于来源真实性**：SHA256 能发现文件损坏、文件与 manifest 不一致；它不能证明备份来自可信设备或可信用户。能同时改写数据库并重写匹配 manifest 的攻击者仍可构造出通过校验的一对文件。界面只写「完整性已校验」，不宣称「可信备份」或「防伪」。
- **schema 检查**：旧版数据库必须包含 `notes(id,title,content,category,is_favorite,created_at,updated_at)` 和 `frontend_state(id,payload,updated_at)`；V2 数据库必须包含当前全部 V2 表和列，并通过 `PRAGMA foreign_key_check`。缺少字段的旧库会明确拒绝，而不是当作兼容。
- **笔记数量不是内容校验**：`note_count` 只用于展示和提示，不能证明每一条笔记内容完整；真正的校验是 SQLite `integrity_check`、文件 SHA256 和 schema 结构检查。
- 备份格式版本 1、schema 版本 1；高于当前支持版本的备份会被拒绝。
- V2.0.0 与 V2.0.1 的历史安装包不包含当前备份界面；V2.0.2-rc.1 候选包包含数据库备份界面，但不包含 2026-12-13 的附件增量。历史包仍可用上方 CLI 或手动方式。

**已发布版本的备份方式**

当前公开下载的 V2.0.0 和不包含备份界面的历史 V2.0.1 候选包仍可使用手动或 CLI 方式：先完全退出 Hephaestus，把 `%LOCALAPPDATA%\Hephaestus\hephaestus.db` 和 `attachments\` 目录一起复制到安全位置；恢复时退出应用，用同一批文件覆盖数据库和附件目录，再启动确认。不要在应用运行时直接覆盖数据库或附件文件。

**V2 数据迁移**：V2.0.0 不会自动迁移已有旧数据库。全新安装且数据库完全为空时，桌面端会建立 V2 表结构；已有 notes 或 frontend_state 数据会继续以旧版模式运行。真实迁移必须使用显式、带备份和校验的 B1 流程，先把数据库和附件目录一起备份，再演练和校验；不要只迁移数据库。

**迁移到另一台电脑**：优先使用应用内备份/恢复，把备份的 `.db`、`.manifest.json` 和 `.db.attachments\` 一起带到新电脑。手动迁移时，在新电脑安装同版本或更新版本，首次启动后退出，再用旧数据库覆盖新数据库，并把旧 `attachments\` 复制到新数据目录的 `attachments\`。桌面版 `--import-db` 只导入数据库（会先写入 backups\ 备份再校验替换），不会复制附件，使用后必须另外复制附件目录。

**从 Web 版迁移到桌面版**：退出两个程序，把 `data/hephaestus.db` 复制为桌面数据库，并把 `data/attachments\` 复制到桌面数据目录的 `attachments\`；`--import-db` 只导入数据库，附件需单独复制。操作前请备份。

## 附件管理（V2 数据模式源码）

附件管理只在 V2 数据模式下启用；旧版兼容模式仍可正常编辑笔记，但编辑区会提示附件管理需要 V2 数据模式。

- **编辑区入口**：笔记正文下方提供「添加附件」（支持一次选择多个文件）、附件列表、文件名/类型/大小、图片缩略图、预览、下载和移除按钮。移除前会二次确认；上传和删除失败时显示中文错误提示。
- **存储规则**：文件保存在数据库旁的 `attachments\` 根目录（可用 `HEPHAESTUS_ATTACHMENT_DIR` 覆盖）。实际存储名由服务端生成（UUID + 按魔数判定的扩展名），不采用用户文件名；用户文件名仅作为元数据展示。上传先写同目录临时文件、分块计数并计算 SHA256、`fsync` 后原子改名，再在同一数据库事务中写入 `v2_attachments` 和 `v2_note_attachments`；任一步失败都会回滚记录并清理临时/新发布文件。
- **大小与类型限制**：单文件默认上限 20 MiB，可用 `HEPHAESTUS_ATTACHMENT_MAX_BYTES` 调整；超过限制返回 413。multipart 上传在 Starlette 解析前先由中间件限制整个请求体大小。服务端按文件头而不是客户端 MIME 判断类型；可内联预览的仅限 PNG、JPEG、GIF、WebP、BMP，其余格式（包括 PDF、音频、文档、HTML、SVG、脚本和未知二进制）一律通过下载接口返回 `Content-Disposition: attachment`。文本类内容统一按 `text/plain` 保存，HTML/SVG/JS 不会作为活动内容执行。
- **接口**（前缀 `/api/v2`）：
  - `POST /notes/{note_id}/attachments`：multipart 字段 `file` 上传，返回附件元数据，201；回收站中的笔记拒绝上传（409）。
  - `GET /notes/{note_id}/attachments`：列出该笔记的附件元数据。
  - `GET /notes/{note_id}/attachments/{attachment_id}/content`：仅对安全位图图片内联预览；其他类型仍按附件下载。
  - `GET /notes/{note_id}/attachments/{attachment_id}/download`：强制附件下载，支持 UTF-8 中文文件名（`filename*`）。
  - `DELETE /notes/{note_id}/attachments/{attachment_id}`：解除当前笔记关联；只有不存在其他有效关联时才删除元数据和文件，返回 `detached`、`deleted`、`remaining_links`。
- **一致性校验与安全边界**：读取/下载/删除前核实笔记存在且附件与当前笔记存在关联（不存在的附件或不匹配的笔记一律 404），规范 `stored_name` 并拒绝路径穿越、符号链接和附件根目录外路径；读取前核对文件大小与 SHA256。附件响应附 `nosniff`、严格 `Content-Security-Policy`、`X-Frame-Options: DENY`、`no-store` 等头。删除附件关联或永久删除笔记时，先在 SQLite `BEGIN IMMEDIATE` 写事务内完成引用计数判断和元数据删除（并发删除由此串行化，其他笔记仍引用的附件不会被删除），数据库提交成功后才按路径规则清理文件；提交失败会回滚且不触碰文件，提交后文件清理失败或进程中断最多留下未引用文件。
- **边界与限制**：永久删除笔记会清理不再被任何笔记引用的附件元数据并在提交后尽力删除文件；仍被其他笔记共享的附件保留，回收站软删除不清理附件。仍没有自动后台清理任务或原生移动壳/移动 UI；手动维护工具提供写前操作日志、隔离区和恢复流程，但只能由用户显式运行。移动端 TypeScript DataPort 仅提供数据层接口和 Node 开发适配器，不提供网络上传服务。附件送入 AI 仍未包含在本阶段。备份仍校验并复制所有已登记附件，因此孤立的缺失附件记录可能导致备份失败。该功能是源码增量，**尚未运行 pytest/专项/回归/tsc/安装包测试，未进入 2.0.2-rc.1 候选包，未发布 Release**。
- **桌面「附件维护」（Windows 桌面版，源码增量）**：打开右上角「…」→「附件维护」可查看基本信息、手动只读扫描、附件分类数量与占用、异常项及原因、清理预览、待恢复操作、维护操作记录和历史。隔离清理（`CLEAN`，需本次扫描令牌）、恢复未完成操作（`RECOVER`）、按操作编号恢复（`RESTORE`）和永久删除到期隔离文件（`PURGE-EXPIRED`）均需明确确认并输入确认词；不会自动扫描或清理。界面只通过 pywebview 固定 js_api 方法调用，不接受路径参数，不新增 HTTP API，Web 模式不可用。耗时操作由单后台工作线程执行，桥接立即返回任务快照，前端轮询 attachment_maintenance_job_status 获取后端状态；展示等待/扫描/校验/隔离/恢复/清理阶段及成功/部分失败/失败/等待人工恢复结果，核心无逐项回调时不显示虚构百分比。同一时间只运行一个维护任务，操作期间禁用冲突按钮；关闭维护弹窗或刷新页面只停止轮询、不取消后台任务，关闭窗口会等待当前任务结束后再保存退出。仍可运行上述 CLI。UI 与维护工具均尚未进入 2.0.2-rc.1 候选包，未运行自动化/UI 测试。

## 开发环境与本地运行

要求：Python 3.10+（本机验证使用 3.15.2），Windows 10/11；Web 版不需要 Node.js。

```powershell
git clone https://github.com/jionbobby-commits/Hephaestus.git
cd Hephaestus
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# Web 版
python -m uvicorn app.main:app --reload

# Windows 桌面版（源码运行）
.venv\Scripts\python.exe -m desktop.main
```

桌面版数据目录可通过 --data-dir 或 HEPHAESTUS_DATA_DIR 覆盖；--check-runtime 可检测 WebView2，--self-test 可输出 JSON 自检报告。详见 [docs/windows-desktop.md](docs/windows-desktop.md)。

完整的依赖、启动、前端测试、Windows 构建和分支流程见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。

构建 Windows 产物：

```powershell
# onedir
.venv\Scripts\pyinstaller.exe --noconfirm --clean build\Hephaestus.spec

# onefile
$env:HEPHAESTUS_ONEFILE="1"
.venv\Scripts\pyinstaller.exe --noconfirm --clean build\Hephaestus.spec
Remove-Item Env:HEPHAESTUS_ONEFILE

# Inno Setup 安装包（需先安装 Inno Setup 6）
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer\Hephaestus.iss
```

## 测试

```powershell
.venv\Scripts\python.exe -m pytest -q

# 前端聊天 Markdown/SSE 单元测试（需要 Node.js 18+）
node tests/frontend/chat.test.cjs
node tests/frontend/dataport.test.cjs

# 移动端 DataPort 契约测试与 TypeScript 类型检查
cd mobile
node --experimental-strip-types --experimental-sqlite --test tests/contract.test.ts
npx tsc --noEmit
```

测试分为：

- tests/test_api.py：笔记 CRUD、PATCH、旧 PUT、keyword/q 搜索、分类/收藏筛选、参数校验、/api/state、发布信息与下载跳转。
- tests/test_desktop.py：桌面入口、数据目录、旧库导入、WebView2 检测、窗口启动参数。
- tests/test_healthcheck.py：健康检查、端口冲突、后端生命周期和误报回归。
- tests/test_v2_*.py：V2 API、AI 安全、人格、流式会话、停止/重开、空库 bootstrap、旧库不自动迁移。
- tests/frontend/c3_chat_ui_verify.py：真实 WebView2 的 C3 AI 验收（Mock Provider）。
- tests/test_installer.py：静默安装、快捷方式、启动、覆盖升级、卸载保留数据、重装读取旧数据。会自动探测 dist/Hephaestus、dist/installer 或 dist/release-candidate/v2.0.2-rc.1/；缺少产物时自动跳过。
- tests/test_security_headers.py：应用页面严格 CSP、`/docs` 的受限策略和浏览器安全头。
- tests/test_v2_backup.py：在线备份、完整性校验、安全副本、损坏备份拒绝、恢复失败保留原库、磁盘写满/占用分类、完整旧版/V2 schema、缺列/缺表拒绝，以及真实子进程持锁时恢复被拒绝。
- tests/test_v2_ai_chat.py：锁生命周期、客户端断线、停止后重发、生成中删除会话、Provider 坏响应、1200 段长流式输出完整性。
- tests/test_windows_stability.py：真实 headless 子进程反复启停、损坏/锁定数据库、数据目录不可用、端口释放和启动失败 JSON。

V2.0.2-rc.1 回归（2026-12-11）：候选包构建前的 pytest 为 **213 passed、4 skipped**；四种候选产物构建完成后，完整 pytest 为 **216 passed、1 skipped**，1 个既有 Starlette 弃用警告，耗时 251.31s。跳过项是非 Windows DPAPI 分支；没有删除或跳过测试来制造通过。2026-12-13 的附件备份/恢复源码增量、2026-12-14 的 Phase E 附件管理源码、2026-12-15 的生命周期/并发/移动端 DataPort 增量，以及 2026-12-16 的附件存储维护工具、2026-12-17 的桌面「附件维护」UI/桥接增量、2026-12-18 的后台维护任务/状态反馈增量均没有在本轮运行 pytest、tsc、UI 或安装包测试，也没有加入上述统计（第四轮与第五轮仅做 py_compile、node --check 与 git diff --check 静态检查），测试留待后续阶段集中执行。Node 前端 15 项、移动端契约 6 项、TypeScript 与 compileall 均通过；安装/升级/卸载、四种候选包和真实 WebView2 备份恢复结果见 [2026-12-11 RC 验证报告](docs/reports/2026-12-11-v2.0.2-rc-validation-report.md)。

V2.0.1 发布候选的历史本机结果为 pytest 195 passed / 1 skipped，候选包位于 `dist/release-candidate/v2.0.1/`；保留该记录仅用于追溯，不代表当前版本。

2026-12-04 最终复核：候选产物已从 45e4acb 重新构建，SHA256SUMS 全部匹配；安装、覆盖升级、卸载/重装数据保留回归 3 项通过；安装后的 docs/windows-desktop.md 与 VERSION 和仓库一致（安装包按设计不包含 README）；安全头、备份、AI 安全与流式可靠性定向测试 77 passed、1 skipped；真实用户数据库未改动。代码签名和干净 Windows 虚拟机验收仍未执行。

V2.0.0 本机执行结果见 [docs/release-notes-2.0.0.md](docs/release-notes-2.0.0.md)。

## 项目目录结构

```text
app/
  main.py            # FastAPI 入口、静态文件、/health、/api/release
  database.py        # SQLAlchemy 连接与会话
  db_lock.py         # 按数据库路径协调多个进程的 OS 文件锁
  db_gate.py         # 单进程内读写闸门
  models.py          # Note / FrontendState 模型
  schemas.py         # Pydantic 请求/响应模型
  release.py         # 版本、Release 资源名、下载地址（单一版本配置）
  security_headers.py # CSP 与浏览器安全响应头
  routers/           # notes.py、state.py
  services/          # notes.py 业务逻辑
  v2/                # V2 数据层、AI、迁移、bootstrap、backup.py、backup_api.py、附件服务与中间件
static/
  index.html         # 页面结构
  style.css          # 深色/浅色主题、固定外壳与内部滚动
  script.js          # 本地优先状态、编辑器、下载入口
  chat.js            # AI 工作区、Markdown、SSE、Provider/人格
desktop/
  main.py            # 桌面入口、窗口、关闭时保存
  server.py          # 本地服务、自动端口、健康检查
  paths.py           # 数据目录
  runtime.py         # WebView2 检测与中文提示
  legacy.py          # 旧数据库备份、校验、导入
  single_instance.py # 单实例
  dialogs.py         # 原生提示框
  assets/            # 应用图标
build/
  Hephaestus.spec    # PyInstaller 配置
  version_info.txt   # EXE 版本资源
installer/
  Hephaestus.iss     # Inno Setup 脚本
  ChineseSimplified.isl
tests/
docs/
  SECURITY.md        # 安全模型、CSP、AI 防护与报告方式
  DEVELOPMENT.md     # 依赖、测试、构建与分支流程
  ROADMAP.md         # 已完成、进行中、后续与明确不支持
  reports/            # 阶段性验证报告
tools/
```

## 常见问题

**Q：双击没有窗口，怎么办？**
先运行 Hephaestus.exe --check-runtime 查看 WebView2 检测结果；再查看 %LOCALAPPDATA%\Hephaestus\logs\hephaestus-desktop.log。如果提示缺少 WebView2，请从微软官方页面安装后重试。

**Q：Windows 提示“未知发布者”或 SmartScreen 拦截？**
当前安装包未做代码签名，Windows 可能显示未知发布者。请核对下载页面的 SHA256 后再决定是否运行；不要从第三方站点下载。

**Q：安装后数据在哪里？卸载会删除吗？**
桌面版数据在 %LOCALAPPDATA%\Hephaestus。卸载程序只删除安装目录中的程序文件，默认保留数据库、附件和日志。

**Q：Web 版和桌面版能共用数据吗？**
可以手动迁移，但不要同时让两个实例写同一个数据库。迁移前先退出程序并备份。

**Q：为什么整个页面不能滚动？**
这是 V2.0.0 延续的桌面布局设计：顶栏和侧栏固定，笔记列表与编辑区分别内部滚动。鼠标在列表上滚动列表，在正文上滚动正文。

**Q：启动时提示数据库无法识别或数据库被占用？**
不要删除原数据库。先退出所有 Hephaestus 实例，再检查 %LOCALAPPDATA%\Hephaestus\backups 中是否有可用备份；使用「备份与恢复」中的校验/恢复，或参考“数据库备份与恢复”的 CLI。数据库被其他进程占用时，接口会返回 503 和 database_locked，稍后重试即可。

**Q：端口被占用怎么办？**
桌面版会自动选择空闲端口；如果启动失败，日志会记录原因。Web 版可用 --port 指定其他端口。

**Q：支持多用户或公网部署吗？**
不支持。当前没有认证和用户隔离，只适合个人本机使用。

## 版本更新记录

- **V2.0.2 开发中（Phase E 附件管理源码，2026-12-14；第二轮 2026-12-15；第三轮 2026-12-16；第四轮 2026-12-17；第五轮 2026-12-18）**：新增附件上传、列表、安全图片预览、下载和引用计数删除 API，以及 V2 编辑区附件管理 UI；第二轮补齐永久删除笔记的未引用附件清理、SQLite `BEGIN IMMEDIATE` 并发删除保护与数据库提交后清理文件，并补齐移动端 TypeScript DataPort 附件接口及 Node 开发适配器；第三轮新增手动附件存储维护工具（只读一致性扫描、确认令牌隔离清理、写前操作日志/恢复、到期隔离清理）；第四轮将该工具接入 Windows 桌面「…」→「附件维护」界面与固定本机桥接，支持确认词和关闭等待；第五轮改为单后台工作线程执行，桥接立即返回任务快照，前端轮询后端任务状态并显示阶段、终态计数、失败原因与待人工恢复入口，弹窗关闭或页面刷新不取消任务，窗口关闭仍等待任务结束。复用 `attachment_store.py` 与备份一致性规则，新增上传请求体上限中间件。仅做源码与静态检查，未运行功能/回归/tsc/UI/安装包测试，未重建候选包或发布 Release。
- **V2.0.2-rc.1（RC 候选，未发布，2026-12-11）**：在 V2.0.2 备份/恢复加固上增加跨进程数据库锁（Windows `LockFileEx` / POSIX `flock`）、完整旧版与 V2 schema 校验、`PRAGMA foreign_key_check`、manifest 完整性/来源真实性边界说明，以及桌面和 CLI 恢复保护。版本元数据统一为 2.0.2-rc.1；四种候选产物构建于 `dist/release-candidate/v2.0.2-rc.1/`，不覆盖历史资产、不创建 Release。验证结果见 [2026-12-11 RC 报告](docs/reports/2026-12-11-v2.0.2-rc-validation-report.md)。
- **V2.0.2（未发布，源码已合入 main）**：备份/恢复安全加固；manifest 校验、SQLite 在线安全副本、进程内读写闸门、恢复后自动校验与失败回滚、WAL/SHM 处理、桌面端「备份与恢复」入口。专项 26 项、相关回归 43 项通过；完整 pytest 结果见 [实施报告](docs/reports/2026-12-10-v2.0.2-backup-restore-hardening.md)。未创建 Release；后续 V2.0.2-rc.1 已重建候选包，V2.0.0 资产不变。
- **V2.0.1（发布候选，未正式发布）**：版本号升级至 2.0.1；会话锁引用计数与回收、应用 CSP/安全响应头、AI 流式断线与生成中删除会话修复、SQLite 备份/校验/恢复模块、数据库 503 错误边界、桌面启动预检、Windows 稳定性与性能基线测试。2026-12-04 基于 main 45e4acb 重建 onedir、onefile、安装包和 portable；完整回归 pytest 195 passed / 1 skipped、打包 AI 28/28、真实 WebView2 UI 22/22、安装包 3 项通过；对应 GitHub Actions 47101496456 成功；后续文档提交已同步，当前远程 main 31d57f9，对应运行 47344011036 成功；真实用户库未改动。尚未创建 GitHub Release，V2.0.0 Release 资产保持不变；干净 Windows 虚拟机验收和代码签名仍待完成。详见[最终验证报告](docs/reports/2026-12-04-v2.0.1-final-validation-report.md)。
- **V2.0.0**：将 C1、C1.1、C2、C3 合并到 main；新增 Windows AI 工作区、助手人格、桌面 capability token 桥接和 V2 数据层；全新空桌面库自动建立 V2 结构，旧库不自动迁移。
- **V1.3.0**：固定桌面布局与内部滚动；新增 Web 页面 Windows 下载入口和 /api/release；完善 README、第三方声明、变更记录与发布材料。
- **V1.2.1**：修复启动后健康检查误报，增加健康检查回归测试；安装包、便携版和单文件版同步更新。
- **V1.2.0**：正式图标、WebView2 检测、版本资源、Inno Setup 安装包、便携版和单文件版。
- **V1.1.0**：Windows 桌面封装，本地数据目录、单实例、优雅关停和 PyInstaller 打包。
- **V1.0.0 / 早期版本**：FastAPI + SQLite 笔记 API、前端、pytest 与 GitHub Actions。

完整记录见 [CHANGELOG.md](CHANGELOG.md)。

## 许可证

本项目当前**尚未声明开源许可证**。在项目所有者确认许可证之前，代码版权归作者所有，不授予复制、修改或再分发许可；这不影响你从官方 Release 下载并使用 Windows 安装包。

第三方依赖继续遵循各自许可证。直接依赖和打包工具的来源、版本与许可证见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。

## 开发协作与致谢

Hephaestus 是一个由个人发起并持续开发的本地优先笔记项目。

在项目规划、技术方案讨论、代码实现、问题排查、测试和文档完善过程中，开发者借助了 ChatGPT（OpenAI）和 DSH（DeepSeek Harness）的 AI 辅助能力：

- **ChatGPT（OpenAI）**：主要参与需求梳理、架构讨论、技术分析、问题诊断和开发规划。
- **DSH（DeepSeek Harness）**：主要参与代码分析、代码实现、项目修改、测试及开发流程执行。

AI 工具是开发辅助手段，不是法律意义上的作者、版权所有者或项目主体。项目的最终决策、代码审查、测试验收和发布责任由项目开发者承担。

感谢 OpenAI、DeepSeek 以及所有开源项目和开发者提供的技术、工具与社区支持。特别感谢 FastAPI、Pydantic、SQLAlchemy、pywebview、PyInstaller、Inno Setup 和 Python 社区。
