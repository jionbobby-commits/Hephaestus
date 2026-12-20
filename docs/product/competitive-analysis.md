# Hephaestus 产品竞争力评估

资料查询日期为 2026-12-20。评估基于官方资料与当前工作区源码，未经竞品实机测试。商业套餐会随地区和时间变化。矩阵中的「？」表示本轮资料不足以确认，不能据此推断产品不支持。

## 定位与用户

建议面向在 Windows 上独立研究、写作和整理项目资料的用户，提供本地笔记、附件与可自主选择模型的 AI 工作区。核心任务是快速记下资料，日后找到并整理成可复用的知识。优先关注查找效率、数据可迁移性和桌面操作体验。云协作、全平台同步和复杂数据库视图暂缓投入。

## 研究范围与启示

| 产品 | 官方资料显示的侧重点 | 对 Hephaestus 的启示 |
|---|---|---|
| Notion | 页面、块、数据库和搜索；桌面及移动端可下载页面离线编辑，套餐区分部分能力 | 学习清晰的内容组织与导航，暂缓团队协作平台 |
| Evernote | 笔记捕获、文档搜索及语义搜索，按套餐提供不同能力 | 搜索结果应帮助用户定位内容，附件全文识别可延后评估 |
| Obsidian | 本地 Markdown 文件库、反向链接 | 提供开放格式和上下文导航，避免强制迁移现有数据库 |
| Bear | 标签及 Apple 设备体验，Pro 提供同步、OCR 和高级导出 | 重视标签使用效率与界面一致性 |
| OneNote | 笔记本、分区、页面和跨笔记本搜索 | 组织层级与快速查找值得借鉴 |
| Joplin | 离线优先、Markdown、标签、全文搜索、附件及多种同步目标 | 是最接近的本地笔记参考，重点关注导入导出体验 |
| Logseq | 日志、链接与反向引用 | 可以先从轻量笔记关联开始，块级大纲留待验证需求 |
| 思源笔记 | 用户指南包含反向链接与资源文件搜索等主题 | 关注中文用户的知识关联与资源检索场景 |
| Trilium Notes | 笔记树、关系与属性 | 层级组织可作为标签之外的后续选择 |
| Standard Notes | 免费版支持纯文本、标签、离线及导出，部分编辑器属于付费计划 | 保持基础记录流程简单 |
| Notesnook | 多格式导出；套餐区分附件容量、块级链接等 | 保持可导出性，控制复杂编辑能力的维护成本 |
| AFFiNE | 本地文档、白板及数据库，云服务为可选项 | 白板值得观察，当前阶段维护成本较高 |
| AppFlowy | 官方文档提供本地安装入口，本轮未核实详细功能 | 后续补充功能验证 |

## 功能对照

「全」表示在本轮核实的产品范围内支持，「部」表示存在范围或平台限制，「无」表示当前源码未提供对应能力，「？」表示未确认。竞品列为官方资料抽样结果，版本、平台和套餐可能影响实际可用性。富文本与 Markdown 输入快捷方式分别评估。

| 功能 | Hephaestus | Notion | Obsidian | Joplin | Logseq | 思源 | AFFiNE |
|---|---|---|---|---|---|---|---|
| Markdown | 部 | ？ | 全 | 全 | ？ | ？ | ？ |
| 富文本编辑 | 全 | 全 | ？ | ？ | ？ | ？ | ？ |
| 双向链接 | 无 | ？ | 全 | ？ | 全 | 全 | ？ |
| 标签 | 全 | ？ | ？ | 全 | ？ | ？ | ？ |
| 全文搜索 | 部 | 全 | ？ | 全 | ？ | ？ | ？ |
| 附件管理 | 部 | 全 | ？ | 全 | ？ | ？ | ？ |
| AI 工作区 | 部 | 全 | ？ | ？ | ？ | ？ | 部 |
| 自动保存 | 全 | ？ | ？ | ？ | ？ | ？ | ？ |
| 备份恢复 | 部 | 部 | ？ | ？ | ？ | ？ | ？ |
| 多设备同步 | 无 | 全 | 部 | 全 | ？ | ？ | 部 |
| 插件 | 无 | ？ | ？ | 全 | ？ | ？ | ？ |
| 移动端 | 部 | 全 | ？ | 全 | ？ | ？ | 全 |
| 数据导入导出 | 部 | ？ | 部 | 全 | ？ | ？ | ？ |
| 离线使用 | 全 | 部 | 全 | 全 | ？ | ？ | 全 |

Hephaestus 的搜索为当前加载的笔记文本及标签匹配，尚无附件内容索引。Markdown 支持输入快捷方式及文件转换。附件功能需 V2 数据模式，备份恢复的桌面流程与 Web 流程不同。AI 为独立对话工作区，本轮没有发现笔记库检索问答的完整流程。移动目录提供 TypeScript DataPort 和契约测试，尚未确认有可安装的移动应用。以上为源码层面的判断，未进行完整桌面验收。

## 体验痛点与决策

| 场景 | 竞品做法与当前差距 | 影响 | 成本 | 建议 |
|---|---|---|---|---|
| 查找旧笔记 | Joplin 提供全文搜索，Evernote 支持文档内容搜索；此前本项目只匹配连续字符串 | 高 | 低 | 本轮增加多词、标签匹配与命中附近摘要，后续评估索引 |
| 从笔记发现相关资料 | Obsidian 展示反向链接；当前缺少关联导航 | 高 | 中 | 先设计稳定的笔记引用与反向列表 |
| 长期保存和迁移 | Joplin 支持目录导入，Notesnook 支持批量开放格式导出；本轮 V2 源码新增含附件与元数据的批量 ZIP 导出 | 高 | 中 | 完成桌面与浏览器验收，后续验证跨应用迁移 |
| 询问个人资料 | 当前 AI 对话与笔记系统分离 | 中高 | 中高 | 先做用户主动选择笔记作为上下文，并清晰提示发送范围 |
| 多设备续写 | Joplin 支持同步目标；当前移动端主要是数据层 | 高 | 高 | 先验证手动迁移，长期评估冲突处理与同步成本 |
| 附件查阅 | Joplin 支持内嵌预览和下载；当前 V2 源码已有附件列表与部分图片预览 | 中 | 中 | 先验收桌面体验及批量附件场景 |

## 当前实现与边界

Python/FastAPI 提供旧版与 V2 API，SQLite 保存笔记等数据。Windows 桌面通过 pywebview 复用 HTML、CSS 和 JavaScript 界面，Web 版使用同一套前端。V2 DataPort 在 Python、前端和移动 TypeScript 中提供对应数据接口。相关依据见 `app/routers/notes.py`、`app/v2/api.py`、`app/v2/dataport.py`、`static/dataport.js`、`static/script.js`、`desktop/main.py` 和 `mobile/src/dataport.ts`。

附件管理和备份恢复的源码增量尚需与候选包分别验收。公开稳定版与工作区能力可能不同。未执行完整 Windows、Web 和移动端交互测试。安全机制专项审查不在本次评估范围内。

## 优先级

评分范围均为 1 至 5，成本和风险越高越难实施。优先级结合用户价值与个人维护能力决定，评分为产品判断，尚无用户调研数据验证。

| 项目 | 用户价值 | 竞争价值 | 成本 | 风险 | 优先级 |
|---|---:|---:|---:|---:|---|
| 多词与标签搜索、摘要 | 5 | 4 | 1 | 1 | P1，已实现 |
| 附件及备份桌面验收 | 5 | 4 | 2 | 2 | P0，待验收 |
| 批量可迁移导出 | 5 | 4 | 3 | 2 | P1，V2 源码已实现，交互待验收 |
| 笔记引用与反向链接 | 4 | 4 | 3 | 2 | P1 |
| 主动选择笔记的 AI 问答 | 4 | 4 | 3 | 3 | P2 |
| 跨设备自动同步 | 4 | 4 | 5 | 5 | P3，暂缓 |
| 白板与多人协作 | 2 | 3 | 5 | 5 | P3，暂缓 |

## 未来 12 个月建议

- 第 1 个月验证搜索、附件及备份流程，收集真实使用反馈，优先处理阻断问题。
- 第 2 至 3 个月完善批量导出和导入预览，验证跨应用迁移。
- 第 4 至 6 个月实现轻量笔记引用与反向链接，验证知识组织场景。
- 第 7 至 9 个月评估用户主动选择笔记的 AI 问答，保留本地模型使用路径。
- 第 10 至 12 个月根据反馈决定搜索索引和移动端投入，自动同步需单独评估维护成本。

## 官方资料

以下均于 2026-12-20 查询。未核实的产品功能保留为未知。

- [Notion 离线使用](https://www.notion.com/help/use-pages-offline)与[套餐](https://www.notion.com/en-us/pricing)
- [Evernote 搜索](https://help.evernote.com/hc/en-us/articles/360040282613-Search-overview)与[套餐](https://evernote.com/compare-plans)
- [Obsidian 数据存储](https://obsidian.md/help/data-storage)与[反向链接](https://obsidian.md/help/plugins/backlinks)
- [Bear Pro 功能与价格](https://bear.app/faq/features-and-price-of-bear-pro/)
- [OneNote 组织笔记](https://support.microsoft.com/en-us/onenote/organize-your-notes)
- [Joplin 使用指南](https://joplinapp.org/help/)、[附件](https://joplinapp.org/help/apps/attachments/)与[导入导出](https://joplinapp.org/help/apps/import_export/)
- [Logseq 文档](https://docs.logseq.com/)
- [思源用户指南](https://siyuannote.com/search)
- [Trilium 笔记](https://docs.triliumnotes.org/user-guide/concepts/notes)与[关系](https://docs.triliumnotes.org/user-guide/advanced-usage/attributes/relations)
- [Standard Notes 套餐](https://standardnotes.com/plans)
- [Notesnook 导出](https://notesnook.com/help/export-notes-from-notesnook)与[套餐](https://notesnook.com/help/plans-and-limits)
- [AFFiNE 桌面版](https://affine.pro/download)与[套餐](https://affine.pro/pricing)
- [AppFlowy 文档](https://docs.appflowy.io/docs)
