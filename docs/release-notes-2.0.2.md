# Hephaestus V2.0.2 RC1 — Modern Workspace & Windows Desktop

**预发布候选版。** V2.0.0 及其原有资产保持不变。请在完整验收前谨慎使用候选版。

## 更新亮点

- 三栏知识工作台、绿色深浅主题、响应式布局和分组设置。
- 笔记列表与编辑体验优化，多词搜索、命中摘要和 Ctrl + K 快捷键。
- V2 附件管理和桌面维护入口，批量导出 Markdown、附件与 JSON 元数据 ZIP。
- 备份与恢复流程加固，保留现有数据与备份入口。

## Windows 安装

使用 Windows 10/11 x64，并确保已安装 Microsoft Edge WebView2 Runtime。下载并运行安装包，默认按当前用户安装到 `%LOCALAPPDATA%\Programs\Hephaestus`。从开始菜单启动。

升级前请创建备份并关闭 Hephaestus。安装程序使用固定 AppId，数据目录与程序目录分离。独立测试完成了 V2.0.1 到本候选的升级，虚构数据库和标记文件保持不变。卸载默认保留数据。

## 安装包校验

- 文件 `Hephaestus-Setup-2.0.2-rc.1.exe`
- 大小 `26,626,498 bytes`
- SHA256 `FC93490D127C7F31E0912F60E8D27A6EDD409978171E13F03CAA85AA3B9FF1E8`
- 随附 `SHA256SUMS.txt`。安装后的 EXE 与本地指定单文件 EXE 的 SHA256 一致。

## 已知限制

- 打包 EXE 能打开窗口并启动后端，等待 50 秒仍未观察到页面加载完成事件。完整打包桥接交互尚未验收。
- 源码桌面入口已验证真实 pywebview 保存对话框、取消与导出。附件下载只验证了界面反馈，实际落盘尚未验证。
- ZIP 安全专项未验收。当前构建流程未执行代码签名，Windows 可能显示未知发布者提示。

## 反馈

请在 [GitHub Issues](https://github.com/jionbobby-commits/Hephaestus/issues) 提交版本、Windows 版本、复现步骤和经过脱敏的日志。请勿附带真实笔记、数据库或密钥。