# 安全说明

本文描述 Hephaestus V2.0.2-rc.1（发布候选）的实际安全边界。它不是对公网部署的承诺；当前产品是单用户、单工作区的本机应用。公开稳定下载仍为 V2.0.0；V2.0.1/V2.0.2-rc.1 均为候选，不代表已发布。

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

## 已知限制

- 传统笔记 API 没有认证；任何能访问本机端口的进程都可以读写笔记。
- 没有多用户、权限、审计日志或远程访问控制。
- CSP 仍允许内联样式和 HTTPS 图片，不能防御恶意样式或远程图片追踪。
- 没有代码签名；Windows SmartScreen 可能提示未知发布者，请核对 Release 的 SHA256。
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