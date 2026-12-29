# Agent Dock

**2.0.0-beta.11** · [MIT](LICENSE) · macOS / Windows / Ubuntu

![Agent Dock 浅色浮窗示例，展示待审批、进行中和已完成的会话](docs/preview.png)

在桌面边缘查看 Codex、Claude Code、OpenCode 和 DeepSeek Harness 的任务。鼠标移到细线处（首次为屏幕右上侧）显示进行中的会话数量，单击小边签展开，按住可拖动。需要审批、回复或任务刚完成时，面板自动弹出。单击会话尝试返回原窗口，右键可复制助手会话 ID。Agent Dock 不代替你审批。

收起时，状态线按 **橙色待处理 → 蓝色进行中 → 绿色已完成 → 灰色空闲** 的顺序显示当前列表的最高优先级。结束提醒最多保留 15 分钟。仅剩待确认、失败或中断时显示灰色，详情可在列表查看。

macOS 切换桌面后，仍可在当前桌面悬停边签、单击展开列表和查看自动提醒。

## 安装

从 [GitHub Releases](https://github.com/nicken/agent-dock/releases) 下载对应平台的安装包和 `SHA256SUMS`，核对摘要后解压。自动生成的 Source code 需要[自行构建](docs/release.md)。

解压完整安装包，保留外部目录中的卸载器。安装完成后打开浮窗，macOS 选择 **… → 接入管理**，Windows 和 Ubuntu 选择 **设置**。只启用需要的组件。新用户不必克隆源码、安装 Python 或手动编辑客户端设置。

| 系统 | 安装 | 日常启动 | 卸载 |
|---|---|---|---|
| macOS 14+ Apple Silicon | `install.command` | `~/Applications/AgentDock.app` | `uninstall.command` |
| Windows 10/11 x64 | `install.cmd` | `%LOCALAPPDATA%\Programs\AgentDock\AgentDock.cmd` | `uninstall.cmd` |
| Ubuntu 24.04 x64 | `./install.sh` | `~/.local/opt/AgentDock/AgentDock.sh` | `./uninstall.sh` |

Mac 用户升级时请退出旧浮窗后运行安装器，进入接入管理并选择「修复已启用项」。新版本自带 Codex 启动器和 **Agent Dock Companion**。后者合并了 Claude 编辑器和集成终端定位，旧扩展迁移完成后可在下次重开 VS Code 时释放。请等当前任务结束后再重开客户端。

## 支持范围

| 功能 | macOS | Windows / Ubuntu |
|---|---|---|
| Codex | 本地会话，VS Code 可选精确交互提醒 | 支持 Hook 的本地客户端 |
| Claude Code | 用户 Hook、插件面板和终端定位 | 用户 Hook，定位可确认归属的窗口 |
| OpenCode 2 | 数据库和插件，支持唯一终端 | 数据库和插件，尚无可靠窗口映射 |
| DeepSeek Harness 桌面版 | 实时状态、交互及完成提醒、按会话定位 | 包含同一插件，目标客户端实机兼容性待验 |
| ChatGPT 桌面普通聊天 | 按本地元数据尽力识别 | 暂不支持 |
| 返回窗口 | VS Code、Ghostty、Terminal、iTerm2 | Win32 或 X11 窗口级定位，不切换内部分屏或标签 |

**[接入 DeepSeek Harness](docs/architecture.md#deepseek-harness)**　先启动桌面客户端一次。选择「接入管理 → DeepSeek Harness → 启用」，在任务空闲时重开 Harness。从 Beta 7 升级时先选择「修复已启用项」并重开 Harness。显示「已连接桌面客户端」后，浮窗按标题和所属项目显示任务。尚未生成标题时显示「未命名会话」。

Ubuntu 窗口定位需要 X11、wmctrl 和 xprop。原生 Wayland、远程窗口及多个候选窗口可能无法定位。状态记录保留时间可能长于对应的进程，无法核对时会提示。完成提醒约保留 15 分钟。

当前为测试版，Mac 采用本地签名，尚未公证。Windows 包需要实机验收。请核对包来源和校验清单，不要关闭系统防护。

[安装、迁移与卸载](docs/setup.md) · [Mac 操作](docs/legacy-mac.md) · [数据与隐私](docs/architecture.md) · [开发、测试与发布](docs/release.md) · [路线图](docs/roadmap.md) · [变更记录](CHANGELOG.md)
