# 开发指南

本文面向在本机运行、测试和构建 Hephaestus 的开发者。产品与数据安全说明见 [SECURITY.md](SECURITY.md)，Windows 安装与故障排查见 [windows-desktop.md](windows-desktop.md)。

## 环境要求

- Windows 10/11 x64（桌面端）。Web 模式可在 Python 支持的平台运行。
- Python 3.10+；本仓库在本机使用 3.15.2 验证。
- 桌面端运行时需要 Microsoft Edge WebView2 Runtime。
- Node.js 18+ 仅用于前端单元测试和移动端契约测试，运行应用本身不需要 Node。
- 构建安装包需要 Inno Setup 6；构建 EXE 需要 PyInstaller 6。

## 初始化

`powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
`

不要为了跑测试随意升级全部依赖；新增依赖必须有明确用途，并同步更新 requirements.txt 和第三方声明。

## 启动

Web 模式：

`powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --reload
`

打开 http://127.0.0.1:8000 ，接口文档在 /docs。默认数据库是 `data/hephaestus.db`，可用 `HEPHAESTUS_DATABASE_URL` 指向临时库。

桌面模式（源码）：

`powershell
.venv\Scripts\python.exe -m desktop.main
.venv\Scripts\python.exe -m desktop.main --data-dir C:\Temp\heph-dev --port 8765
.venv\Scripts\python.exe -m desktop.main --check-runtime
.venv\Scripts\python.exe -m desktop.main --self-test
`

桌面模式默认数据目录是 `%LOCALAPPDATA%\Hephaestus`。开发和测试请使用 `--data-dir` 指向临时目录，避免污染真实用户数据库。

## 测试

后端：

`powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pytest tests/test_v2_ai_chat.py -q
.venv\Scripts\python.exe -m pytest tests/test_v2_backup.py tests/test_v2_backup_api.py tests/test_v2_backup_ui.py -q
.venv\Scripts\python.exe -m pytest tests/test_security_headers.py -q
.venv\Scripts\python.exe -m pytest tests/test_windows_stability.py -q
`

前端（Node 直接运行，无打包步骤）：

`powershell
node tests/frontend/chat.test.cjs
node tests/frontend/dataport.test.cjs
`

如果 `node` 不在 PATH，可使用本机已安装的 Node 绝对路径。测试文件使用内置 `node:test` 和 `assert`，不需要 npm install。

移动端 DataPort 契约测试与类型检查：

`powershell
cd mobile
node --experimental-strip-types --experimental-sqlite --test tests/contract.test.ts
npx tsc --noEmit
`

语法检查：

`powershell
.venv\Scripts\python.exe -m compileall -q app desktop tests
`

安装包测试需要先构建 `dist/Hephaestus` 和 `dist/installer/Hephaestus-Setup-<版本>.exe`；缺少产物时 `tests/test_installer.py` 自动跳过。安装包测试会使用临时安装目录和临时数据目录，并校验真实 `%LOCALAPPDATA%\Hephaestus\hephaestus.db` 的哈希不变。

## 数据库与备份

`powershell
# 备份（默认写入数据库同级的 backups\，同时生成 .db.manifest.json）
python -m app.v2.backup backup "$env:LOCALAPPDATA\Hephaestus\hephaestus.db"

# 校验（manifest、大小、SHA256、SQLite 完整性、schema）
python -m app.v2.backup verify "$env:LOCALAPPDATA\Hephaestus\backups\hephaestus-YYYYmmdd-HHMMSS.db"

# 恢复（应用应已退出；自动创建已验证的 pre-restore 安全副本）
python -m app.v2.backup restore "$env:LOCALAPPDATA\Hephaestus\backups\hephaestus-YYYYmmdd-HHMMSS.db" "$env:LOCALAPPDATA\Hephaestus\hephaestus.db"
`

模块入口是 `app/v2/backup.py`，返回 JSON 和退出码：成功 0，备份/校验错误 2。开发测试请使用 `tmp_path` 或临时目录，不要对真实用户库执行恢复。

V2.0.2 在核心之上增加了三层：

- `app/db_gate.py`：进程内的读写闸门。普通 API 会话持有读锁；恢复持有写锁并等待所有读请求结束。它是进程内保护，不是跨进程文件锁；因此 Web 模式不开放恢复，桌面端依赖单实例互斥。
- `app/v2/backup_api.py`：`/api/v2/backup/list|create|verify|restore`。恢复要求 `HEPHAESTUS_DESKTOP=1` 且请求体 `confirm` 必须为 `RESTORE`；恢复期间 dispose SQLAlchemy 连接池，完成后重新打开。
- `static/script.js` 的「备份与恢复」对话框：创建、校验、列表、二次确认、`RESTORE` 输入、成功/回滚/失败状态。真实界面测试在 `tests/frontend/backup_ui_verify.py`，pytest 包装为 `tests/test_v2_backup_ui.py`。

恢复流程：验证 manifest → 在目标同目录写 `.restore-*.tmp` → 完整性/schema 校验 → 创建并校验安全副本 → checkpoint/清理目标 `-wal`/`-shm` → `os.replace` → 重新打开并校验。替换后校验失败会自动从安全副本回滚；回滚也失败时保留故障文件并报错。
桌面端启动前会做只读预检：数据库必须是普通文件，非空文件的头部必须是 `SQLite format 3\0`；不通过时 headless 模式输出 `startup_failed` JSON，窗口模式显示中文错误。预检不会删除、截断或重建原数据库，恢复应使用备份流程。数据库被占用等运行时错误由 `app/main.py` 的 `OperationalError` 处理器转换为 503 和稳定错误码。

## Windows 构建

新版工作台资源由 `build/Hephaestus.spec` 从 `static/` 整目录收集。以下命令使用独立候选目录，避免覆盖历史构建。需要 Windows、项目虚拟环境、PyInstaller 6 和 WebView2 Runtime。安装包另需 Inno Setup 6.5 或更高版本。

```powershell
$candidate = Join-Path (Get-Location) 'dist/workspace-candidate'
.venv\Scripts\pyinstaller.exe --noconfirm --distpath "$candidate/onedir" --workpath "$candidate/work-onedir" build\Hephaestus.spec
$env:HEPHAESTUS_ONEFILE = '1'
try {
  .venv\Scripts\pyinstaller.exe --noconfirm --distpath "$candidate/onefile" --workpath "$candidate/work-onefile" build\Hephaestus.spec
} finally {
  Remove-Item Env:HEPHAESTUS_ONEFILE -ErrorAction SilentlyContinue
}
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" "/O$candidate/installer" "/DPayloadDir=$candidate/onedir/Hephaestus" installer\Hephaestus.iss
```

安装包使用 onedir 的 EXE 和 `_internal` 资源。请检查构建命令退出码，使用独立的 `--data-dir` 启动候选并验证界面。默认数据目录不可用于自动化验收。当前构建脚本沿用现有候选版本标识，正式发布前需要单独确定版本和发布渠道。

构建产物位于 dist/，默认由 Git 忽略。安装包使用固定 AppId，升级与卸载保留独立的数据目录。


## 分支与提交

1. 从最新 `main` 创建功能分支，例如 `feat/v2.0.1-stability`；不要直接改 `main`。
2. 保持提交聚焦；数据库、日志、密钥、构建产物和真实用户数据不得提交。
3. 提交前运行完整测试，确认工作区没有意外文件。
4. PR 描述写清目的、兼容性、测试结果和未验证项。
5. 合并使用 `git merge --no-ff` 保留阶段历史；不 force push，不重写已发布历史。

## 目录速查

| 路径 | 作用 |
|---|---|
| `app/main.py` | FastAPI 入口、静态文件、健康检查、发布信息 |
| `app/security_headers.py` | CSP 与浏览器安全头 |
| `app/v2/` | V2 数据层、AI、迁移、bootstrap、备份 |
| `app/v2/ai/chat.py` | 会话、流式生成、停止、锁生命周期 |
| `app/v2/backup.py` | SQLite 备份/校验/恢复 |
| `static/` | 原生 HTML/CSS/JS 前端 |
| `desktop/` | pywebview 桌面入口、服务、数据目录、WebView2 检测 |
| `tests/` | 后端、桌面、AI、备份、安全与安装包测试 |
| `tests/frontend/` | Node 前端单元测试与 WebView2 验收脚本 |
| `build/` | PyInstaller 配置与版本资源 |
| `installer/` | Inno Setup 脚本与中文语言文件 |
| `docs/v2/` | V2 架构、契约、迁移与阶段报告 |

## 常见开发问题

- **pytest 提示缺少模块**：确认使用 `.venv\Scripts\python.exe`，并已安装 requirements.txt。
- **桌面窗口打不开**：先运行 `--check-runtime`；再查看 `%LOCALAPPDATA%\Hephaestus\logs\hephaestus-desktop.log`。
- **测试创建了 data/hephaestus.db**：TestClient 的 lifespan 会执行 `create_db()`；测试结束可删除这个空库，但不要删除用户真实库。
- **安装包测试被跳过**：先构建 dist 产物；这是预期行为，不是测试通过。
- **前端测试报 document is not defined**：确认运行的是 Node 单元测试，而不是浏览器验收脚本。
