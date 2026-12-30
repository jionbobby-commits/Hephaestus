# Hephaestus

**本地优先的 Windows 个人知识工作台。** 用于快速记录、查找和整理笔记、标签与附件。

[下载 Windows 稳定版 V2.0.0](https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.0/Hephaestus-Setup-2.0.0.exe) · [全部 Releases](https://github.com/jionbobby-commits/Hephaestus/releases) · [使用指南](docs/workspace-guide.md) · [更新记录](CHANGELOG.md)

[![Tests](https://github.com/jionbobby-commits/Hephaestus/actions/workflows/tests.yml/badge.svg)](https://github.com/jionbobby-commits/Hephaestus/actions/workflows/tests.yml)

## 项目简介

Hephaestus（赫淮斯托斯）提供 Windows 桌面窗口与本机 Web 界面。笔记、标签和界面状态默认保存在本机 SQLite 数据库中。桌面版使用 pywebview 和 WebView2，Web 版可通过 Python 启动。

## 版本与下载

| 版本 | 状态 | 获取方式 |
| --- | --- | --- |
| V2.0.0 | 已公开的稳定版 | [Windows 安装包](https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.0/Hephaestus-Setup-2.0.0.exe) · [发布页面](https://github.com/jionbobby-commits/Hephaestus/releases/tag/v2.0.0) |
| V2.0.2-rc.1 | GitHub Pre-release（预发布修复候选，非稳定版） | [Windows 安装包](https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.2-rc.1/Hephaestus-Setup-2.0.2-rc.1.exe) · [发布页面](https://github.com/jionbobby-commits/Hephaestus/releases/tag/v2.0.2-rc.1) |

V2.0.0 安装包大小为 22,645,118 字节，SHA256 为 `D8CB302E652EB40915FD960E1FF52586E4BF260D4A78720407B61F552BADC4F7`。其他历史资产及校验值见 [V2.0.0 校验文件](https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.0/SHA256SUMS.txt)。

2026-12-21 重建的 V2.0.2-rc.1 修复候选更新了已有 GitHub Pre-release 的安装包、便携版、单文件版和校验文件；准确大小与 SHA256 以 [SHA256SUMS.txt](https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.2-rc.1/SHA256SUMS.txt) 和[候选发布说明](docs/release-notes-2.0.2.md)为准。该版本仍是预发布候选，不是稳定版；公开稳定下载仍为 V2.0.0。

> **2026-12-30 V3.0 本机发布候选，未发布：** 本机已构建未签名 `3.0.0-rc.1`，在 TEMP 隔离安装、真实桌面窗口与虚构数据下验收笔记/搜索/主题/附件上传及实际下载、模拟端点受控只读工具与快速停止、备份恢复、V2→V3 覆盖升级和卸载重装数据保留。修复会话并发更新覆盖、`system` 主题首击无效、SSE 开始前快速停止无效；新增 40 项后端及 8 项前端回归，最终隔离全量 426 passed、1 skipped、2 warnings。**正式发布建议仍为 B — BLOCKED**：没有真实模型/干净 Windows VM/签名验收，未上传候选或创建 V3 Release；公开稳定下载仍为 V2.0.0。见[发布就绪矩阵](docs/v3/release-readiness.md)与[12-30 日报](docs/v3/reports/2026-12-30-daily-development-report.md)。
>
> **2026-12-29 数据完整性修复（开发中，未发布）：** R-05 笔记旧 revision 并发覆盖与 R-06 备份缺附件清单绕过均在真实隔离探针复现并修复。update_note 以原子条件 UPDATE/revision CAS 写入，失败与无效标签整笔回滚，状态操作不再覆盖新正文；备份校验一一核对数据库引用、manifest 与真实附件树，恢复前后双验证并失败回滚。新增 29 项回归（8 CAS、21 备份完整性），最终隔离全量 386 passed、1 skipped、2 warnings；TEMP SQLite/虚构附件的备份→恢复、三类损坏拒绝与目标不变已实测。首轮 Linux CI 的 junction_root 错误码断言过窄只修正新测试后通过；签名提交 59db3f8、354464d 已普通推送并 fast-forward 合入 main，两处 CI 均通过。总体 **V3.0 发布门仍 BLOCKED**（真实模型、新候选包/安装与发布材料未完成），未创建 V3 Release 或改 V2 资产。见[发布就绪追踪](docs/v3/release-readiness.md)与[12-29 日报](docs/v3/reports/2026-12-29-daily-development-report.md)。
>
> **2026-12-28 安全边界修复：** R-02 Provider 畸形 usage/响应及异常日志、R-03 FastAPI 422、R-04 settings 任意扩展键明文落库均以合成哨兵先复现（41 项中初始 39 failed、2 passed），再最小修复。修复后新哨兵 41 passed；AI/安全定向 251 passed、1 skipped、2 warnings，隔离全量 357 passed、1 skipped、2 warnings。实际无头桌面 + 临时 SQLite/Windows DPAPI + 本地确定性模拟端点检查 API/SSE/DEBUG 日志/隔离数据盘面未发现合成密钥，重启读回与删除正常。这不是实际第三方模型验收；未改 schema/UI/权限或发布物。R-05 笔记原子并发与 R-06 备份附件完整性仍阻断，**发布门 BLOCKED**，无新 V3 安装包/Release。见[发布就绪追踪](docs/v3/release-readiness.md)与[今日日报](docs/v3/reports/2026-12-28-daily-development-report.md)。
>
> **2026-12-27 发布冲刺审计与密钥隔离：** 自定义 `--data-dir` 现在固定自己的 `secrets/` 与 DPAPI 密钥，不跟随继承的默认/诱饵目录；4 项修复前失败的隔离回归通过，实际无头桌面+隔离 SQLite/DPAPI 的重启读回和删除清除通过；隔离全量 316 passed、1 skipped、2 warnings；功能分支与 main 的 Tests 均通过后，已非强制 fast-forward 到同一签名主修复 `be2399e`。发布审计另确认了异常 usage 日志、422 反射、settings 任意键明文落库、笔记乐观并发、旧备份缺附件段兼容等未修 P1，**V3.0 发布门仍 BLOCKED**，未发布/未建新包；见[发布就绪追踪](docs/v3/release-readiness.md)与[今日日报](docs/v3/reports/2026-12-27-daily-development-report.md)。
>
> **V3.0 开发中，尚未发布。** 2026-12-24 经回归后已快进合入 `main` 的源码包含受控只读工具调用：用户可在下一轮聊天中显式勾选 `search_notes`、`get_note`、`list_tags` 的子集，默认不授权、不暴露工具，工具不写笔记且不返回附件内容。当前仅验证协议适配器、确定性 fake transport 与本机模拟端点，真实 Ollama/付费模型与 Android 原生构建仍未验收；没有 AI 写入/批准/审计/撤销、移动原生客户端或同步。详见 [V3.0 开发基线](docs/v3/README.md)与[本轮报告](docs/v3/reports/2026-12-23-ai-tool-calling-android-validation.md)；稳定下载与既有资产不变。
>
> **2026-12-24 验证加固：** 按 Ollama 原生工具消息的 `type/function.index` 格式回传历史调用，并对齐畸形工具响应；上游 HTTP 错误正文不再通过响应、错误详情或会话消息外泄，仅保留状态与安全端点。本机仍无真实 Ollama 模型可测；详见[今日报告](docs/v3/reports/2026-12-24-daily-development-report.md)。
>
> **2026-12-25 回归修复：** 取消/停止优先于迟到上游失败或异常；普通/工具、同步/SSE 路径保留已停止消息为 `stopped`，不再事后变成错误或输出迟到的上游正文。隔离完整回归 298 passed、1 skipped、2 warnings；另以实际本机无头 FastAPI、临时 SQLite/DPAPI 与本地模拟端点验证迟到 HTTP 500。权限、UI 与发布物未改；真实 Ollama/Android 原生仍未验收，详见[今日日报](docs/v3/reports/2026-12-25-daily-development-report.md)。
>
> **2026-12-26 生命周期加固：** 为 AI assistant 消息增加 owner 层条件更新：停止请求与完成/错误写入竞态时只有一个持久化终态胜出，重复停止幂等，迟到成功/失败不能覆盖已停止消息或恢复旧正文。普通/工具、同步/SSE 路径均在状态转换前受持久化状态栅栏约束；新增 15 项生命周期回归，AI 定向 172 passed、1 skipped、2 warnings，隔离全量 313 passed、1 skipped、2 warnings（271.07s）。另有实际无头 FastAPI/uvicorn、临时 SQLite/DPAPI、本地确定性模拟 Provider 的三组并发停止验证（不是真实模型或桌面 GUI 验收）。未改权限、前端、schema 或发布物；真实 Ollama/Android 原生仍未验收，详见[今日日报](docs/v3/reports/2026-12-26-daily-development-report.md)。

## 工作台

当前源码使用三栏布局，宽窗口并排显示，窄窗口可在列表和编辑区间切换。

| 导航 | 笔记列表 | 阅读与编辑 |
| --- | --- | --- |
| 新建、全部、最近、收藏、标签、回收站 | 标题、摘要、更新时间、标签与收藏状态 | 标题、格式工具栏、正文、标签、附件、保存状态 |

<details><summary>历史版本界面截图</summary>

![Hephaestus 历史界面](docs/assets/screenshot-main.png)

</details>

## 核心功能

- 笔记创建、编辑、收藏、回收站和恢复，支持标签与列表或网格视图。
- 富文本格式、列表、任务清单、链接、图片和表格。
- 多词搜索标题、正文和标签，显示命中摘要。Ctrl + K 聚焦搜索，Enter 打开结果，Esc 清除搜索或关闭弹窗。
- 绿色设计系统、深浅主题、分组设置和响应式布局。
- V2 数据模式支持附件添加、列表、下载、移除及桌面附件维护入口。
- Markdown / TXT 导入，批量导出 Markdown、附件和 JSON 元数据 ZIP。
- 桌面备份与恢复，Web 模式提供备份创建和校验。Windows AI 工作区提供会话、模型选择和助手人格。在线服务需由用户配置。
- 默认分支源码提供受控只读 AI 工具调用（单轮显式授权、过程可见、默认关闭；开发中，尚未发布）；未包含在已发布的 V2 安装包中。

## Windows 安装与升级

1. 下载已公开的安装包，核对对应版本的 SHA256。
2. 双击安装，默认目录为 `%LOCALAPPDATA%\Programs\Hephaestus`。需要 Windows 10/11 x64 和 Microsoft Edge WebView2 Runtime。
3. 升级前创建备份并关闭应用，再运行新安装包。安装目录与 `%LOCALAPPDATA%\Hephaestus` 数据目录分离。
4. 安装后从开始菜单启动。卸载默认保留数据库、附件和日志。

2026-12-21 重建的候选在独立安装目录完成首次安装、覆盖升级、卸载/重装以及 V2.0.0 → 当前候选的数据保留验证。真实打包 EXE 使用虚构内容完成窗口加载、搜索、主题切换与持久化、保存、原生附件上传/下载落盘、批量导出以及重启读取。以上为本机结果，不等同于干净 Windows 环境验收；详见 [Windows 安装说明](docs/windows-desktop.md)和 [2026-12-21 验收报告](docs/reports/2026-12-21-v2.0.2-rc.1-windows-acceptance.md)。

## 技术架构

| 层级 | 技术 |
| --- | --- |
| 前端 | 原生 HTML、CSS、JavaScript |
| 后端 | Python、FastAPI、SQLAlchemy、SQLite |
| 桌面 | pywebview、WebView2、pythonnet |
| 构建 | PyInstaller、Inno Setup |

桌面端在本机启动 FastAPI 服务，通过 pywebview 加载页面。Web 模式默认使用 `data/hephaestus.db`，桌面模式默认使用 `%LOCALAPPDATA%\Hephaestus\hephaestus.db`。

## 数据与备份

数据库、附件、日志和备份保存在本机。在线 AI 服务由用户选择并配置，请留意发送给服务商的内容。项目按单用户工作区设计。

备份和恢复的范围与操作见 [Windows 说明](docs/windows-desktop.md)和[工作台指南](docs/workspace-guide.md)。升级前请保留备份及配套附件。不要在 Issue 中公开真实笔记、数据库或密钥。

## 已知限制

- V2.0.2-rc.1 是预发布候选，不是正式发布版。本轮已在本机确认打包页面加载、原生桥接、附件上传、默认下载实际落盘、批量导出和重启后读取；尚未执行干净 Windows 虚拟机或独立无开发工具机器验收，真实缺少 WebView2 的机器流程未复测。
- ZIP 导出结构、解压完整性与内容已核对，但 ZIP 安全专项尚未验收。当前构建流程未执行代码签名，Windows 可能提示未知发布者；请核对 Release 中的 SHA256。
- 桌面附件维护依赖原生桥接；Web 模式显示相应提示。桌面恢复入口与 Web 模式的能力不同。

## 开发与贡献

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn app.main:app --reload
# 或启动桌面源码
.venv\Scripts\python.exe -m desktop.main
```

Web 地址为 http://127.0.0.1:8000 ，接口文档位于 `/docs`。测试和开发时请使用独立数据目录。

- [开发与 Windows 构建指南](docs/DEVELOPMENT.md)
- [V3.0 开发基线与架构审计](docs/v3/README.md)
- [路线图](docs/ROADMAP.md)
- [贡献指南](CONTRIBUTING.md)
- [问题反馈](https://github.com/jionbobby-commits/Hephaestus/issues)
- [版本更新记录](CHANGELOG.md)
