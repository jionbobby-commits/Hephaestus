# Hephaestus V2.0.0 发布说明

发布日期：2026-11-29

V2.0.0 是 Hephaestus 首个把 V2 AI 工作区整合进 `main` 的 Windows 正式整合版本。它保留 V1 的笔记、标签、收藏、回收站和本地优先数据模型，并新增本机/在线 AI 对话、助手人格与桌面能力桥接。

## 主要更新

- **AI 工作区**：会话创建、重命名、归档、删除与重开恢复；Markdown 渲染、代码高亮与复制；SSE 流式输出、停止生成、重新生成和失败重试。
- **助手人格**：默认名称「赫淮斯托斯」，支持专业/简洁/友好/学术/创意/自定义风格、自定义提示词、响应长度与一键恢复默认；设置持久化到本地数据库。
- **Provider**：支持本机 Ollama 与 OpenAI 兼容在线接口；模型列表、连接测试、默认模型保存。在线密钥进入系统密钥存储，不写入前端缓存、日志或 Git。
- **桌面能力桥接**：Windows 桌面版通过受控桥接注入 Capability Token；外部链接只允许 http/https，并由系统浏览器打开。
- **安全边界**：未授权请求返回 401；Markdown 不执行不可信 HTML，拦截 `javascript:` 等危险链接；不放松既有 SSRF、Host、Origin 与请求体限制。
- **V2 空库初始化**：Windows 桌面版首次启动、数据库完全为空时创建 V2 表并写入迁移标记；已有数据的旧库不会被自动迁移或改写。
- **Windows 构建**：重新构建 onedir、单文件 EXE、便携 ZIP 和 Inno Setup 安装包，版本信息统一为 2.0.0。

## 下载

| 文件 | 大小 | SHA256 |
|---|---:|---|
| Hephaestus-Setup-2.0.0.exe（推荐） | 22,645,118 字节 | D8CB302E652EB40915FD960E1FF52586E4BF260D4A78720407B61F552BADC4F7 |
| Hephaestus-Portable-2.0.0.zip | 24,347,230 字节 | 6AEA8D945E933251E60706FB2B23BD4CE3D0D34B2E60EB0DD882FC3684DF76BF |
| Hephaestus-2.0.0-onefile.exe | 24,527,279 字节 | 134D3939AC9A136C1B9392F99A68E400EF84C4ECE8B1D8C8F3BAFCA0E21B2A0C |

完整校验值见 Release 附件 `SHA256SUMS.txt`。

## 平台与 AI 支持范围

| 平台 | 笔记与本地数据 | AI 原生桥接 |
|---|---|---|
| Windows 10/11 x64 桌面版 | 支持 | 已完成 C3 验收（Mock Provider 与真实 WebView2 UI） |
| 本机 Web 版 | 支持 | 浏览器默认不提供能力令牌，AI 不可用（设计如此） |
| macOS / Linux | 架构保留，未构建验证 | 未完成，不声称可用 |
| Android / iOS | 移动端代码保留 | 未完成，不声称可用 |

## 数据与升级

- 安装、覆盖升级和卸载默认保留 `%LOCALAPPDATA%\Hephaestus` 中的数据库、日志和附件；卸载只移除程序文件。
- 全新安装且数据库为空时，桌面版会自动创建 V2 表；这是一次性初始化，不修改任何旧笔记。
- **已有真实用户数据库不会在本次发布中自动迁移。** 需要迁移时应先备份，再按 `docs/v2/` 中的迁移方案单独执行；迁移前 AI 接口会明确返回待迁移状态，不会伪造成功。
- 安装程序不包含用户数据库、测试数据库、日志、API Key 或 Token。

## 验证摘要

- 全量 pytest：161 passed，1 skipped（DPAPI 在非 Windows 环境的跳过项），0 failed。
- 安装包测试：全新安装、覆盖升级、卸载保留数据、重装读取旧数据，2 passed。
- 打包 AI 验收：真实 `dist/Hephaestus/Hephaestus.exe --headless` + Mock Ollama，28/28 通过。
- WebView2 UI 验收：会话、流式、停止、重新生成、人格、归档、恢复，main 22/22、reopen 9/9 通过。
- 真实用户数据库与测试源数据库的 SHA256 在测试前后保持不变。

## 已知限制

- 安装包与 EXE 未做代码签名，Windows SmartScreen 可能提示未知发布者；本项目不声称已通过代码签名认证。
- 未在全新 Windows 虚拟机中执行安装验证；当前验证在本机独立临时目录与临时数据库完成。
- WebView2 缺失流程已用自动化模拟验证，未在真实缺少 Runtime 的机器上执行。
- 在线 Provider 只用 Mock/本机接口验证，未调用真实收费 API。
- macOS/Linux/Android/iOS 的 AI 原生桥接尚未完成。
- 真实用户数据库迁移尚未执行。

## 从 V1.3.0 升级

直接运行 `Hephaestus-Setup-2.0.0.exe` 覆盖安装即可。安装程序使用固定 AppId；程序文件更新，`%LOCALAPPDATA%\Hephaestus` 中的数据不会被覆盖。升级前仍建议备份数据库文件。
