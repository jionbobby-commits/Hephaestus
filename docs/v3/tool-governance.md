# V3 工具契约与写入治理设计

> 当前已实现并可执行的是 `app/v2/ai/tools.py` 的三个只读工具及其单元测试。它们是未来 Agent 的内部积木，不是已上线的聊天功能。写入工具、批准、审计与撤销只有设计，没有代码/表/迁移/API。

## 1. 本次实际实现：受限只读工具层

位置：`app/v2/ai/tools.py`。依赖既有 `SqlAlchemyDataPort` 读取，不新增数据库模型，不改前端、Bridge、HTTP 路由、现有 Provider 适配器或人格。调用者必须提供不可省略的关键字参数 `allowed_tools`。

```python
service = NoteToolService(port)
grant = {'search_notes', 'get_note'}
definitions = service.definitions(allowed_tools=grant)
result = service.execute('search_notes', {'query': '项目'}, allowed_tools=grant)
```

`definitions(...)` 按稳定顺序返回已授予工具的 Pydantic JSON schema/说明/风险；`ToolDefinition.for_openai()` 生成 `{type: function, function: {name, description, parameters}}`。`execute(...)` 返回 `ToolResult`；模型角色消息序列化用 `to_model_content()`。内部可调用不代表 Provider 已经收到这些定义。

### 1.1 工具与参数

| 工具 | 风险/确认 | 输入（多余字段拒绝） | 成功输出 |
| --- | --- | --- | --- |
| `search_notes` | read / 不需确认 | `query?` 非空至 200 字符；`tag_id?`；`favorite?`；`limit` 1–20，默认 10；`sort` 使用现有 `Sort`，默认 `updated` | `items[{id,title,excerpt,category,tags[{id,name,color}],is_favorite,attachment_count,updated_at,revision}]`，以及 `total/returned/has_more` |
| `get_note` | read / 不需确认 | `note_id`；`text_offset` 0–1,000,000，默认 0；`text_limit` 1–20,000，默认 12,000 | `id/title/content_text/content_length/text_offset/next_offset/has_more`、分类/标签/收藏/时间/revision、附件元数据 `id/name/mime/size/kind` |
| `list_tags` | read / 不需确认 | 不接受参数 | `items[{id,name,color}]`、`total` |

- 搜索复用 DataPort 的标题/正文查询、标签、收藏过滤和真实分页语义，固定 `trashed=False`、`page=1`、`page_size=limit`；`has_more = total > returned`。
- 摘要把连续空白压成空格，长度超过 240 字符时截取命中附近窗口并加最多两个省略号；无 query/无命中时从开头。摘要是预览，不替代 `get_note`。
- `get_note` 只读正常笔记；回收站/不存在都返回同一个 `note_not_found`，避免把回收站 ID 变成可遍历范围。长文按字符切片；`next_offset` 只在后面还有内容时给出。
- `get_note`/搜索只输出纯文本/元数据，不输出 `content_html`、附件二进制、存储路径、哈希或内部 DB 字段；附件信息只用于让模型提出后续操作，不代表模型已读取文件内容。

### 1.2 强制安全不变量与错误

- 空授予暴露零工具、执行任何工具都失败；不把“未传”解释为全允许。`allowed_tools` 不是字符串（防逐字符误授予）；未知授予名称直接 `ValueError`，不静默忽略。
- 执行时先验证名称/授权再分发。未知工具名（包括试图调用尚未实现的 `create_note/update_note/delete_note`）返回安全失败 `tool_not_found`；已知但不在 grant 返回 `tool_not_allowed`。本次实现没有写工具或通配符。
- `ToolCallRequest` 只是模型调用的形状假设，其参数从不被信任。参数必须为 JSON 对象，Pydantic 校验类型/边界/额外字段；失败返回通用 `invalid_arguments`，不回显恶意输入。
- 错误：`note_not_found`、`invalid_reference`、`storage_error`。DataPort/SQLAlchemy 细节不返回给模型；意外 `RuntimeError` 等编程错误会继续抛出，不被伪装成用户可恢复的工具失败。
- 工具不写库，也不改 revision/时间戳。`ToolRisk` 中 write/destructive 仅为未来分类预留，当前不会执行。
- 真实用户数据未进入这些测试；新测试使用内存 SQLite 和虚构笔记。**已执行：** `tests/test_v2_ai_tools.py` 19 passed / 0.74s；加既有 AI/DataPort/契约六个套件 106 passed、1 skipped、2 warnings / 8.12s。尚未验证 Provider tool loop、真实模型输出、网络/HTTP 集成。

## 2. 未来工具集：类型固定，读写分离

| 目标工具 | 类别 | 论点/契约建议 | 关键限制 |
| --- | --- | --- | --- |
| `search_notes` / `get_note` / `list_tags` | read | 如上 | 已实现内部版本；未来只从显式会话 grant 生成定义 |
| `summarize_note` | read 辅助/非落库 | 对已选/已读笔记生成摘要/要点；返回带源 note ID+revision 的建议文本 | 发送正文给 Provider 需读权限；不要把摘要伪称事实。保存摘要只能另走 create 新草稿确认 |
| `create_note` | write | 仅创建**新草稿**；模型提出标题/结构化正文/分类/标签，服务器用 canonical renderer 生成 text/html | 不覆盖旧笔记；先提案、后确认；结果 ID/revision 明确，可撤销 |
| `update_note` | write/较高影响 | 目标 ID、`base_revision`、fields/替换范围；服务器生成字段级 diff | 必须基于已确认 revision；源已变化 → 冲突，不自动覆盖、不静默 rebase；text/html 由 owner 同步生成 |
| `append_note` | write | 目标 ID、`base_revision`、追加内容/位置 | 仍是写操作，有预览/确认/审计/补偿撤销；不绕过 canonical renderer |
| `organize_note` | write | 目标 ID、`base_revision`、标签 ID 集合/分类/收藏等明确变更 | 不按名字猜 ID；不改无关字段；批量需显式列出目标，可能升级为高风险；标签增删/收藏目前缺统一 revision 语义，需先修 owner |
| `trash_note` | destructive（可恢复） | 目标 ID、revision、原因；优先软删除 | 用户确认；撤销是带状态检查的 restore；并发编辑不得被删掉 |
| `delete_note`（永久） | destructive/高风险 | 目标 ID、revision、不可逆声明；默认不暴露给 AI | 独立高强度确认；prefer soft delete；本期不实现 |

“整理全部笔记/自动分类/批量重写”不是增加一个工具名就完成。它需要多目标列出、预算/失败恢复、逐项或可审查批次 diff、审计和局部撤销；在单条链路成熟前不默认开放。AI 不直接写 SQLite，不自行拼未消毒 HTML；复用现有 `NotePatch`/renderer 的 owner 语义，尤其不能只改 `content_text` 而留旧 HTML，或只改 HTML 而让 text 漂移。

## 3. 权限范围

- 建议服务端策略 scope：`notes:read`（搜索/读取纯文本元数据并发送给选定 Provider）、`notes:create_draft`、`notes:update`、`notes:organize`、`notes:trash`、`notes:purge`（最高风险，单独且默认关闭）。无隐式通配/继承管理员。
- 读取默认关闭；用户明确开启笔记读取或选中笔记/标签范围后才把内容交给当前 Provider。普通聊天模型不能从“帮我总结全部”自动获得授权。grant 的来源、确认动作、会话/工作区/设备与时间由服务器/UI 记录，模型不能修改；撤销应立即影响下一次调用。
- 模型只能请求 grant 之内的工具；写操作要两次独立事实：存在 scope，**且**用户确认了该具体提案。scope 不预先批准未来所有写入。
- 服务端必须重新验证，不依赖提示词/前端隐藏按钮。当前 Capability 只证明本机 UI/桥访问，不是多用户身份；远程审批须真实认证，导出/外发属于另一高风险边界。

## 4. 写入提案、确认、执行状态机（未来）

```text
模型提议 -> proposed --拒绝/过期--> rejected/expired（无写入）
             |
          用户明确确认（服务器校验）
             v
          approved -> applying -> applied -> undone（可逆补偿成功）
                          |           |
                         failed      undo_conflict（目标已变，不覆盖）
```

1. **提议只读**：模型产生结构化工具调用；服务端校验参数、scope、风险和目标。写工具不立即调用 DataPort，而是把 canonical 参数、目标、源 revision/内容指纹、预览/差异、到期时间等持久化为提案；只回显“等待确认”。供应商可见的是提案描述，不是批准凭据。
2. **预览**：UI 从服务端读取实际目标/来源与字段级 diff（新增/删除/修改），显示新建草稿还是修改哪条笔记、基于哪个 revision、将影响哪些标签/笔记。文本作为不可信内容转义渲染。每次确认只对应确切 proposal id + 参数/预览内容哈希 + 源版本；内容变更即需新确认。
3. **用户动作**：确认/拒绝是 UI 的独立服务器端点；模型/工具结果不能调用或伪造。确认令牌由服务器签发、单次使用、短时有效、与提案绑定，不写日志/不开给模型，不能用于另一提案/另一设备。远程需要真实用户身份/会话和防 CSRF；高风险还需服务器发起的第二次独立确认（如永久删除/批量覆盖），不是同一个“确认”按钮自动通过。
4. **原子 apply**：数据库写事务里重新读取提案并 CAS `approved→applying`、核对未过期/未撤销/scope、核对源 revision/目标仍匹配，再执行业务写。唯一操作键/重复确认返回同一结果（如新建只产生一篇）。事务中完成结果/新 revision 与 proposal 状态、审计事件；失败则无笔记半写，记录安全错误。SQLite 可用单连接 `BEGIN IMMEDIATE`/条件 UPDATE 实现，须由 owner 封装，不能依赖当前非原子 revision 检查。
5. **过期/冲突**：过期、已被拒绝、另一确认已应用、源已编辑/移入回收站、scope 已撤销都明确失败，保留提案/原因供查看。并发冲突不自动用模型旧版本盖新内容。失败后可重新读取生成新提案，不能重放旧令牌。
6. **只在 apply 改变笔记**：模型、预览、确认本身都不改正文；最后写入才更新 revision/活动时间/审计。application/in-flight 状态不能永久卡住：崩溃恢复可按事务事实判断已提交或未提交，幂等键防重复创建。

### 需要落盘的逻辑记录（设计，未建表/未迁移）

| 记录 | 必要字段（概念） | 说明 |
| --- | --- | --- |
| 授权 | scope、会话/工作区、设备/用户、授予/撤销时间 | 明确默认拒绝，可由用户在设置/聊天撤销；不存 Provider 密钥 |
| 提案 | UUID、会话、工具/风险、参数（含必要文本）、canonical hash、目标与 base revisions/前值指纹、预览 diff、状态、创建/到期/决定/应用时间、结果 note id/revision、幂等键 | 文本是用户数据，按本地敏感数据保护与保留期限处理，不写日志；拒绝/过期后按策略清理 |
| 撤销记录 | 原提案、逆操作所需前值快照/字段、结果 revision、状态/过期 | 为恢复必须保存足够旧内容，但不要与只追加审计混为一份，过期清理；不得在未恢复/检查前丢失 |
| 审计事件 | 单调 seq/event id、时间、actor（本机用户/设备）、Provider/model、工具/scope、目标 ID、base/result revision、前后值哈希、批准/拒绝来源、状态/错误码、undo 关联 | append-only 语义，最小必要内容，不存 Key/完整正文/整段模型私密提示；仅本地同用户 DB 时无法承诺抵抗同用户篡改，可用受限权限/哈希链增强篡改证据但不要宣称法律级不可否认 |

任何这些表都需独立 schema 版本和迁移：备份→schema 校验→事务迁移→完整性/计数校验→失败恢复；先 dry-run/虚构库，再经用户确认才可触及真实数据。不能修改 V2 状态标记伪装新旧库或重建用户库。

## 5. 撤销（有条件的补偿写，不是时间倒流）

| 原动作 | 可行逆操作 | 条件/风险 |
| --- | --- | --- |
| `create_note` 新草稿 | 通过 owner 软删除/移入回收站；以后可由用户恢复 | 仅当结果仍是当前 revision（未再编辑）；已编辑则提示冲突、让用户决定，不静默删掉新工作 |
| `update_note` / `append_note` | 用保存的受影响字段前值生成一次新的补偿更新，revision 增一 | 目标必须仍是 AI 结果 revision；用户/他设备已改则 `undo_conflict`；前值和 result_revision 绑定；文本/HTML 经 owner 同步生成 |
| `organize_note` | 恢复原标签集合/分类/收藏状态 | 目前须先补统一原子 revision，否则只做显式冲突检查并说明限制；不覆盖后续用户操作 |
| `trash_note` 软删除 | 恢复（restore）后在确认中重新核对 | 回收站仍可恢复；若被永久清理则无法撤销 |
| 永久删除/外发 | 不承诺自动撤销 | 默认禁用/独立高风险；审核保留期与权限，不能假装可回滚外部系统 |

撤销本身是显式用户动作，走权限/版本/审计；它不删除原审计或原提案，而追加 undo 事件/结果。若无法安全逆操作，显示冲突/影响，不强行覆盖。

## 6. 验证计划（未来实现时）

- 当前已过：19 个只读单测（schema/空授权/拒未授予/无写能力/无泄露参数错误/过滤分页/摘要边界/分段/回收站遮蔽/无读取副作用/存储异常/程序错误不被吞）。
- Provider loop 接入时：无显式 grant 不发工具定义；只发送已授予定义；模型只请求不存在的写工具不会产生写入；解析失败/多工具/循环上限/超时/取消/流中断都停止并有安全状态；工具输出不会被当系统指令；提示注入不能改变 scope/确认。
- 写入持久化时：拒绝/过期后零笔记变化；重复确认只产生一次；并发确认一个赢；进程在事务前后崩溃无半写；源 revision 变化返回冲突且保留旧内容；标签/收藏/附件与 note revision 的一致性；预览与最终落盘 diff 一致；撤销成功/冲突/撤销本身可审计；恶意 HTML/巨大输入被拒或安全转义。
- 迁移时：旧库只读/升级数据量/hash 对比；回滚/备份恢复；不修改真实用户库，全部先虚构库。真实 Provider 测试单独记录并遵守不发送真实笔记。
