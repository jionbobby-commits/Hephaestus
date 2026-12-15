# Hephaestus Mobile（B1）

这是 V2.0 移动端数据层的第一个骨架，不是可安装的 APK/IPA。当前只包含：

- JSON 数据契约（TypeScript 类型）
- V2 SQLite schema
- 可替换的 SqliteClient 接口
- Node 22 SQLite 适配器（仅用于开发/契约测试）
- TypeScript DataPort（含附件上传、列表、下载、内容读取、引用计数删除与永久删除清理）
- 附件格式/校验辅助（attachment-format.ts）与可注入的 AttachmentBlobStore
- Node 文件系统附件适配器 NodeAttachmentStore（仅开发/本地测试使用）
- 共享 fixture 契约测试

附件数据层接口已在本目录实现，但 Capacitor 壳、原生 SQLite 插件、原生文件选择器/存储适配、UI、i18n 和网络传输在后续阶段接入；NodeAttachmentStore 只是本地开发适配器，本目录不声称已经有可运行 App 或网络上传服务。

## 环境

- Node.js 22（开发测试使用 22.14.0）
- npm（仅安装 typescript 与 @types/node）
- 不要求最终用户安装 Node

## 命令

~~~powershell
cd mobile
npm install
npm run typecheck
npm run test
~~~

npm run test 等价于：

~~~powershell
node --experimental-strip-types --experimental-sqlite --test tests/contract.test.ts
~~~

Node 22 会打印 Type Stripping / SQLite 的实验特性警告；测试结果以实际输出为准。2026-12-15 的附件生命周期/并发与移动端源码增量未运行 npm run typecheck 或 npm run test，未新增移动端测试。

## 附件接口

SqliteDataPort 可通过构造参数或静态 open(client, options) 注入 AttachmentBlobStore 与 maxAttachmentBytes（默认 20 MiB）：

- uploadAttachment(noteId, { name, mime?, data })：按后端规则校验文件名、魔数、大小并计算 SHA256，写文件与元数据/关联；回收站笔记拒绝上传。
- listAttachments(noteId)：保留原有列表实现。
- downloadAttachment(noteId, attachmentId)：校验附件大小与 SHA256，返回 bytes、媒体类型、inline 标志和响应头，始终按下载语义。
- readAttachmentContent(noteId, attachmentId)：同样校验，但仅安全栅格图片 inline=true，其他类型仍按下载处理。
- deleteAttachment(noteId, attachmentId)：在 BEGIN IMMEDIATE 写事务中解除当前笔记关联；仍有其他笔记引用时只解除关联，最后一条引用才删除元数据，提交后清理文件。
- deleteNote(noteId, true)：永久删除笔记并清理不再被任何笔记引用的附件元数据，提交后清理文件；回收站软删除不清理附件。

引用计数与元数据删除在单一写事务中完成，文件删除只发生在数据库提交之后；提交后清理失败最多留下未引用文件。上传、读取附件字节、删除最后一条引用以及带无引用附件的永久删除要求注入 AttachmentBlobStore；未注入时抛出 DataPortError，且不修改数据库。stored_name 按后端契约接受附件根目录下的规范相对 POSIX 路径（可含子目录）；NodeAttachmentStore 会检查根目录内含并拒绝符号链接路径。移动端没有后台孤立清理任务，也不提供 HTTP 上传或原生 UI。

## 与桌面端共享

- 契约样例：../contracts/v2/contract_fixture.json
- Python 实现：../app/v2
- 字段、时间格式、布尔转换、revision 冲突、key_ref 不暴露规则必须与 Python DataPort 一致。

## 安全

- 不写入真实用户数据库；测试使用内存 SQLite。
- AI 配置只保存 key_ref，读取不返回密钥。
- node_modules 不进 Git。
