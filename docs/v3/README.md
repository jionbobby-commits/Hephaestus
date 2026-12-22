# Hephaestus V3.0 开发基线（2026-12-22）

V3 的目标是：保留 Windows 上已经稳定下来的本地优先体验，把可复用业务契约带到 Android、Linux、iOS，并让 AI 在用户可控的权限、确认、审计和撤销下使用笔记工具；跨设备访问必须有真实身份认证与无静默丢数据的同步协议。

## 当前状态（先看这里）

- **基线：** `main` / `b3ef124`（V2.0.2-rc.1）。开发分支 `feat/v3-ai-tools-foundation`。本轮尚未合并 main，未修改稳定 V2 Release/资产，不创建 V3 正式版。
- **已完成：** 架构/平台/安全/同步设计与一个可执行、仅内部使用的只读工具层。
- **尚未完成：** Provider tool loop、用户可见工具调用、持久授权/提案/批准/审计/撤销、真实 Android/iOS/Linux 客户端、设备认证和同步。当前普通聊天仍只使用会话消息，不能读笔记。
- **没有安装任何新移动/Linux/iOS 依赖，也没有用真实 API Key 或真实 Provider 做本轮测试。**

## 文档地图

| 文档 | 回答的问题 | 类型 |
| --- | --- | --- |
| [architecture-audit.md](architecture-audit.md) | 现有 Windows 应用、可复用内核、AI/密钥/多客户端/迁移的现状与风险 | 源码审计；含本次已执行单元测试证据 |
| [platform-roadmap.md](platform-roadmap.md) | Windows/Android/Linux/iOS 的技术方案比较、推荐依赖、真实环境前置 | 设计；未构建 |
| [ai-agent-security.md](ai-agent-security.md) | Provider 能力证据、上下文隐私、提示注入、OS 密钥保险箱目标 | 设计；当前只读工具不等同完整 Agent |
| [tool-governance.md](tool-governance.md) | 已实现只读工具 API、错误/权限规则；未来写工具、提案确认、审计和撤销 | 前半为实际代码/测试，后半为未实现设计 |
| [sync-design.md](sync-design.md) | 设备身份/配对/鉴权、TLS 与 E2EE 取舍、所有权、版本/outbox/冲突、附件 | 设计；未实现，旧 revision/journal 不是同步协议 |
| [delivery-plan.md](delivery-plan.md) | 下一步工作包、依赖图、验收门、阻塞项 | 计划；日期/环境未确定 |

## 今日实际交付

1. **内部只读 AI 工具首片**：`app/v2/ai/tools.py`，通过既有 `SqlAlchemyDataPort` 读笔记。`search_notes`、`get_note`、`list_tags` 三者要求显式 `allowed_tools`，空授权无工具，不暴露 HTML/附件二进制，参数校验、正常笔记范围、输出长度/数量都有界。
2. **新增单测**：`tests/test_v2_ai_tools.py` 全部使用内存 SQLite/虚构数据，无网络、无真实 DB。实际 `19 passed`（0.74s）。这是单元测试，不是 Provider/API/桌面用户流验收。
3. **定向回归**：同一工具层 + 现有 AI/DataPort/契约六个套件实际 `106 passed, 1 skipped, 2 warnings`（8.12s）。skip 是既有 Windows DPAPI 条件负测；warning 是既有 Starlette/httpx 弃用和重复 OpenAPI operation ID。
4. **完整回归与静态检查**：使用现有候选 onedir/安装包指向的隔离测试，完整 `pytest -q` 实际 `240 passed, 1 skipped, 2 warnings`（275.49s）。`compileall` 与四个现有前端脚本 `node --check` 通过；改动的 11 份文档的 69 个相对链接均可解析。`pytest` 后真实用户 DB 的大小/修改时间/SHA256 与运行前一致。完整回归不等于真实 Provider、原生移动或新安装包验收。
5. **设计报告**：上述六份文档；没有把设计/候选包写成已构建功能。

## 明确未做

- 未改前端、HTTP API、桥接、Provider 适配器、数据库 schema/真实用户数据库、安装包或现有 V2 行为。
- 未把只读工具交给聊天模型，用户暂时看不到新功能；未跑真实付费 API、真实 Ollama、Android/iOS/Linux 真机/VM。
- 未实现写工具、审批 UI/令牌、持久审计、撤销、远程同步/设备认证；任何对外产品文案不应声称已具备。
- 真实用户 DB `%LOCALAPPDATA%\Hephaestus\hephaestus.db` 只做只读大小/hash 核对，不迁移/写入/清空；所有执行验证用内存/临时隔离数据。

## 下一步

先按[实施计划](delivery-plan.md)做 Provider 只读工具接入与真实能力探针（默认不启用笔记读取、不写数据）；并行做移动原生适配器最小风险验证。写能力须等持久迁移/批准/审计/撤销设计落地；跨端须先设备认证与无丢冲突协议，不能靠把本地回环端口暴露到网络。
