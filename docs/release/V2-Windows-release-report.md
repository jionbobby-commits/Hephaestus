# Hephaestus V2.0.0 Windows 发布报告

- 报告日期：2026-11-29
- 发布分支：`main`
- 发布代码提交：`b83ed202a302f26f0c11245e741abfef588d7633`
- 发布标签：`v2.0.0`
- 真实用户数据库：未迁移、未修改（校验值见第 11 节）

## 1. 主分支合并前后

| 项目 | 合并前 | 合并后 |
|---|---|---|
| `main` | `82045834f4ff2d864a2ead14d5f423d734fe9b4d` | `bab18f928b497e5e73c5978a47e019b4d7559f64` |
| 发布提交 | — | `b83ed202a302f26f0c11245e741abfef588d7633` |
| 工作区 | 干净 | 干净 |

合并方式为 `git merge --no-ff feat/v2-cross-platform`，没有冲突，没有强制推送、重置或改写历史。合并提交的两个父提交分别是 `5dea41b`（main 上的构建缓存清理）和 `45c7b8d`（V2 源分支）。

## 2. 源分支与提交范围

- 源分支：`feat/v2-cross-platform`
- 源分支已知提交：`45c7b8d9d4ca7a8266dec683ff83fc2ebb99aab3`
- 合并基点：`3e341a5aeb486fb825fae2f71a0c9f7955ba040f`
- 纳入提交：`3e341a5..45c7b8d`，共 21 个提交
- 关键提交：`e07fd69`（C3 实现）、`ba16227`（文档索引）、`ceb17c8`（C3 完成报告）、`45c7b8d`（Provider 测试范围澄清）

## 3. 合并统计

`git diff --stat 82045834..bab18f9`：213 个文件，+19,288 / −57,338 行。

删除量主要来自停止跟踪误提交的 `mobile/node_modules` 构建缓存（`5dea41b` 已先从索引移除，文件仍保留在本地并被忽略），不是业务代码删除。C3 的 AI 工作区、人格设置、桌面桥接、V2 API、迁移与测试均保留。

## 4. 测试结果

最终在本机 `.venv` 中执行：

```text
.venv/Scripts/python.exe -m pytest -q
161 passed, 1 skipped, 1 warning in 183.68s
```

- skipped：`test_file_secret_store_fails_closed_without_dpapi`。该用例只在没有 DPAPI 的环境验证失败关闭；当前 Windows 上 DPAPI 可用，因此按设计跳过。
- warning：`StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead`。
- 未删除、未跳过任何原有测试来制造通过结果。

补充验证：

| 验证 | 结果 |
|---|---|
| 安装包测试 `tests/test_installer.py` | 2 passed（14.48s） |
| 打包 AI 验收 `tests/frontend/v2_packaged_ai_verify.py` | 28/28 通过 |
| WebView2 C3 UI 验收（main） | 22/22 通过 |
| WebView2 C3 UI 验收（reopen） | 9/9 通过，failed_checks 为空 |
| Node 聊天单元测试 | 5 passed |
| 移动端契约测试 | 6 passed，`tsc --noEmit` 通过 |
| `compileall` / `node --check` | 通过 |

## 5. EXE 与 onedir

- 目录：`dist/Hephaestus/`
- 主程序：`dist/Hephaestus/Hephaestus.exe`
- 大小：12,167,332 字节
- SHA256：`7e96f51637f4553e3b1637bc9d722016feac574bfac49ee9a506bc9deb6f2253`
- onedir 总文件数：102
- onedir 总大小：44,278,098 字节
- 文件版本 / 产品版本：2.0.0 / 2.0.0；RAW 版本 2.0.0.0
- 无控制台窗口；`--version` 输出 `Hephaestus 2.0.0`
- `--check-runtime` 返回 `ok: true`，本机 WebView2 版本 158.0.4370.45

## 6. 安装包

- 路径：`dist/installer/Hephaestus-Setup-2.0.0.exe`
- 大小：22,645,118 字节（21.6 MB）
- SHA256：`d8cb302e652eb40915fd960e1ff52586e4bf260d4a78720407b61f552badc4f7`
- 文件说明：Hephaestus 2.0.0 安装程序；FileVersion/ProductVersion 2.0.0
- Inno Setup 6.7.3 构建；固定 AppId；默认按用户安装到 `%LOCALAPPDATA%\Programs\Hephaestus`
- 中文安装向导，支持自选目录、开始菜单快捷方式、可选桌面快捷方式
- 安装前检测 WebView2 Runtime；缺失时给出中文说明和微软官方下载入口
- 不包含用户数据库、测试数据库、日志、API Key 或 Token
- 卸载默认只删除程序文件，保留 `%LOCALAPPDATA%\Hephaestus` 中的用户数据
- Authenticode 状态：NotSigned（未做代码签名）

## 7. 文件大小与 SHA256

| 文件 | 大小（字节） | SHA256 |
|---|---:|---|
| Hephaestus-Setup-2.0.0.exe | 22,645,118 | `d8cb302e652eb40915fd960e1ff52586e4bf260d4a78720407b61f552badc4f7` |
| Hephaestus-Portable-2.0.0.zip | 24,347,230 | `6aea8d945e933251e60706fb2b23bd4ce3d0d34b2e60eb0dd882fc3684df76bf` |
| Hephaestus-2.0.0-onefile.exe | 24,527,279 | `134d3939ac9a136c1b9392f99a68e400ef84c4ece8b1d8c8f3bafca0e21b2a0c` |
| Hephaestus.exe（onedir 主程序） | 12,167,332 | `7e96f51637f4553e3b1637bc9d722016feac574bfac49ee9a506bc9deb6f2253` |

`dist/SHA256SUMS.txt` 包含前三个发布文件和 onedir 主程序的校验值。便携 ZIP 共 102 个条目，不含 `.db`、`.sqlite` 或 `.log`。

## 8. 全新安装验证

使用最终安装包静默安装到独立临时目录：

```text
Hephaestus-Setup-2.0.0.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /DIR=<临时目录>
```

结果：

- 安装进程退出码 0。
- 安装目录存在 `Hephaestus.exe`、`_internal/static/index.html`、README、VERSION（2.0.0）。
- 安装目录中没有 `.db` 或 `.log` 文件。
- 开始菜单快捷方式创建成功。
- 以 `--data-dir <临时数据目录>` 启动真实 GUI：窗口 1280×820，标题 Hephaestus，AI 助手侧栏可见。
- 关闭窗口退出码 0，数据目录生成数据库。
- 卸载后程序文件与快捷方式移除，数据目录和数据库保留。

## 9. 覆盖升级验证

使用真实的 V1.3.0 安装包先安装到临时目录，再覆盖安装 V2.0.0：

- 升级前版本：`Hephaestus 1.3.0`
- 升级后版本：`Hephaestus 2.0.0`
- 升级前后数据库 SHA256：`70903f70eb1615c8f0820cedbf0e08b213fa205cfb12a90a28f061e9a3bc6ef9`，完全一致
- 首次启动 V2 后数据库 SHA256 仍一致
- 笔记 1 → 1；`frontend_state` 1 → 1
- keyword 搜索仍命中 1 条；收藏筛选仍为 1 条；前端状态仍为已初始化
- `/api/v2/status` 返回 `data_mode: legacy`
- 升级前后 `v2_*` 表数量均为 0：已有旧库没有被自动迁移或改写
- 卸载后数据库与笔记仍保留

这说明真实旧版安装包升级到 V2.0.0 时，程序文件更新而用户数据不被覆盖。

## 10. Windows AI 功能验证

- 打包验收直接启动最终 `dist/Hephaestus/Hephaestus.exe --headless`，使用临时数据目录和本机回环 Mock Ollama。
- 共 28 项检查全部通过：健康检查、V2 状态、Provider/模型、会话创建、流式消息、SSE 分块、停止、重新生成、设置持久化、旧库不被自动迁移等。
- WebView2 真实 UI 验收覆盖：会话新建/重命名/删除/归档/取消归档、流式输出、停止、重新生成、人格预览与保存、Provider 配置、刷新恢复、重开后恢复。
- 未调用任何真实收费 AI API；在线 Provider 只用 Mock/本机接口验证。
- 普通浏览器默认不注入 Capability Token，AI 不可用是设计行为，不是本次发布缺陷。

## 11. 数据完整性

测试前后校验，未修改真实用户数据：

| 文件 | 大小 | SHA256 |
|---|---:|---|
| `C:/Users/Bobby-Zhang/AppData/Local/Hephaestus/hephaestus.db` | 16,384 | `e16595ccf1da0739d40a840ecb71557918d9d416f6a9b470fc9d36bf27aa8ef4` |
| `D:/Users/Bobby-Zhang/Documents/Hephaestus/data/b3-drill/drill.db` | 90,112 | `e5e5f510b7b1b057e1afdebf753661711d5653c771b9450df8eb78714c399a1b` |

安装/升级/卸载测试均使用临时数据目录；真实用户数据库没有被迁移、清空、覆盖或删除。安装程序测试也对比了真实数据库哈希，前后一致。

## 12. GitHub 推送

- 发布提交：`b83ed202a302f26f0c11245e741abfef588d7633`（`release: Hephaestus V2.0.0 Windows desktop`）
- 提交父节点：`bab18f9`
- 变更：21 个文件，+781 / −45
- 推送方式：普通非强制推送
- 推送结果：`8204583..b83ed20 main -> main`
- 推送后 `git rev-parse main origin/main` 均为 `b83ed202a302f26f0c11245e741abfef588d7633`
- 发布时代码工作区干净；本报告作为后续文档提交推送
- 未修改其他分支，未强制推送，未改写历史

## 13. GitHub Release

- 页面：https://github.com/jionbobby-commits/Hephaestus/releases/tag/v2.0.0
- Release ID：`462240213`
- 标签：`v2.0.0`，指向 `b83ed202a302f26f0c11245e741abfef588d7633`
- 状态：已发布（draft=false，prerelease=false）
- 说明正文：与 `docs/release-notes-2.0.0.md` 一致

| 附件 | 大小（字节） | 下载地址 |
|---|---:|---|
| Hephaestus-Setup-2.0.0.exe | 22,645,118 | https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.0/Hephaestus-Setup-2.0.0.exe |
| Hephaestus-Portable-2.0.0.zip | 24,347,230 | https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.0/Hephaestus-Portable-2.0.0.zip |
| Hephaestus-2.0.0-onefile.exe | 24,527,279 | https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.0/Hephaestus-2.0.0-onefile.exe |
| SHA256SUMS.txt | 410 | https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.0/SHA256SUMS.txt |

四个附件状态均为 `uploaded`，大小与本地产物一致。远端校验文件内容与本地一致（GitHub 下载会将换行规范为 CRLF，逐行内容相同）。

## 14. 未完成项与风险

- 安装包与 EXE 未做代码签名，Windows SmartScreen 可能提示未知发布者；不声称已通过签名认证。
- 未在全新 Windows 虚拟机中执行安装验证；当前验证在本机独立临时目录和临时数据库完成。
- WebView2 缺失流程只做了自动化模拟，未在真实缺少 Runtime 的机器上执行。
- 未调用真实收费在线 AI API；Provider 结论基于 Mock 与本机接口。
- 真实用户数据库迁移尚未执行；V2 只对完全空的数据库做一次性初始化，旧库保持 legacy。
- macOS/Linux/Android/iOS 的 AI 原生桥接未完成，不声称可用。
- `app/release.py` 中安装包大小是界面展示提示值（22,646,293），最终安装包为 22,645,118 字节，显示同为 21.6 MB。
- 全量测试存在 Starlette 关于 httpx/testclient 的弃用警告，不影响本次结果。
- 未做正式代码签名、公证、自动更新或崩溃上报。
