# 版本记录

## 2.0.0-beta.9 · 2026-12-25

- 收起时在屏幕侧边保留一条青绿细线。鼠标停留后显示小边签，单击展开，移开后恢复细线。
- 拖动后细线跟随停靠方向和高度。待交互和完成提醒仍自动展开。Mac 选择「仅保留菜单栏」可连同细线一起隐藏。
- Beta 8 的 Companion 可以继续使用。此次升级无需重启 VS Code 或 Harness。

## 2.0.0-beta.8 · 2026-12-25

- DeepSeek Harness 会话显示标题、所属项目和来源。未命名时保留占位，名称生成后自动刷新。ID 仍可右键复制。
- 小边签默认隐藏。悬停显示，单击展开，移开隐藏。待交互与完成提醒仍直接展开会话列表。
- 从 Beta 7 升级请在接入管理选择「修复已启用项」，在任务结束后重开 Harness。

## 2.0.0-beta.7 · 2026-12-25

- DeepSeek Harness 桌面插件提供运行、待审批、待回复、成功、失败和中断状态。交互按请求去重，定位核对原会话和主视图焦点。
- 接入管理新增 Harness 启用、修复、停用和卸载。默认关闭，已安装用户需自行启用。
- 三端安装包统一由预发布标签触发，测试与校验通过后发布至 GitHub Releases。Mac 未公证，Windows 未签名。

## 2.0.0-beta.6 · 2026-12-25

- 浮窗、侧边签、接入管理与首页采用浅色主题，保留拖动、提醒和窗口定位。
- 新增 DeepSeek Harness 桌面会话汇总诊断，按需运行，不参与提醒。
- 公开 MIT 源码与三端构建工作流。

## 2.0.0-beta.5 · 2026-12-25

- Mac 应用统一为 app.agentdock.desktop，内置 Codex 启动器和运行时，保留旧偏好与正在运行的旧窗口兼容。
- 将 Window Bridge 和 Terminal Bridge 合并为 agentdock.companion。新扩展使用独立的本机通信目录。
- 三端提供按用户安装、接入检查、启用、修复、停用、卸载与可恢复的旧目录。配置冲突时保留用户修改。
- Windows 和 Ubuntu 在能核对窗口归属时尝试跳转，右键复制 ID。暂不定位多标签窗口内的具体标签。
- 新增 MIT 许可、发布快照流程、设置页与安装回归测试。

## 2.0.0-beta.4 · 2026-12-16

- 修复在 Mac 上点击 VS Code 集成终端中的 Claude Code 会话提示找不到标签的问题。浮窗同时显示窗口号和终端设备名。
- 新增独立扩展 Agent Dock Terminal Bridge，核对当前终端进程、设备、前台窗口和选中标签。已在本机多窗口、多终端环境验证 Claude Code 完成行跳转和错误设备拒绝。
- 同一路径适用于已有明确终端归属的 Codex CLI、OpenCode 记录。这两种助手的集成终端跳转尚未实机验证。原有 Claude 面板扩展、OpenCode 同目录多终端限制及 Windows、Ubuntu 行为保持不变。

## 2.0.0-beta.3 · 2026-12-15

- macOS 上的 Claude Code 插件会话改为直接请求目标 VS Code 扩展宿主。新增随包提供的 Agent Dock Window Bridge。确认窗口有焦点且当前标签为 Claude Code 后才按成功处理。
- 宿主不匹配、缺少扩展、标签未确认或超时会显示提示。移除 Claude Code 主点击路径中的系统链接。Codex、终端和 OpenCode 路径保持不变。

## 2.0.0-beta.2 · 2026-12-15

- macOS 新增 Claude Code 的终端标签及 VS Code 插件会话定位，OpenCode 2 的终端客户端定位。Ghostty 切换后复核焦点终端。
- 单击缺少目标的记录时保留剪贴板，右键可主动复制 ID。点击前复核当前进程和窗口。Windows、Ubuntu 的点击行为保持不变。

## 2.0.0-beta.1 · 2026-12-15

- 项目改名为 Agent Dock。macOS 保留原应用标识、侧边栏位置和 VS Code 启动器，监测程序随包分发。
- 新增 Claude Code 生命周期 Hook，以及 OpenCode 2 的本地状态读取和权限、表单事件监听。可分别接入、撤销。
- 提供 Windows x64、Ubuntu x64 便携浮窗，支持自动展开、拖动定位、分页和复制会话 ID。Codex 通过 Hook 接入。
- macOS Apple Silicon 已在开发机验证。Ubuntu x64 已在容器验证核心，Windows 桌面和 Ubuntu 图形会话待实机验收。未签发公开发布证书。
- 迁移前先退出旧浮窗，保留 VS Code 启动器路径。回退步骤见 [安装文档](docs/setup.md)。

## 1.4.0 · 2026-12-14

原生 macOS 版本，支持拖动边签、位置记忆和吸附。Git 标签保存源码基线。更早版本的行为见 [macOS 说明](docs/legacy-mac.md)。
