# Hephaestus Windows 安装与桌面版（V2.0.2-rc.1 候选）

当前源码与 2026-12-21 重建的 V2.0.2-rc.1 修复候选包含新版三栏工作台。布局、主题和快捷键见[工作台使用指南](workspace-guide.md)。公开稳定版 V2.0.0 仍使用其发布时的界面；本轮已在本机独立临时数据目录中验收重建后的打包窗口、原生桥接、附件上传与默认下载落盘、导出和重启持久化，并完成独立安装目录的首次安装、覆盖升级、卸载/重装数据保留验证。证据与未覆盖项见[本轮验收报告](reports/2026-12-21-v2.0.2-rc.1-windows-acceptance.md)。

Hephaestus 是本地优先的 Windows 笔记与 AI 工作区。V2.0.2-rc.1 在 V2.0.0 的基础上加入
V2 备份/恢复入口、跨进程数据库建议锁和完整 schema 校验；保留固定窗口布局：顶栏和侧栏固定，
只有笔记列表和编辑区内部滚动。后端只监听 127.0.0.1，笔记保存在本机 SQLite 文件，不依赖浏览器。
AI 请求只会发送到用户自己配置的 Provider：本机 Ollama 不出设备，在线 API 由用户明确选择。

> **版本说明：** 当前公开稳定下载仍是 **V2.0.0**。`V2.0.2-rc.1` 是已存在的 GitHub Pre-release 修复候选，不是正式版；2026-12-21 重建并替换同名预发布安装包、便携版、单文件版及校验文件，V2.0.0 等历史资产未动。请从[发布页面](https://github.com/jionbobby-commits/Hephaestus/releases/tag/v2.0.2-rc.1)下载并核对 [SHA256SUMS.txt](https://github.com/jionbobby-commits/Hephaestus/releases/download/v2.0.2-rc.1/SHA256SUMS.txt)。本地重建产物位于 `dist/workspace-release-2.0.2-rc.1/`；本机验收不是干净 Windows 虚拟机验收。2026-12-11 的旧候选构建记录见[历史验证报告](reports/2026-12-11-v2.0.2-rc-validation-report.md)。

## 系统要求

- Windows 10/11 x64
- Microsoft Edge WebView2 Runtime（Windows 10/11 通常已预装）
- 不需要安装 Python，也不需要浏览器

## 窗口布局与滚动

当前源码在宽窗口中显示导航、笔记列表和编辑区。列表与正文各自滚动，顶部搜索和导航保持可见。窄窗口使用菜单和列表与编辑区切换。深浅色主题及快捷键见[工作台使用指南](workspace-guide.md)。公开 V2.0.0 安装包的界面以其发布版本为准。

## 安装版（推荐）

从 V2.0.2-rc.1 Pre-release 下载并运行 **Hephaestus-Setup-2.0.2-rc.1.exe**（预发布候选，不是稳定版；稳定下载仍为 V2.0.0）：

1. 安装程序先检测 WebView2 Runtime；缺失时给出中文提示，并可打开微软官方下载页。
2. 默认安装到 **%LOCALAPPDATA%\Programs\Hephaestus**，按用户安装，不需要管理员权限；
   也可以在选择目录页改成其他位置。
3. 自动创建开始菜单快捷方式；桌面快捷方式为可选项。
4. 安装完成后可直接启动 Hephaestus。

安装程序不允许把程序装进用户数据目录 **%LOCALAPPDATA%\Hephaestus**，
避免卸载时误删数据库。

静默安装（供脚本或批量部署）：

    Hephaestus-Setup-2.0.2-rc.1.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /DIR="D:\Apps\Hephaestus" /TASKS=""

### 覆盖升级

直接运行新版本安装程序即可。安装程序使用固定 AppId，会识别已有安装并覆盖程序文件；
用户数据库在安装目录之外，升级不会覆盖、清空或迁移笔记。升级前建议关闭正在运行的
Hephaestus；安装程序也会尝试关闭占用文件的实例。

不需要先卸载旧版本。

### 卸载

通过“设置 → 应用 → 已安装的应用 → Hephaestus → 卸载”，或开始菜单中的卸载快捷方式。

卸载只删除安装目录内由安装程序写入的文件。以下用户数据默认保留：

    %LOCALAPPDATA%\Hephaestus\hephaestus.db
    %LOCALAPPDATA%\Hephaestus\logs\
    %LOCALAPPDATA%\Hephaestus\config\

如果确定不再需要数据，可在卸载后手动删除 **%LOCALAPPDATA%\Hephaestus**。
卸载程序不会主动删除该目录。

## 便携版

- **Hephaestus-Portable-2.0.2-rc.1.zip**：2026-12-21 预发布候选，解压后运行 **Hephaestus\Hephaestus.exe**，无需安装。
- **Hephaestus-2.0.2-rc.1-onefile.exe**：同版本单文件候选，双击即可运行。公开稳定版仅保留 V2.0.0 及其历史资产。

便携版默认仍然把数据写到 **%LOCALAPPDATA%\Hephaestus**。如果希望数据跟着程序走：

    Hephaestus.exe --data-dir "%~dp0data"

或设置环境变量 **HEPHAESTUS_DATA_DIR**。移动程序目录不会自动移动数据目录。

## WebView2 检测

应用启动时会在导入窗口组件之前检查 WebView2 Runtime：

- 已安装：正常打开窗口。
- 未安装：弹出中文提示，说明需要 WebView2、给出微软官方下载地址，并提示不需要安装 Python；
  点击“是”会打开官方下载页，应用以退出码 2 结束，不会静默崩溃。

命令行检查（适合排障和部署前验证）：

    Hephaestus.exe --check-runtime
    Hephaestus.exe --check-runtime runtime.json

输出 JSON：ok、version、frozen、webview2、download_url。
检测到 WebView2 返回 0，未检测到返回 3。安装程序也会在安装前做同样的注册表检测。

官方下载页：https://developer.microsoft.com/microsoft-edge/webview2/

## Web 页面下载入口

Web 版右上角、搜索框右侧显示「Windows 版」入口，包含 Windows 图标、版本号和安装包大小。
入口读取 GET /api/release，并跳转到 GitHub Release 中的真实安装包；桌面窗口通过 ?desktop=1
自动隐藏该入口，避免桌面用户重复下载。版本号、文件名、大小和下载地址集中在 app/release.py，
发版时只需修改这一处配置并重新构建。

## AI 工作区（Windows 桌面版）

侧栏「AI 助手」进入 AI 工作区。当前 Windows 桌面端已完成 C3 本机验收：

- 支持本机 Ollama（不需要 API Key，数据不出设备）和 OpenAI 兼容在线 Provider；
- 支持会话创建、重命名、归档、删除、重开恢复，消息流式输出、停止生成和重新生成；
- 助手默认名「赫淮斯托斯」，可修改名称、风格、长度和自定义提示词，安全约束固定追加；
- Markdown 渲染会转义原始 HTML，只允许 http/https/mailto 链接，阻止 javascript:；
- capability token 只在本机内存和 pywebview 原生桥中存在，不写入前端存储、URL 或日志；
- Provider 密钥由系统密钥存储（Windows DPAPI）保管，不进入前端缓存、日志或 Git。

C3 验收使用本机 Mock Provider 完成，没有调用真实收费 API，也没有下载大型模型。
在线 Provider 的实际可用性、计费和网络行为需要用户自行配置后验证。
macOS、Linux、Android、iOS 的 AI 原生桥接尚未完成，不能把 Windows 的 AI 能力视为全平台已支持。

## AI 数据与迁移状态

- Windows 全新安装、数据库完全为空时，首次启动会建立 V2 表结构和版本 1 迁移标记，AI 工作区可直接使用。
- 已有笔记或 frontend_state 数据的旧数据库不会被自动迁移，继续以旧版数据模式运行；AI 工作区可能显示迁移待定。
- 真实用户数据库的 B1 迁移尚未在本版本执行。需要迁移时必须使用显式、带备份和校验的 B1 流程，先演练再执行。
- 卸载程序不会删除 %LOCALAPPDATA%\Hephaestus 中的数据库、AI Provider 配置或日志。

## 数据目录与备份

    %LOCALAPPDATA%\Hephaestus\
      hephaestus.db                     # SQLite 数据库（笔记、附件元数据与前端状态）
      attachments\                      # 附件文件，按 stored_name 的相对路径保存
      attachment-maintenance\           # 手动维护的写前日志、历史记录、隔离区与后台任务状态记录（运行维护工具或桌面「附件维护」后出现）
      logs\hephaestus-desktop.log       # 运行日志（自动轮转，不记录笔记正文）
      config\                           # 预留配置目录
      backups\legacy-hephaestus-*.db    # 旧数据库导入前的备份
      backups\hephaestus-*.db           # 应用内备份：数据库
      backups\hephaestus-*.db.manifest.json  # 清单：路径、大小、SHA256
      backups\hephaestus-*.db.attachments\   # 同一次备份的附件目录

- 2026-12-27 开发分支补充：`--data-dir` 选定配置后，DB、附件与 API Key 存储固定到该配置；密钥文件位于 `<选中配置根>/secrets/ai-secrets.json`（Windows 默认用 DPAPI 密文），不会因继承 LOCALAPPDATA、HEPHAESTUS_DATA_DIR 或 HEPHAESTUS_SECRET_DIR 而读写另一配置。备份仍排除密钥文件与日志。此条是开发分支源码增量，不在已发布 V2 安装包中。
- 数据库不会写入 EXE 所在目录、PyInstaller 临时目录或只读目录；移动或重装程序不会丢失笔记。
- Web 模式（uvicorn app.main:app）继续使用原来的 data/hephaestus.db 或 HEPHAESTUS_DATABASE_URL，
  两种模式互不影响。
- 旧版表由 SQLAlchemy create_all 补齐，不会删除或重建已有数据；V2 表只在桌面端数据库完全为空时创建。
- 只要 notes 或 frontend_state 中已有任何一行，启动流程就不会自动创建 V2 表，也不会迁移旧数据。

应用内备份与恢复（V2.0.2-rc.1 候选包及源码包含；V2.0.0 / V2.0.1 历史安装包不含）：

1. 打开右上角「…」→「备份与恢复」。
2. 「创建备份」在 %LOCALAPPDATA%\Hephaestus\backups\ 生成数据库 `hephaestus-*.db`、清单 `.db.manifest.json`，以及附件目录 `.db.attachments\`，三者属于同一份逻辑备份。
3. 「校验」核对 manifest、数据库大小/SHA256/SQLite 完整性/schema，并逐个核对附件路径、大小和 SHA256。
4. 「恢复」需要先确认覆盖，再输入 `RESTORE`。应用会为当前数据库创建并校验 `pre-restore-*.db`，同时把现有附件目录移到 `pre-restore-*` 安全目录；数据库和附件在临时位置校验通过后才整体安装，替换后重新校验；失败时先回滚数据库，成功后恢复旧附件目录，若数据库回滚不可用则保留故障文件和安全副本。
5. 恢复成功后页面自动重新加载。数据库安全副本保留在 backups\；旧附件目录保留为 attachments 同级的隐藏 `.attachments.pre-restore-*` 目录。两者都不会自动删除。

应用内恢复仅桌面版可用；Web 模式会返回 409 并提示使用 CLI。恢复时会持跨进程独占锁，正常会话和备份持共享锁；锁是协作式的，恢复时仍应关闭其他可能写库的程序。

备份边界：

- SHA256 和 manifest 只能证明备份文件与 manifest 一致、发现意外损坏，不能证明备份来源可信。请只恢复自己创建或确认过来源的备份。
- 旧版数据库必须包含 notes 的七个业务字段和 frontend_state 的三个字段；V2 数据库必须包含全部当前 V2 表和列并通过外键检查。缺字段的库会被拒绝。
- note_count 只是提示，不是逐条内容校验；实际校验是 SQLite integrity_check、文件 SHA256 和 schema 结构检查。
- 应用内备份包含数据库和附件文件；旧版本创建的备份可能只有数据库，界面会标记为「仅数据库（旧备份）」，恢复时不会删除现有附件。
- 恢复要求备份中所有附件都可读且校验通过；缺失、损坏、路径非法或大小不符会拒绝恢复，不会降级成「只恢复数据库」。恢复会整体替换 attachments 目录，备份未包含的附件文件不会保留，但旧目录会作为安全副本保留。
- 备份不包含 DPAPI 密钥和日志。manifest 无密码学签名；SHA256 只能证明数据与 manifest 一致，不能证明来源可信。

## 附件管理与存储维护（V2 数据模式，已随 2026-12-21 修复候选打包）

以下入口已随 2026-12-21 重建的 V2.0.2-rc.1 候选包打包；本轮真实打包验收覆盖附件上传、默认下载落盘、批量导出等路径。清理、恢复、到期删除等破坏性维护操作没有作为本轮真实 GUI 验收项，仍须用独立数据目录与副本专项验证。2026-12-16 第三轮增加手动附件存储维护工具（一致性扫描、隔离清理与异常恢复）；2026-12-17 第四轮将该工具接入 Windows 桌面界面「…」→「附件维护」；2026-12-18 第五轮改为后台任务执行并增加后端任务状态与进度反馈；2026-12-19 第七轮增加任务生命周期持久化与异常退出识别，第八轮增加任务状态临时文件只读诊断；这些维护动作不随应用启动自动运行。

- **桌面「附件维护」入口（源码，仅 Windows 桌面版）**：打开右上角「…」→「附件维护」后只读取基本信息，不会自动扫描或清理；需手动点击「只读扫描」。界面显示数据库、附件根目录与维护目录、隔离区占用，按 normal/unreferenced/missing/temporary/path_invalid/inaccessible/anomalous 分类的数量与占用、异常项及原因、清理预览、待恢复操作、维护操作记录和历史。
- **后台任务与生命周期**：只读扫描、隔离清理、两种恢复和到期隔离清理均由 desktop/maintenance.py 中的单个后台工作线程执行，核心算法仍为 app/v2/attachment_maintenance.py。桥接方法立即返回任务快照（job_id、动作、状态、阶段、消息、计数、错误和终态结果），前端轮询 attachment_maintenance_job_status 读取后端维护的任务状态；任务状态不依赖前端弹窗或页面局部状态。同一时间只能运行一个维护任务：相同动作和参数的重复提交返回现有任务，其他操作在任务进行时返回 maintenance_busy 并附带当前任务快照。关闭「附件维护」弹窗或刷新页面只停止前端轮询，不取消后端任务；重新打开或刷新后会重新读取当前任务并继续显示。应用关闭时会阻止新任务并等待当前任务结束，没有强制取消机制。
- **任务状态持久化与异常退出识别（2026-12-19，源码）**：后台任务生命周期以独立 JSON 文件原子保存到 `attachment-maintenance\job-state.json`（遵循 HEPHAESTUS_ATTACHMENT_MAINTENANCE_DIR 覆盖），不新增数据库，也不保存附件内容、笔记正文、确认令牌、Capability Token、密钥或完整异常堆栈。记录包含 job_id、操作类型、创建/开始/更新/结束时间、阶段、状态、已知成功/失败/跳过数量、必要错误代码、脱敏后的失败摘要和安全结果摘要。写入使用同目录临时文件、fsync 和原子替换；仅当当前任务仍是该 job_id 时才更新，终态先持久化再对外发布，持久化失败不会把任务显示为成功。应用启动时读取上次记录：succeeded/partial_failure/failed/waiting_recovery 正常显示最终结果或错误；上次为 queued/running 时转为 interrupted（上次任务异常中断、结果未知），并结合现有维护操作日志和待恢复记录提示用户先检查、重新扫描；记录损坏或无法读取时显示结果未知且不覆盖原记录。启动恢复只恢复任务状态和人工操作入口，绝不自动重放 CLEAN、PURGE-EXPIRED、隔离、恢复或删除，也不绕过确认令牌；现有 RECOVER/RESTORE 流程仍需人工输入确认词。上次扫描的详细异常项不会持久化，需重新执行只读扫描获取当前详情和清理令牌。界面会显示“上次任务异常中断”“结果未知”标记和说明，结果未知时不展示成功数量、已处理数量或进度百分比；存在待恢复操作时继续显示人工恢复入口。
- **任务状态临时文件只读诊断（2026-12-19 第八轮，源码）**：打开或刷新「附件维护」读取基本信息时，只读检查维护目录中名称严格符合 `.job-state.json.<32 位小写十六进制>.tmp` 的条目。只通过 lstat 获取普通文件的数量、大小和修改时间；超过 24 小时阈值的在界面显示“待检查”和人工检查提示。近期文件可能正在使用，修改时间在未来或无法确认的文件也不判定为残留。符号链接、目录、其他非普通文件和无法读取元数据的匹配项只报告异常，拒绝跟随链接，不读取文件内容。临时文件内容永不解析为任务记录，不用于覆盖正式 job-state.json，也不作为上次任务成功或失败的依据。诊断过程不创建、删除、移动、隔离或修改任何文件，不改变正式任务状态、数据库、附件或维护日志，不自动清理；请人工检查后再决定处理方式。
- **状态与进度边界**：任务状态包括等待执行（queued）、正在执行（running，阶段为正在扫描/正在校验/正在隔离/正在恢复/正在清理到期文件）、操作成功（succeeded）、部分失败（partial_failure）、操作失败（failed）、等待人工恢复（waiting_recovery）和上次任务异常中断（interrupted，携带结果未知标记）。核心维护算法没有逐项进度回调，因此运行中不伪造百分比或已处理数量：只读扫描完成后给出检查文件总数；恢复和到期清理在开始前尽力读取可核对的总数量；隔离清理需在独占锁内重新扫描并校验令牌，运行中只显示阶段。结束后的成功、跳过、失败数量、失败原因以及是否存在待恢复操作均由后端结果计算，部分成功不会显示为全部成功；等待人工恢复时界面提供明确的恢复入口。轮询暂时失败只提示任务可能仍在后台执行并稍后重试，不将其视为任务已取消。
- **写操作与确认**：清理预览会列出可隔离项并生成确认令牌。隔离清理需先确认风险说明，再输入 `CLEAN`；执行时在数据库写入闸门和独占文件锁内重新扫描并校验令牌，扫描结果过期会拒绝。恢复未完成操作输入 `RECOVER`；按操作编号恢复指定操作输入 `RESTORE`；永久删除到期隔离文件输入 `PURGE-EXPIRED`。确认词由桌面桥接再次校验；操作进行期间冲突按钮禁用，任务结束后需要重新扫描后才能再次隔离清理。
- **安全边界与关闭行为**：界面只通过 pywebview 固定 js_api 方法调用维护模块，不接受任意路径参数，不新增 HTTP API，前端不直接操作本地文件系统；Web 模式仅提示该入口只能在 Windows 桌面版使用。后台任务仍通过核心算法进入数据库写入闸门和数据库独占锁，不会绕过事务和文件安全机制。任务状态记录只是应用自身的生命周期记录，不是数据库备份、操作日志或可信清单，不能替代维护写前日志和隔离恢复；记录损坏时不会自动删除或重建它。关闭窗口时先禁止新的维护操作，并等待当前后台任务完成后才销毁窗口，不会强制终止任务；如果进程在此之前异常退出，下次启动只识别为中断任务，不会自动重放。当前界面和桥接已在 2026-12-21 重建候选中；本轮打包验收未执行清理、恢复或到期删除，不能把界面可见或单元测试当作这些破坏性流程的实机验证。
- 只有 V2 数据模式的笔记才会显示可用的附件区域；旧版兼容模式只显示提示，不影响笔记编辑和保存。
- 编辑正文下方可点击「添加附件」选择一个或多个本地文件。列表显示文件名、类型、大小，图片附件显示缩略图；图片可预览，任何附件都可下载。移除附件前会二次确认，并提示共享附件是否会被保留。
- 附件实际保存到 %LOCALAPPDATA%\Hephaestus\attachments\（可用 HEPHAESTUS_ATTACHMENT_DIR 覆盖）；用户文件名仅用于显示，实际文件名为服务端生成的 UUID。单文件默认上限 20 MiB（HEPHAESTUS_ATTACHMENT_MAX_BYTES 可调），超限上传返回 413。
- 只有 PNG、JPEG、GIF、WebP、BMP 图片允许内联预览；PDF、音频、文档、HTML、SVG、脚本和其他格式只能下载，服务端会强制 Content-Disposition: attachment 并附加沙箱 CSP。
- 上传先写临时文件并校验，再登记数据库；读取/下载前核对文件大小和 SHA256，不匹配会拒绝返回。移除一个笔记的附件时，若该附件仍被其他笔记引用，只解除关联；只有最后一个关联被移除时才删除文件与记录。永久删除笔记会清理不再被任何笔记引用的附件元数据，并在数据库提交后删除对应文件；仍被其他笔记共享的附件保留，回收站软删除不触发清理。
- 应用内备份会把数据库登记且存在的附件一起打包；如果数据库登记了缺失、损坏或哈希不符的附件，创建备份会报错。未登记在数据库中的附件文件不会被自动纳入备份，也没有后台任务自动清理它们；永久删除笔记只清理本次删除后不再被任何笔记引用的已登记附件。
- 手动维护工具（源码运行，默认只读扫描）：`python -m app.v2.attachment_maintenance --database "%LOCALAPPDATA%\Hephaestus\hephaestus.db" --attachment-dir "%LOCALAPPDATA%\Hephaestus\attachments" scan`。输出区分 normal、unreferenced、missing、temporary、path_invalid、inaccessible、anomalous，并给出数量、字节数、原因和 cleanup_preview（含 confirmation_token）。扫描不创建目录或锁文件，也不移动/删除文件；请先退出或暂停会写库的程序，避免扫描遇到 database_locked。正式执行清理前先用临时数据库或副本验证流程；桌面版也可通过上述「附件维护」界面在后台调用同一能力（不改变核心算法的锁、确认令牌和写前日志），CLI 仍适用于开发与应急排查。本工具与桌面界面已封装进 2026-12-21 重建候选；本轮未执行破坏性清理或恢复演练。
- 隔离清理：执行 `clean --confirm "<scan 输出的 confirmation_token>"` 需要精确确认。它在读闸门写锁与数据库独占 OS 文件锁内重新扫描，拒绝数据库仍引用、状态不明、最近临时文件或无法访问的对象，只用同卷 `os.rename` 把可清理文件移入 `%LOCALAPPDATA%\Hephaestus\attachment-maintenance\quarantine\<操作编号>\...`，不复制后删除、不覆盖；任何单项失败保留源文件并记录。隔离文件默认保留 30 天（HEPHAESTUS_ATTACHMENT_QUARANTINE_DAYS，1–3650），临时文件默认宽限期 24 小时（HEPHAESTUS_ATTACHMENT_TEMP_GRACE_SECONDS）。维护目录可用 HEPHAESTUS_ATTACHMENT_MAINTENANCE_DIR 覆盖，但不得位于附件根目录内部。
- 异常恢复与永久清理：每次清理前的写前日志在 `attachment-maintenance\operations\<操作编号>.json`，操作记录追加到 `attachment-maintenance\history.jsonl`。`scan` 会显示 pending_operations 与 pending_recovery，存在未完成或无法读取的操作时 `clean` 会拒绝执行。`recover --confirm RECOVER` 恢复被中断的清理（移回隔离文件，操作变为 rolled_back）；`restore --operation-id <编号> --confirm RESTORE` 可恢复指定操作（终态操作为 restored）。若源文件与隔离文件同时存在、都缺失、校验不符或无法访问，会保留现场并标记 recovery_incomplete，修复后可再次运行恢复。`purge --confirm PURGE-EXPIRED` 仅在无待恢复/损坏记录时，永久删除终态操作中超过保留期且重新校验通过的隔离文件，删除后不可恢复；应用启动时绝不自动执行。日志只包含操作编号、相对路径、数量、大小、错误码和原因，不包含笔记正文或密钥。

旧版/无界面方式（先完全退出 Hephaestus）：

下面的手工复制只用于没有附件的旧环境或应急排查，不是完整备份；它不会校验数据库与附件的一致性。有附件时请使用应用内「备份与恢复」。

    Copy-Item "$env:LOCALAPPDATA\Hephaestus\hephaestus.db" "D:\Backup\hephaestus-$(Get-Date -Format yyyyMMdd).db"

如果同目录存在 hephaestus.db-wal / hephaestus.db-shm，请一起复制。如果有 attachments\，必须在同一停机窗口内与数据库一起复制到备份目录。

恢复：退出应用后，把备份文件复制回 **%LOCALAPPDATA%\Hephaestus\hephaestus.db**，并把备份的 attachments\ 放回 **%LOCALAPPDATA%\Hephaestus\attachments\**。两者必须来自同一个备份，否则可能出现数据库记录指向不存在或内容不一致的附件。

### 导入旧数据

1. 自动导入：首次启动且目标数据库不存在时，会检查程序目录旁的 data/hephaestus.db，
   其中存在笔记才导入；
2. 手动导入：Hephaestus.exe --import-db "D:\旧路径\hephaestus.db"。

导入流程先做 SQLite 文件头、PRAGMA integrity_check 和 notes 表校验，再把原文件备份到
backups\，最后原子替换目标数据库。任何一步失败都不会修改或删除原数据库。

## 从源码运行

    .venv\Scripts\python.exe -m desktop.main

命令行参数：

| 参数 | 说明 |
|---|---|
| --data-dir PATH | 指定数据目录；正常窗口启动默认 %LOCALAPPDATA%\Hephaestus，headless 与 self-test 必须显式指定隔离临时目录 |
| --port PORT | 指定本地服务端口（默认自动选择空闲端口） |
| --import-db PATH | 从旧的 Hephaestus SQLite 数据库导入数据 |
| --startup-timeout SEC | 本地服务启动超时时间 |
| --headless | 只启动后端不打开窗口，输出 JSON 信息；必须同时显式指定 --data-dir 临时目录，漏写返回 2 且不初始化任何配置 |
| --self-test REPORT | 启动后端做自检并写入 JSON 报告，成功返回 0；必须同时显式指定 --data-dir 临时目录，漏写返回 2 且不初始化任何配置 |
| --check-runtime [REPORT] | 检测 WebView2，输出 JSON，可选写入报告文件 |
| --version | 输出版本号 |

只有正常窗口启动保留默认用户目录。自检和无窗口自动化只接受显式 --data-dir，不接受继承的 HEPHAESTUS_DATA_DIR 等环境变量回退；缺少参数时在设置日志、创建目录、初始化数据库前退出 2，自检报告的 code 为 explicit_data_dir_required。正常窗口启动的默认配置行为不变。此项为 2026-12-31 源码加固，未重建本轮冻结的 RC.1 产物。

## 关闭与保存

关闭窗口时，如果已有附件维护后台任务在执行，桌面端会先阻止新的维护操作并等待当前任务完成
（不会强制取消；等待期间窗口保持打开），再触发前端 pagehide 并等待约 0.9 秒（前端保存有
350ms 防抖），让最后一次编辑写入后端，然后停止本地服务并退出进程。关闭「附件维护」弹窗或
刷新页面只停止前端轮询，不会中断已在后台执行的维护任务。如果后端在运行中异常退出，窗口会
弹出提示并给出日志路径。

## 打包与发布

前置：项目虚拟环境、Pillow（生成图标）、Inno Setup 6.5+。

    # 1. 生成正式图标（Pillow）
    .venv\Scripts\python.exe tools\make_icon.py

    # 2. 版本号必须与 VERSION 一致；候选包构建到独立目录，不能覆盖稳定版产物
    $rc = Join-Path $PWD "dist\workspace-release-2.0.2-rc.1"

    # 3. onedir（安装包使用这个产物）
    .venv\Scripts\pyinstaller.exe --noconfirm --clean --distpath "$rc\onedir" --workpath "$rc\build-onedir" build\Hephaestus.spec

    # 4. onefile
    $env:HEPHAESTUS_ONEFILE = "1"
    .venv\Scripts\pyinstaller.exe --noconfirm --clean --distpath "$rc\onefile" --workpath "$rc\build-onefile" build\Hephaestus.spec
    Remove-Item Env:HEPHAESTUS_ONEFILE
    Copy-Item "$rc\onefile\Hephaestus.exe" "$rc\Hephaestus-2.0.2-rc.1-onefile.exe"

    # 5. 安装包（需要 Inno Setup 6 的 ISCC.exe；/O 必须是绝对路径）
    & "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" /Qp "/DPayloadDir=$rc\onedir\Hephaestus" "/O$rc\installer" installer\Hephaestus.iss

    # 6. 便携版与校验和
    Compress-Archive -Path "$rc\onedir\Hephaestus" -DestinationPath "$rc\Hephaestus-Portable-2.0.2-rc.1.zip" -Force
    Get-FileHash "$rc\installer\Hephaestus-Setup-2.0.2-rc.1.exe", "$rc\Hephaestus-Portable-2.0.2-rc.1.zip", "$rc\Hephaestus-2.0.2-rc.1-onefile.exe", "$rc\onedir\Hephaestus\Hephaestus.exe" -Algorithm SHA256

当前公开稳定版仍是 **V2.0.0**。本轮把 V2.0.2-rc.1 修复候选重建到独立目录 `dist\workspace-release-2.0.2-rc.1\`，用 `SHA256SUMS.txt` 记录四个本地产物（安装包、便携 ZIP、单文件 EXE 和 onedir 的 Hephaestus.exe）。发布时只替换已有 v2.0.2-rc.1 Pre-release 的同名资产并核对远端大小/SHA256；不得把候选复制到 `dist\installer`、覆盖 V2.0.0/v1.3.0 等历史资产，或宣传为正式稳定版。

- 打包配置：build/Hephaestus.spec，入口 desktop_launcher.py，静态资源 static/ 会一起打包。
- 版本信息：VERSION、desktop/__init__.py、build/version_info.txt 和安装脚本中的版本号需要一致。
- 不包含用户数据库，不包含测试依赖。
- 安装包使用 installer/ChineseSimplified.isl（来自 Inno Setup 官方仓库的简体中文翻译）。
- 目标机器不需要安装 Python，但需要 WebView2 Runtime。

## 故障排查

| 现象 | 处理 |
|---|---|
| 提示缺少 WebView2 | 按提示打开微软官方下载页安装 Runtime，然后重试；可用 --check-runtime 验证 |
| 安装时提示不能装到用户数据目录 | 换一个安装目录；%LOCALAPPDATA%\Hephaestus 专用于保存笔记数据库 |
| SmartScreen 提示“未知发布者” | 当前安装包未做代码签名，确认文件 SHA256 与发布说明一致后再运行 |
| 提示“Hephaestus 已在运行” | 已有实例占用单实例锁，切换到已打开的窗口 |
| 启动失败并提示端口/服务错误 | 查看 logs\hephaestus-desktop.log，或用 --port 指定端口 |
| 数据看起来是旧的 | 确认数据目录：默认 %LOCALAPPDATA%\Hephaestus，可用 --data-dir 或 HEPHAESTUS_DATA_DIR 覆盖 |
| 数据库被占用或写入失败 | 关闭其他正在使用该数据库的进程，检查数据目录写权限；应用不会强杀或重建数据库 |
| 升级后想回到旧版本 | 先用应用内「备份与恢复」备份数据库和附件，再运行旧版安装程序；数据库结构向前兼容，但降级前务必备份 |
| 需要脚本化验证 | Hephaestus.exe --self-test report.json --data-dir 临时目录 |

日志默认位于 **%LOCALAPPDATA%\Hephaestus\logs\hephaestus-desktop.log**，最多保留 3 个 1MB 轮转文件。

## 测试

    .venv\Scripts\python.exe -m pytest -q

- tests/test_api.py：Web API
- tests/test_desktop.py：桌面端路径、WebView2 检测、单实例、旧库导入、后端启动、持久化和自检
- tests/test_healthcheck.py：健康检查地址规范化、失败分类、慢启动、宽限期、瞬时抖动、线程退出和关停不误报
- tests/test_installer.py：静默安装、启动、写入笔记、覆盖升级、卸载保留数据、重装读取旧数据
- tests/test_v2_ai*.py、tests/test_v2_bootstrap.py：AI 安全、人格、流式会话、停止/重开、空库 bootstrap 和旧库不自动迁移
- tests/frontend/c3_chat_ui_verify.py：真实 WebView2 的 C3 AI 验收（Mock Provider）

安装包测试优先使用 `dist/workspace-release-2.0.2-rc.1/` 中的 2026-12-21 重建候选，或在运行 pytest 前用 `HEPHAESTUS_TEST_ONEDIR` 和 `HEPHAESTUS_TEST_INSTALLER` 显式指定 onedir EXE 与安装包。脚本默认回退可能指向历史候选 `dist/release-candidate/v<版本>/`、`dist/Hephaestus`、`dist/installer/Hephaestus-Setup-<版本>.exe`；执行安装包验收前务必核对文件大小/SHA256 与本轮 `SHA256SUMS.txt` 一致，避免把旧构建当作新产物。缺少产物时安装包测试整体跳过，其余测试不受影响。
