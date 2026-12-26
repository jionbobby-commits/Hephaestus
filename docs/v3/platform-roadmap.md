# V3 多平台技术路线与依赖（设计，不是已构建交付）

> 依据：稳定基线 `b3ef124` 的代码审计；当前没有 Android/iOS 构建、Linux 客户端的实际运行证据。本文的选择是下一阶段实施建议，安装包/签名/商店发布均未发生。
>
> **2026-12-25 环境结论未变：** 今天修复的是 Windows 后端聊天取消状态，没有安装/新增 Android 工具链，也没有新的 APK/真机/原生 Keystore 证据。仍缺 `JAVA_HOME`/Java、Android SDK、设备或模拟器；宿主 TypeScript 6 项契约与 tsc 只作既有宿主基线，不改变 Android 原生阻塞结论。见[12-25 日报](reports/2026-12-25-daily-development-report.md)。
>
> **2026-12-26 环境结论未变：** 今日仅为 Windows 后端 AI 消息生命周期加固，正式 `mobile/` 未改，没有新增 Android/Capacitor 构建、APK、真机、原生 SQLite 事务/附件或 Keystore 证据；宿主 TS 契约 6 项与 tsc 仍只属宿主基线。见[12-26 日报](reports/2026-12-26-daily-development-report.md)。
>
> **2026-12-23 验证增量：** 只在系统临时目录生成过 Capacitor 9.2.1 Android 壳骨架并尝试 `assembleDebug`，因缺少 JDK 报 `JAVA_HOME is not set`，没有 APK/模拟器/真机结果；原生 SQLite 事务、附件落盘、Keystore 仍未验证，正式 `mobile/` 未改。现有 TypeScript DataPort 的 6 个 Node 契约测试和独立宿主 Node 预检仅属宿主证据，不能当 Android 验收。详见[本轮报告](reports/2026-12-23-ai-tool-calling-android-validation.md)。

## 1. 推荐路线一页表

| 平台 | 推荐路线 | 复用 | 必须新建/验证 | 首个可验收里程碑 |
| --- | --- | --- | --- | --- |
| Windows | **保留**现有 Python/FastAPI/SQLite/pywebview/PyInstaller/Inno 栈，增量抽平台接口 | 全部现有桌面能力与安装链 | 签名、真实干净 VM、VM 内升级/卸载与数据保留 | 稳定 V2 不倒退；V3 功能可在现有桌面壳内演进 |
| Android | **优先候选：Capacitor 薄原生壳 + 共享 TS 契约/本地 DataPort + 专用移动 UI** | `mobile/src` TS 本地数据内核、契约 fixture、搜索测试向量 | 原生 SQLite/事务、附件二进制存储/选择器、Keystore、生命周期与真实 APK | 离线 CRUD/搜索/标签/收藏/Markdown/附件/主题/设置的首个真实可安装 MVP；不含云同步承诺 |
| Linux | **首选桌面路线：复用 Python 服务 + pywebview/GTK/WebKitGTK，抽出平台适配器** | FastAPI/SQLAlchemy/静态 UI/现有业务层/备份 | XDG 路径、POSIX 单实例、GTK 对话框、Secret Service、发行版依赖与打包 | 在真实 Ubuntu LTS/Debian 桌面前提下安装、离线启动、重启留数据、关窗退出 |
| iOS | **候选：Android 验证共享 TS 内核后，用 Capacitor + Swift/ObjC 原生适配器** | TS 契约/DataPort、经 Android 验证的行为与测试向量 | macOS/Xcode/Apple 签名、WKWebView、Keychain、文件选择、移动 UI 触控/安全区 | 真机/TestFlight 级别的离线核心垂直切片；先解决环境，再估工期 |

共同原则：不把 Python 解释器塞进 Android/iOS；不把桌面三栏直接缩成移动 UI；不复刻一套无约束的业务规则。平台原生部分只负责 OS 能力，共享层负责可验证的业务契约。移动端第一阶段是**单设备离线本地库**，不是“同一知识库已多端同步”。

## 2. Windows：保留并稳定现有产品

### 方案比较

- **保持现有栈（推荐）**：现有 221+ Python 测试、安装/升级/卸载/备份/附件/安全桥已投入大量适配；V3 主要增加 AI 治理与共享契约，不需要重写窗口层。
- Tauri/WinUI/Electron 重写：能获得不同打包形态，但必须重做 pywebview 桥、Capability、下载、安装升级、附件与维护，不产生用户可见收益且回退风险高。
- 纯浏览器 PWA：缺少当前原生桥的保存对话框、附件维护、系统密钥与本地服务生命周期，不等价。

下一阶段仅建议：把 `desktop/` 中 OS 专属行为提取到可注入的 `PlatformAdapters`（数据根、单实例、错误对话框、WebView 预检、安全桥、密钥后端），Windows 实现保持行为与测试不变。继续使用真实干净 Windows VM；签名仍待用户证书/预算决定。

## 3. Android：先真机离线内核，后远程访问

### 方案 A：Capacitor 薄壳 + 共享 TypeScript（推荐先做技术验证）

- 复用 `mobile/src/contracts.ts`、`schema.ts`、`dataport.ts` 及现有 Node 测试向量；Capacitor WebView 承载**为触控重写的移动 UI**，而不是直接加载 `static/index.html`。
- 原生边界建议缩到四个接口：`SqliteClient`（begin immediate/commit/rollback、foreign_keys、busy timeout、迁移）、`AttachmentBlobStore`（流式写入、SHA256、原子替换、选择/保存）、`SecureVault`（Keystore）、文件选择/分享。
- 优点：最快复用已开始的 TS DataPort 与契约测试；HTML/CSS 迭代快；一个移动 UI 有潜力复用于 iOS。
- 风险/闸门：必须证明 Capacitor 选用 SQLite 插件能在相同连接上提供所需事务/PRAGMA/备份语义；大附件不能只走 WebView base64 内存；WebView 停后台时写盘与恢复要真机验证；任何核心校验不能只靠前端。若插件不能满足事务/一致性，不绕过测试，改为自写原生 SQLite 插件，或在窄接口后转向原生 Kotlin。

### 方案 B：原生 Kotlin + Jetpack Compose + SQLite/Room

- 最佳性能、无障碍/生命周期/系统空间控制；Keystore、Storage Access Framework、分享均是一等能力。
- 代价：Kotlin 再实现一份笔记/搜索/附件/冲突业务逻辑，需要完整跨语言契约测试与双份维护；现有 TS DataPort 复用价值下降；MVP 更慢。适合 Capacitor 性能/事务闸门失败，或团队长期以原生 Android 为主时。

### 方案 C：Flutter / React Native / KMP 新建全套

- 可共享 UI 或业务层，但现有 TS/Python 内核都不能直接成为成品，移动附件、SQLite、搜索语义仍需重新实现。当前证据下不推荐作为首片。

### 建议依赖（候选，尚未安装）

| 依赖/工具 | 作用 | 状态/限制 |
| --- | --- | --- |
| 现有 Node 22+ 与 TypeScript、`mobile/src` | 契约与 DataPort 核心、Node 契约测试 | 仓库已有代码，但无 Android UI；现有 6 个内存契约测试不等于设备测试 |
| `@capacitor/core`、`@capacitor/cli`、`@capacitor/android` | JS↔原生壳、构建 | 下一阶段选定互相兼容的稳定版并写 lockfile；当前未安装 |
| SQLite 原生插件（评估 `@capacitor-community/sqlite` 或自写窄插件） | 本地库、事务、升级 | 必须用 Android 真机验证 immediate transaction/FK/PRAGMA/并发/备份，不以“能打开数据库”过关 |
| 自写/经审计的 Keystore 原生插件 | Provider 密钥信封加密与设备密钥 | Android Keystore AES-GCM，硬件后端能力按设备探测；不用 Preferences/WebView localStorage 存密钥 |
| Android Studio、Android SDK、JDK/Gradle 兼容工具链 | 构建 APK/AAB、模拟器 | 当前开发机未证实有完整 Android 构建链；版本按选定 Capacitor/Gradle 支持矩阵固定 |
| SAF/系统文件选择与分享原生桥 | 导入/导出/附件选择 | 需要验证中文名、长文件名、取消、权限撤销、大文件与断电写盘 |
| 自建应用私有 Blob 目录 | 附件实际文件 | 不照搬 Windows `%LOCALAPPDATA%` 或 Node `fs`；资产元数据仍由 DataPort 管理 |

### Android MVP 范围与验收

1. 单选/多选、主题切换可选但默认跟随系统；无网络也可启动编辑；中文/Markdown/搜索多词和标签筛选正确。
2. 本地 CRUD、收藏、回收站、真实附件选择→保存→重开读取→删除；数据库/附件升级或进程重建后不丢。
3. AI 入口先展示可验证的配置/能力状态，不把“有聊天框”当 Agent 完成；真实 Provider 调用与受控工具层在共享 AI 协议落地后接入。
4. 必须真机/模拟器实跑：首启、旋转/切后台/杀进程恢复、低存储/写失败提示、无 KeyStore 后端/锁定、安装覆盖后数据保留。没有这些证据不发布正式版。

## 4. Linux：优先复用 Python 桌面核心

### 方案比较

- **Python 服务 + pywebview/GTK/WebKitGTK（推荐）**：复用最多现有业务、静态页面、DataPort、备份/附件。改造点集中在路径、单实例、对话框、密钥、WebView 依赖与发行版打包。
- 浏览器打开本机服务/PWA：服务端复用容易，但无原生文件保存/维护/安全桥，浏览器自动化和多标签共享状态、Capability 注入、关窗等待语义需要重建；单独作为降级模式可以，不能冒充桌面体验。
- Tauri/Rust 重写：二进制/内存可能更小，但重写所有 Python 业务与 AI 工具层，投入/风险最大。

### 平台适配建议

| 能力 | Windows 现状 | Linux 目标 |
| --- | --- | --- |
| 数据根 | `%LOCALAPPDATA%/Hephaestus` | 默认 `$XDG_DATA_HOME/hephaestus`（缺省 `~/.local/share/hephaestus`）；必要时配置/缓存分 XDG 目录，备份策略明确 |
| 单实例 | Win32 mutex + socket fallback | `flock` 锁文件/POSIX 锁 + 用户级 runtime 目录；避免不同用户互踢；崩溃自动释放由 OS 保证 |
| 对话框 | MessageBoxW | GTK/桌面 portal 对话框；无桌面会话时明确错误/日志，不静默失败 |
| WebView 预检 | WinReg WebView2 | 检查 GTK/WebKit2 依赖可加载；发行版原生依赖经包管理器安装，不捆绑未经许可的第三方 Runtime |
| 密钥 | 当前 DPAPI 文件 | Secret Service D-Bus/libsecret，锁定时 fail-closed；不得回退成明文文件；后端需可注入假实现做测试 |
| 关窗/保存 | 原生窗口关闭事件、pagehide/等待 | pywebview GTK 关窗回调+同一套持久化确认；按 DM/会话验证真正退出后端 |
| 原生桥 | DesktopBridge/Capability | 继续只回环+内存 token；Linux 文件选择/附件路径必须拒绝越过用户选择的根 |

### 依赖与打包

- 运行：Python（建议固定经验证的 3.12/3.13 发行版解释器；不是假定 Windows 的 3.15 可直接用）、FastAPI/uvicorn/SQLAlchemy/Pydantic 等现有要求、pywebview、PyGObject、GTK 3 与 WebKit2GTK 4.1 系统库；实际包名以真实 Ubuntu/Debian 版本确认。
- 安全存储：Secret Service 兼容守护进程（例如 GNOME Keyring 的可用实现，最终以真实 VM 验证）；libsecret 绑定或独立可靠实现，D-Bus 调用不经 argv 传递密钥。
- 首版产物建议：固定 Ubuntu LTS/Debian 稳定版的 `.deb` + 依赖清单/可复现构建脚本；可移植归档或 AppImage 作为后续。PyInstaller Linux 构建不是 Windows spec 的复制品，需包含/探测 GI typelibs 与 WebKitGTK；不得在没有真实发行版测试时写“已支持所有 Linux”。
- 验证环境：真实 Ubuntu LTS x64 VM，另测至少一个不同桌面/无 Secret Service 场景；Wayland/X11、WebKitGTK 渲染、中文、文件选择、重启、升级、卸载保留数据、关窗进程归零。WSL/源码 import 成功不算桌面验收。

## 5. iOS：环境前置，后做共享内核

### 方案比较

- **Capacitor + 共享 TS + Swift/ObjC 原生插件（推荐在 Android 成功之后）**：最大化复用移动 UI/DataPort/契约向量；需要 WKWebView 限制、Keychain、文件导入导出、SQLite 和后台生命周期专项验证。
- 原生 SwiftUI + GRDB/SQLite：体验和系统集成最好，但要第三次实现业务语义，投入最高；适合作为长期原生高端路线，或 Capacitor 在 WKWebView 存储/附件闸门失败后的后备。
- PWA/仅浏览器：不可靠离线持久化（系统可能回收站点数据）、无 Keychain、无可靠后台/文件能力，不能满足本地优先与密钥安全，不推荐。

### 依赖与前置

- macOS + 兼容 Xcode、iOS Deployment Target、Apple Developer 签名/描述文件、CocoaPods/SwiftPM、Node/Capacitor iOS 构建链；当前是 Windows 开发机，**目前无法构建/签名 iOS**。
- 原生边界：SQLite 目录与备份排除策略、文件选择 Document Picker/分享、Keychain（限制可迁移备份项，优先仅本设备可解锁）、WKWebView 下载/预览、运行暂停恢复。
- 同 Android 一样，先离线数据内核+移动 UI；跨设备统一访问必须等认证/同步协议落地。AI 功能要等共享工具/授权/密钥方案可用，不以 Web 页面占位代替。

## 6. 共享逻辑与依赖治理

1. 以 `docs/v2` 的契约与现有 fixture 为权威，新加跨端 vector：字段范围、Markdown→文本、搜索分词/大小写/多词语义、收藏/回收站、附件元数据、revision 冲突。JS/TS 与 Python 各自实现时都由同一组向量验证，不能只靠手写“等价”。
2. 把移动内核做成明确包边界：纯业务不 import Node `fs/sqlite`；通过接口使用存储。Node 适配器只给测试/CLI；Android/iOS 用真实原生适配器跑同一契约测试。
3. 移动 UI 独立于桌面 `static/script.js` 的全局 IIFE。可复用搜索纯函数、样式变量/图标资产/契约，不继承三栏固定布局。
4. 所有候选包在实施时固定稳定版本与 lockfile，记录许可证并运行真实构建；本轮未安装任何移动/Linux/iOS 依赖，也未声称 SDK 已存在。
5. 每平台完成定义 = 真实构建产物 + 真机/VM 使用虚构数据验收 + 数据保留/失败恢复 + 无密钥/私人数据泄露；仅 TypeScript 编译、静态检查或架构图不算平台完成。
