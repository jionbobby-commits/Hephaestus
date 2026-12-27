# 安全说明

> **2026-12-27 开发分支警告：** 本页是 V2.0.2-rc.1 已发布候选的安全边界与设计说明，不表示当前 V3 开发分支已通过密钥/数据安全审计。今日只修复自定义数据目录的密钥存储隔离；只读审计以合成 sentinel 复现了异常 usage traceback 进服务端日志、422 非常规形状回显、settings 任意额外键明文写库（P1 未修），以及笔记并发旧 revision 覆盖和备份附件段兼容绕过两项 P1。**V3.0 发布门 BLOCKED**，完整代码位置、证据、边界见[发布就绪追踪](v3/release-readiness.md)。

本文描述 Hephaestus V2.0.2-rc.1（GitHub Pre-release 修复候选）的实际安全边界。它不是对公网部署的承诺；当前产品是单用户、单工作区的本机应用。公开稳定下载仍为 V2.0.0；V2.0.1 未发布，V2.0.2-rc.1 于 2026-12-21 在本机重建并更新已有预发布资产，仍是候选而非正式版。

## 信任边界

- 后端默认只监听 `127.0.0.1`，桌面版自动选择本机端口。
- 本机用户被视为可信主体；应用没有登录、角色或多人隔离。
- 传统笔记 API（`/notes`、`/api/state`）没有身份认证，依赖“只在本机监听”这一边界。不要在公网、共享反向代理或不可信局域网中暴露。
- AI API（`/api/v2/ai/*`）额外要求每进程 capability token，并校验 Host/Origin/Referer；普通浏览器无法安全取得 token，因此 Web 端 AI 默认不可用。

## 浏览器安全头与 CSP

`app/security_headers.py` 为每个 HTTP 响应添加：

| 响应头 | 值 | 目的 |
|---|---|---|
| `Content-Security-Policy` | 见下 | 限制脚本、连接、框架和对象 |
| `X-Content-Type-Options` | `nosniff` | 禁止 MIME 嗅探 |
| `X-Frame-Options` | `DENY` | 禁止被 iframe 嵌入 |
| `Referrer-Policy` | `no-referrer` | 不向外部站点泄露来源 |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=(), payment=(), usb=()` | 关闭未使用的浏览器能力 |
| `Cross-Origin-Opener-Policy` | `same-origin` | 隔离跨源窗口引用 |
| `Cross-Origin-Resource-Policy` | `same-origin` | 阻止跨源读取资源 |

应用页面策略：

```text
default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none';
frame-src 'none'; form-action 'self'; script-src 'self';
style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:;
font-src 'self' data:; connect-src 'self'; worker-src 'none'
```

- 不使用 `unsafe-eval`，不允许内联 `<script>`，不允许外部脚本。
- `style-src 'unsafe-inline'` 是现有界面的兼容取舍：页面大量使用 `style` 属性和动态进度条。残余风险限于 CSS 注入/界面伪造，不能执行 JavaScript；后续可逐步迁移到 nonce/hash。
- `img-src https:` 允许笔记和 Markdown 中的远程图片；图片请求会暴露本机 IP，Referer 已设为 `no-referrer`。不需要远程图片时可进一步收紧。
- `/docs` 与 `/redoc` 使用单独策略，仅放行 FastAPI Swagger UI/ReDoc 所需的 jsDelivr 资源；该策略不会应用到应用页面。
- 没有配置 CSP 违规上报端点，这是本地应用的刻意取舍。

## Markdown 与 XSS

- AI 消息先做 HTML 转义，再渲染受控的 Markdown 子集；原始 HTML 标签显示为文本，不会进入 DOM。
- 链接只允许 `http://`、`https://`、`mailto:` 和页内 `#` 锚点；`javascript:`、`data:`、`vbscript:`、协议相对 URL 和编码变体一律降级为纯文本。
- 外部链接由桌面桥接交给系统浏览器打开，并使用 `noopener noreferrer nofollow`。
- 代码块内容全部转义；复制按钮使用 `data-code` 属性，不拼接可执行 HTML。
- 笔记编辑器保存的是用户自己的 HTML（富文本功能所需）。CSP 禁止内联事件处理器，降低被注入内容执行脚本的风险；不要把不可信 HTML 直接导入笔记。

## AI API 防护

- **Capability token**：启动时生成 64 字符 URL-safe 随机值，只保存在进程内存；桌面端通过 pywebview 原生桥交给可信页面。请求必须带 `X-Hephaestus-Capability`，比较使用 `hmac.compare_digest`。
- **Host/Origin/Referer**：默认只接受 `127.0.0.1`、`localhost`、`::1`；拒绝 DNS rebinding 和跨站请求。`HEPHAESTUS_AI_ALLOWED_HOSTS` 可显式追加允许的主机。
- **请求体上限**：AI 路由默认 2,000,000 字节；拒绝压缩请求体，避免解压炸弹。
- **SSRF**：Provider 基础 URL 只允许 http/https；解析并检查所有 A/AAAA 记录，默认拒绝 loopback、私网、链路本地、保留和 CGNAT 地址。Ollama 类型按设计允许私网/本机地址；在线 Provider 必须使用 HTTPS（显式本机回环除外）。
- **密钥**：Provider 密钥由系统密钥存储（Windows DPAPI）保管，不写入 SQLite、localStorage、URL、日志或 Git；API 响应只返回 `key_ref` 和“已配置”状态。
- **日志**：只记录启动、端口、健康检查和错误摘要；不记录笔记正文、Prompt 全文或密钥。数据库失败只记录错误码、请求路径和异常类型，不记录 SQLAlchemy 异常原文，因为其中可能包含 SQL 与绑定参数。

## 数据与备份

- 数据库默认位于 `%LOCALAPPDATA%\Hephaestus\hephaestus.db`；Web 模式位于 `data/hephaestus.db`。
- 备份使用 SQLite 在线备份 API 取得一致的数据库快照，再按快照中的 `v2_attachments` 记录复制附件文件。先写 `.partial`、`fsync`、完整性校验，全部通过后才发布数据库、附件目录和 manifest。manifest 记录格式/应用版本、时间、数据库文件名、大小、SHA256、schema、表结构、笔记数量，以及附件目录、数量、总大小和每个附件的相对路径、大小、SHA256；`verify` 会交叉核对 manifest、数据库和所有附件文件。
- 备份布局是一份逻辑备份：`hephaestus-*.db`、同名的 `.db.manifest.json`，以及同名的 `.db.attachments\` 目录。只有完全缺少附件段的旧格式才视为“仅数据库（旧备份）”；显式标记 `included` 非 true 的 manifest 会被拒绝。新备份始终写入附件段，即使附件数为 0。
- 恢复先验证数据库和 manifest 中列出的全部附件，在临时位置准备并校验数据库和附件；然后为当前数据库创建 `pre-restore-*.db` 安全副本，并在替换前把现有附件目录移到同卷的 `.attachments.pre-restore-*` 安全目录。数据库和附件作为一个整体安装，随后重新校验两者。恢复会整体替换附件根目录，备份未包含的附件文件不会保留（旧目录作为安全副本保留）。替换前失败不改动目标；替换后失败会先回滚数据库，数据库回滚成功后再恢复旧附件目录；数据库回滚不可用或失败时，保留新数据库与已安装附件，并把旧附件目录留在安全副本中。旧备份不含附件时只恢复数据库，不删除现有附件。
- 应用内恢复只在 Windows 桌面单实例进程中开放（`HEPHAESTUS_DESKTOP=1`），并由进程内读写闸门阻止新请求、等待现有请求结束；Web 模式拒绝恢复。
- 同时使用按数据库路径生成的跨进程 OS 建议锁：正常会话、建表和备份持共享锁，恢复持独占锁；Windows 使用 `LockFileEx`，POSIX 使用 `flock`。这能防止多个 Hephaestus 进程在备份/恢复时同时写库，但锁是协作式的：不遵守同一锁协议的第三方工具仍可直接打开 SQLite 文件。恢复时仍应关闭其他可能写库的程序。
- 备份覆盖 SQLite 数据库和其中的附件文件，不包含 `secrets/ai-secrets.json`（DPAPI 密文，换机/换用户不可用）或日志。附件路径必须是数据库 `v2_attachments.stored_name` 中的相对路径；绝对路径、盘符、UNC、`..`、冒号/ADS、Windows 保留名和符号链接组件会被拒绝，恢复不会写到附件根目录之外。manifest 没有密码学签名；SHA256 只能证明文件与 manifest 一致、发现意外损坏，不能证明备份来源可信。能同时改写数据库、附件并重写匹配 manifest 的攻击者仍可绕过，实际 SQLite 完整性、schema 和每个附件的 SHA256 仍会执行。界面只宣称“完整性已校验”。
- schema 校验要求旧版数据库包含 `notes` 的七个业务字段和 `frontend_state` 三字段；V2 数据库必须包含全部当前 V2 表和列，并通过 `PRAGMA foreign_key_check`。缺少字段的库会被拒绝，不会按“部分兼容”恢复。`note_count` 只是提示，不是逐条内容校验。
- 备份文件和数据库一样是本机明文文件，依赖 Windows 用户目录权限保护；需要更强保护时请使用 BitLocker 或加密容器。
- 卸载程序默认保留数据库、附件和日志；删除 `%LOCALAPPDATA%\Hephaestus` 前请先备份。

## 附件存储与访问（Phase E 源码）

以下控制适用于 2026-12-14 合入 main、2026-12-15 第二轮加固、2026-12-16 第三轮补充一致性维护的 V2 附件管理，已包含在 2026-12-21 重建的 2.0.2-rc.1 候选包。本轮真实打包验收实际覆盖附件上传、默认下载落盘和批量导出；这不表示下面的所有破坏性维护路径已实机通过。

- **上传入口**：仅 `POST /api/v2/notes/{note_id}/attachments` 接收 multipart（字段名 `file`）。必须先确认目标笔记存在且不在回收站；回收站笔记返回 409。笔记不存在返回 404。旧版兼容模式不提供附件管理。
- **请求体上限**：默认单文件上限 20 MiB（`HEPHAESTUS_ATTACHMENT_MAX_BYTES` 可调），multipart 额外留 64 KiB 边界/头部余量。纯 ASGI 中间件在 Starlette 解析 multipart 之前检查 `Content-Length` 并限制实际累计请求体大小，超限返回 413，避免无界缓冲或临时文件落盘。服务层在读取文件流时再次计数，防止绕过中间件或伪造大小。
- **文件名与存储路径**：展示用 `original_name` 仅来自用户文件名，做 Unicode NFC 规范化并拒绝空名、`.`/`..`、超过 255 字符、控制字符、斜杠、反斜杠、冒号、末尾点/空格和 Windows 保留设备名（CON、PRN、AUX、NUL、COM1-9、LPT1-9）。实际 `stored_name` 由服务端生成（UUID4 + 按魔数判定的白名单扩展名），用户文件名从不参与文件路径。写入和读取复用 `attachment_store.py`：拒绝绝对路径、盘符、UNC、`..`、NUL/ADS、符号链接根目录或组件以及解析后越出附件根目录的路径。
- **类型判定与内容安全**：服务端只按文件头魔数判断 MIME/kind，不信任客户端 `Content-Type`；无法确认的内容保存为 `application/octet-stream`。文本嗅探得到的内容（包括 HTML、SVG、JavaScript 源码）统一按 `text/plain` 归类保存，不会作为 HTML/SVG 内联执行。可内联的仅有 PNG、JPEG、GIF、WebP、BMP；其余所有类型，包括 PDF、音频、OOXML 文档、HTML、SVG 和未知二进制，一律使用 `Content-Disposition: attachment`。
- **写入一致性**：上传先写到附件根目录内随机 `.upload-*.tmp`，边读边累计大小与 SHA256，超限即中止；完成后 `fsync` 并原子改名，再在同一事务写入 `v2_attachments` 与 `v2_note_attachments`。数据库写入失败会回滚并删除已发布文件；临时文件始终清理，且清理新文件前确认它是本次发布的文件，避免 UUID 碰撞时误删已有附件。
- **读取校验**：列表/预览/下载/删除都先验证笔记与附件的关联；附件不属于该笔记、笔记不存在或附件不存在统一返回 404，不通过 URL 暴露其他笔记或任意本地路径。预览与下载前重新解析 `stored_name`，确认实际文件存在、大小等于数据库记录且 SHA256 一致，否则返回 409，不发送可能被替换的文件内容。
- **响应头**：附件内容响应设置白名单 MIME、`Content-Disposition`（中文文件名同时提供 ASCII 回退与 RFC 5987 `filename*=UTF-8''...`）、`X-Content-Type-Options: nosniff`、`Content-Security-Policy: default-src 'none'; sandbox`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`、`Cache-Control: private, no-store` 和 `Cross-Origin-Resource-Policy: same-origin`。内联图片预览也带沙箱 CSP，不加载脚本或子资源。
- **删除与引用计数**：`DELETE /api/v2/notes/{note_id}/attachments/{attachment_id}` 只对当前笔记的关联生效。若同一附件仍被其他笔记关联，仅解除当前关联并保留元数据和文件；仅当当前关联是最后一条时才删除元数据与文件。删除流程先在 SQLite 上执行 `BEGIN IMMEDIATE`，把引用计数检查与元数据删除放进同一写事务，其他写事务会在计数前被串行化，避免两个并发请求都把同一共享附件误判为“最后一条引用”。数据库提交成功后才按 `stored_name` 路径规则清理文件；数据库失败会回滚且不触碰文件。若进程在提交后、删除文件前中断，或文件删除失败，只会留下未引用文件并记录警告，不会留下指向缺失文件的元数据。
- **与备份/恢复的关系**：备份按数据库中所有 `v2_attachments` 记录复制附件并校验路径/大小/SHA256；因此数据库中存在但文件缺失或哈希不符的附件（包括无笔记引用的孤立记录）会使备份明确失败。恢复会整体替换附件根目录，并在替换前校验备份中的全部附件。附件响应与备份逻辑不共享任何可写 URL 或下载缓存。
- **已知边界**：传统笔记与 V2 附件接口都没有进程级认证，安全性依赖仅监听本机回环地址和单用户工作区；本机其他进程仍可直接读写数据库或附件目录。永久删除笔记时会删除不再被任何笔记引用的附件元数据，并在数据库提交后清理文件；仍被其他笔记共享的附件保留，回收站软删除不触发清理。2026-12-16 新增的附件存储维护工具可手动扫描并隔离清理未引用文件，但不会在应用启动时自动运行，也没有后台定时任务；Windows 桌面端的维护后台线程只由用户显式提交的维护任务触发，不构成自动清理。没有将附件内容发送给 AI；提交后清理失败只留下未引用文件，可再用维护工具识别。上传正常结束路径会清理临时文件；进程异常中断留下的临时文件由维护工具按默认 24 小时宽限期识别。移动端 TypeScript DataPort 复用同一引用规则并要求注入 `AttachmentBlobStore`（`NodeAttachmentStore` 只是本地开发适配器），不提供原生壳或网络上传服务，也没有接入此维护工具。

### 附件存储维护（Phase E 第三至八轮源码，2026-12-16 / 2026-12-17 / 2026-12-18 / 2026-12-19）

- **范围与入口**：独立模块 app/v2/attachment_maintenance.py 可通过 `python -m app.v2.attachment_maintenance <scan|clean|recover|restore|purge>` 调用；Windows 桌面版通过「…」→「附件维护」使用同一维护逻辑，由 desktop/maintenance.py 暴露固定 pywebview js_api 方法（不接受路径参数）。它不会在应用或桌面启动时自动执行，不新增 HTTP API，Web 模式不提供该入口，也不会自动删除用户文件；默认只执行只读扫描，界面打开后需手动点击「只读扫描」。
- **后台任务状态**：第五轮起桌面桥接将扫描、隔离清理、恢复和到期隔离清理提交到单个后台工作线程，立即返回任务快照，前端轮询固定方法 attachment_maintenance_job_status 读取由后端维护的唯一任务状态。第七轮起该任务状态另以原子 JSON 写入维护目录的 job-state.json，供应用重启后识别未完成或结果未知的任务。同一时间只允许一个维护任务：相同请求重复提交返回现有任务，其他请求返回 maintenance_busy 并附带当前快照；操作期间前端禁用冲突按钮。关闭「附件维护」弹窗或刷新页面只停止前端轮询，不会取消后端任务；重新打开后从后端恢复状态。前端轮询失败不视为任务已取消。核心算法仍自行获取数据库写入闸门和独占文件锁，后台线程不绕过确认令牌或写前日志。
- **进度边界**：任务阶段包括等待执行、正在扫描、正在校验、正在隔离、正在恢复、正在清理到期文件和结束状态（操作成功/部分失败/操作失败/等待人工恢复/上次任务异常中断）。核心算法没有逐项进度回调，运行中不虚构百分比或已处理数量；清理需在独占锁内重扫并校验令牌，只显示阶段。终态的成功、跳过、失败数量与失败原因来自后端结果，部分成功不会显示为全部成功；有待恢复操作时界面提供明确恢复入口。
- **任务生命周期持久化与隐私**：job-state.json 仅记录 job_id、操作类型、时间戳、阶段、状态、已知成功/失败/跳过数量、必要错误代码、脱敏失败摘要和允许列表内的安全结果摘要；不包含附件内容、笔记正文、确认令牌、API Capability Token、API Key、完整异常堆栈、私人路径或原始核心结果。写入使用维护目录内的临时文件、fsync 和原子替换；只允许当前 job_id 更新自己的记录，终态先写入磁盘再发布，持久化写入失败时任务显示为结果未知而不是成功。启动时读取上次记录：queued/running 会被标记为 interrupted 且结果未知，不自动重放 CLEAN、PURGE-EXPIRED、隔离、恢复或删除；损坏、超过大小限制、非普通文件或符号链接的记录不会被自动修复或覆盖，只显示结果未知并提示检查维护日志。任务记录不是安全清单或备份，不能用来绕过核心写前日志、确认令牌或恢复规则。
- **任务状态临时文件只读诊断（第八轮，2026-12-19）**：基本信息读取只对维护目录内严格符合 `.job-state.json.<32 位小写十六进制>.tmp` 命名规则的条目执行 lstat 元数据检查，记录普通文件的数量、大小和修改时间；超过 24 小时阈值的在界面提示“待检查”。近期文件（可能正在使用）和修改时间无法确认的文件只统计，不判定为残留，也不对其执行处理。符号链接、目录、其他非普通文件和无法读取元数据的匹配项只报告异常，拒绝跟随链接，不读取文件内容。临时文件内容永不解析为任务记录，不用于覆盖正式 job-state.json，也不改变启动恢复结果或作为上次任务成功/失败的依据。该诊断不创建、删除、移动、隔离或修改任何文件，不改变数据库、附件、正式任务状态记录或维护日志，不新增 HTTP API；残留文件需人工检查后决定处理，不自动删除。
- **桌面确认与关闭**：隔离清理、恢复未完成操作、按编号恢复指定操作和到期隔离清理均需先明确风险说明，再输入 CLEAN、RECOVER、RESTORE 或 PURGE-EXPIRED；桥接层再次校验确认词与操作编号格式，clean 另校验 scan 输出的确认令牌，扫描结果过期会被拒绝。维护任务由后端串行执行，前端不能调用任意本地文件接口；关闭窗口时桥接先标记关闭中、拒绝新操作并等待当前后台任务结束，不强制取消，再执行页面状态保存与窗口销毁，避免中断写前日志、隔离或恢复流程。
- **只读扫描与分类**：扫描用 SQLite `mode=ro` 和 `PRAGMA query_only=ON` 读取 v2_attachments 与新关联表 v2_note_attachments，不创建锁文件、维护目录或数据库文件，也不跟随符号链接/junction。结果区分 normal、unreferenced、missing、temporary、path_invalid、inaccessible、anomalous，并给出数量、字节数、相对路径、原因代码和说明；duplicate stored_name、大小或 SHA256 不符、特殊文件、扫描中变化的文件都列为异常，不会进入清理预览。不可访问目录下的记录归为 inaccessible，而不是 missing。
- **可清理对象**：只有数据库无任何关联记录的真实普通文件（unreferenced），以及附件根目录顶层、文件名匹配 `.upload-<32 位小写十六进制>.tmp` 且早于临时文件宽限期（HEPHAESTUS_ATTACHMENT_TEMP_GRACE_SECONDS，默认 86400 秒）的临时文件（temporary）会进入清理预览。最近临时文件、缺失文件、路径异常、不可访问文件、异常/重复记录、仍有数据库关联的文件绝不会进入预览。清理令牌 `cleanup_preview.confirmation_token` 绑定当前候选的相对路径、大小、mtime_ns、原因及宽限期；执行时在独占锁内重新扫描，令牌不一致就拒绝。
- **并发与移动**：`clean`、`recover`、`restore`、`purge` 先获取进程内 database_gate.write，再获取数据库独占 OS 文件锁（与备份/恢复采用相同先后顺序）；迁移期间其他遵循同一锁协议的 Hephaestus 会话/备份会被阻塞。扫描本身不加锁，遇到并发写或独占锁可能返回 database_locked 并中止。清理仅用同卷 `os.rename` 把源文件移入附件根目录之外的隔离区，不复制后删除、不覆盖已有目标；跨卷、锁、权限或任何访问失败都保留源文件并逐项记录原因。路径必须经 attachment_store 规范化与根目录 containment 校验；不安全的隔离目标会按单项失败处理，不会删除或覆盖源文件。
- **隔离与保留期**：默认维护目录是附件根目录同级的 `attachment-maintenance`（桌面数据目录下即 `%LOCALAPPDATA%\Hephaestus\attachment-maintenance`），可用 HEPHAESTUS_ATTACHMENT_MAINTENANCE_DIR 覆盖，但拒绝与附件根目录互相包含或位于其内部。隔离文件位于 quarantine/<操作编号>/<相对路径>，默认保留 30 天（HEPHAESTUS_ATTACHMENT_QUARANTINE_DAYS，1–3650）。`purge --confirm PURGE-EXPIRED` 只永久删除终态操作（completed/completed_with_failures）中已到期的已校验隔离文件，且要求无待恢复或无法读取的操作记录；这是不可恢复的永久删除。若 purge 中断在已删文件但未更新日志之间，下次会把该隔离文件记为 missing，不会误称已恢复。
- **异常中断与恢复**：每项操作在变更前写入 operations/<操作编号>.json 写前日志，逐项记录状态、结果和失败原因，并追加 history.jsonl。进程中断留下的 in_progress/restoring/recovery_incomplete 操作会被 scan 标为 pending_recovery，并阻止新的 clean/purge 和过期隔离删除。`recover --confirm RECOVER` 移回中断操作中的隔离文件（回滚为 rolled_back）；`restore --operation-id ID --confirm RESTORE` 恢复指定操作中的隔离文件（终态操作为 restored）。恢复要求源/隔离文件为普通文件、大小和 SHA256 与日志一致；若源和隔离同时存在、均缺失、路径异常或不可访问，则保留现场并标记 recovery_incomplete，后续可修复后再次恢复，绝不覆盖现有文件。损坏或无法读取的维护记录不会被自动修复或删除，并会阻止清理。
- **日志隐私**：维护日志复用 `hephaestus.attachments.maintenance` logger 和项目现有日志目录，只记录操作编号、规范相对路径、数量、大小、错误码和原因，不记录笔记正文、附件内容、API Key、Token 或 Cookie。代码/数据库会话仍保持单机、非多用户边界。

## 已知限制

- 传统笔记 API 没有认证；任何能访问本机端口的进程都可以读写笔记。
- 没有多用户、权限、审计日志或远程访问控制。
- CSP 仍允许内联样式和 HTTPS 图片，不能防御恶意样式或远程图片追踪。
- 没有代码签名；Windows SmartScreen 可能提示未知发布者，请核对 Release 的 SHA256。
- Phase E 附件管理第一至八轮增量（含 2026-12-16 手动维护工具、2026-12-17 Windows 桌面「附件维护」UI/桥接、2026-12-18 后台任务执行/状态反馈、2026-12-19 任务生命周期持久化/异常退出识别及任务状态临时文件只读诊断）已随 2026-12-21 重建的 V2.0.2-rc.1 候选包打包。本轮真实打包验收实际覆盖附件上传、默认下载落盘、批量导出等路径，并执行相关自动化回归；未在本轮真实 GUI 中执行清理、恢复或到期删除，不能把界面可见或自动化测试当作破坏性维护的实机验收。维护工具没有对真实用户库或真实附件执行过；真实用户库始终只读校验哈希。干净 Windows VM、真实缺少 WebView2 的环境与代码签名仍未验收。
- 未在干净 Windows 虚拟机、真实缺少 WebView2 的机器或断网/磁盘写满的物理机上完成全部验收；相关限制在阶段报告中如实记录。

## 2026-12-03 复核

- 对候选安装包、便携版和 onefile 执行 SHA256SUMS 校验，全部匹配；onedir 与 onefile 的 `--version` 均为 2.0.1，`--self-test` 均通过。
- 代码审查确认 capability token 只存在于进程内存和 pywebview 原生桥，不写入 URL、SQLite、localStorage 或日志；AI 请求通过 `X-Hephaestus-Capability` 请求头传递。
- 卸载程序没有 `[UninstallDelete]`，数据库位于安装目录之外；备份/恢复路径先校验再原子替换，失败不会覆盖原库。
- 本次复核未发现新的高危问题；未进行第三方渗透测试、代码签名验证或干净 Windows 虚拟机验收，结论仅覆盖本机候选构建与代码审查范围。

## 2026-12-04 最终验证

- 基于 main 45e4acb 重建安装包、portable 和 onefile；安装包 22,648,672 字节，portable 24,862,360 字节，onefile 24,535,884 字节，SHA256SUMS 全部匹配。
- Authenticode 检查结果：安装包、onedir Hephaestus.exe 和 onefile 均为 NotSigned，没有可用代码签名证书；SmartScreen 仍可能提示未知发布者。
- portable ZIP 中 0 个 .db 文件；安装包不包含用户数据库，卸载程序没有 [UninstallDelete]，数据库位于安装目录之外。
- 安装后的 docs/windows-desktop.md 和 VERSION 与仓库一致；安装包按设计不包含 README。
- 代码审查与既有测试未发现 capability token 进入 URL、SQLite、localStorage 或日志；AI 请求仍通过 X-Hephaestus-Capability 请求头传递。
- 本次未发现新的高危问题；未进行第三方渗透测试、代码签名验证或干净 Windows 虚拟机验收，结论仅覆盖本机构建、测试和代码审查范围。

## 2026-12-11 V2.0.2-rc.1 复核

- 备份/恢复新增跨进程建议锁。威胁模型覆盖同一用户下多个 Hephaestus 进程同时备份/恢复；不覆盖恶意程序、管理员权限攻击者或故意绕过锁协议的第三方 SQLite 工具。
- 恢复锁顺序固定为“进程内写闸门 → 跨进程独占锁”，避免闸门与文件锁死锁；CLI 至少持跨进程独占锁。备份持共享锁。锁文件位于临时目录，按数据库规范化绝对路径的 SHA256 命名。
- schema 校验改为完整表/列检查，并通过 `PRAGMA foreign_key_check`；缺列旧库和缺关联表的 V2 库均被拒绝。测试覆盖完整旧版 schema、完整 V2 schema、缺列、缺表。
- manifest 完整性边界已写入 UI 和文档：SHA256 检测损坏和文件/manifest 不一致，不证明来源可信；同时伪造两者仍可绕过。
- `note_count` 只作提示，不作为逐条内容完整性证明；SQLite `integrity_check`、文件 SHA256、schema 结构是实际校验。
- 真实用户数据库本轮未写入；测试使用临时数据库和真实子进程锁竞争。未进行第三方渗透测试、代码签名或干净 Windows 虚拟机验收。

## 报告安全问题

请通过 GitHub Issues（https://github.com/jionbobby-commits/Hephaestus/issues）说明影响范围，不要在公开 Issue 中粘贴真实笔记、数据库、密钥或可直接利用的完整细节。项目没有单独的 security 邮箱；在维护者确认前请不要公开利用代码。