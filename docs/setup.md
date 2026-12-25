# 安装与卸载

[返回首页](../README.md) · [状态与隐私](architecture.md)

## 首次安装

1. 解压整个包，核对 SHA-256 清单。以日常使用助手的系统账户运行 [对应安装器](../README.md#安装)。关闭其他版本的浮窗。安装器不设置登录自启。
2. 从安装目录启动应用。macOS 展开边签后选择「… → 接入管理」，Windows 和 Ubuntu 选择「设置」。各项可独立启用、停用或修复。Mac 的 ChatGPT 普通聊天和桌面 Codex 显示开关在浮窗菜单里。
3. 新开任务验证运行、审批和完成提示。空白页不计数。已配置表示接入文件存在，客户端加载状态仍需用实际任务验证。等现有任务结束后再重开对应客户端。
4. Ubuntu 图形桌面请安装中文字体。X11 窗口定位可用 `sudo apt install wmctrl x11-utils` 补齐依赖。缺少桌面接口时可继续查看任务状态。

## 接入清单

| 组件 | 启用后的变化 | 停用后的变化 |
|---|---|---|
| Claude Code | 在用户目录 `.claude/settings.json` 增加本工具的状态 Hook | 仅移除匹配本安装路径的条目 |
| OpenCode 2 | 增加 `.config/opencode/plugins/agent-dock.js` 收集审批和表单事件 | 仅移除内容相同的插件，基础只读监测可继续 |
| Mac Codex | VS Code 默认用户设置的 `chatgpt.cliExecutable` 指向应用内的 `Contents/Resources/core/codex-bridge` | 撤销本工具的启动器设置，基础只读监测可继续 |
| DeepSeek Harness | 在 `~/.dsh/profiles/desktop/node_modules/dsh-agent-dock` 安装本地插件，在同一配置目录的 `cordis.patch.yml` 增加一项 insert | 移除匹配的配置、标记和插件文件。已有自定义修改会被保留并报告冲突 |
| Mac Companion | 安装随应用提供的一个本地 VSIX，ID 为 `agentdock.companion` | 卸载本工具的辅助扩展，保留官方扩展 |
| Windows / Ubuntu Codex | 在 `.codex/hooks.json` 添加本工具的 Hook | 删除匹配本安装路径的条目 |

从 Beta 7 升级时，选择「修复已启用项」以更新 Harness 插件。旧插件无法提供标题和项目名。Harness 启用、修复或停用后，在任务结束时正常重开桌面客户端。等到接入管理显示「已连接桌面客户端」。如需回退到 Beta 6，先在 Beta 7 里停用 Harness，旧版无法管理此插件。

VS Code 接入面向本机标准版默认配置。启动器使用官方 Codex 扩展自带的程序。Companion 只在可信的本地工作区运行。它不修改 Ghostty 和 shell 配置，不向终端输入命令。Mac 首次切换外部终端可能出现系统自动化授权提示。不要为解决连接问题而关闭工作区信任保护。

## 旧版迁移与回退

- Mac 安装器保留旧应用于 `~/Library/Application Support/Agent Dock/Rollback/`。用原来的安装路径升级。选择「修复已启用项」会识别已知旧版启动器，迁移到应用内，先安装 Companion 再移除旧辅助扩展。若新扩展尚未连接，请打开一个可信本地窗口后再修复。结束任务前无需重载 VS Code。原版启动器可能仍在已开的窗口内运行。
- 旧版 Windows、Ubuntu 解压即用的用户，先在旧目录执行 disable 脚本撤销旧路径，再运行新安装器。升级已安装版时先退出应用，从新解压目录运行安装器。旧目录保留在安装位置旁的 AgentDock-previous-* 中。
- 回退前先卸载当前接入并退出浮窗，再恢复上一版到相同安装路径。按旧版说明重新接入。Mac Beta 4 的两个 VSIX 在旧版包里，旧版精确提醒还需要原源码目录。若只需恢复官方 Codex，停用 Codex 接入即可。
- 遇到自定义启动器、非标准 Hook、第三方同名插件或无法解析的文件时会提示冲突。保留原文件，按对应客户端说明核对。批量操作会先校验文件，失败时尝试回退本次写入。VS Code 扩展的安装与移除由客户端独立执行，失败后请重新检测。

## 卸载

只撤销某个接入可点「停用」。退出浮窗不会自动撤销已安装的 Hook 和扩展。彻底移除运行入口时，先结束任务，再退出浮窗，在**最初解压的外部目录**运行对应卸载器，按提示输入 `UNINSTALL`。若接入撤销失败，请先处理提示的冲突。卸载器不删除用户历史聊天。

macOS 将应用放入废纸篓，Windows 和 Ubuntu 将已管理目录移入可恢复的同级目录。保留回退包、客户端管理的扩展缓存和本地状态。确认不再回退后可手动清理已确认属于本工具的回退目录、`~/.agent-dock/` 和 Mac 的 `~/Library/Caches/app.agentdock.desktop/`。不要删除客户端的整个配置目录。原有的配置文件可能保留空对象。

## 诊断与命令行

Mac 可执行下列命令。Windows 和 Ubuntu 的安装目录提供 check 脚本。也可以用包内 Python 加 `-IB monitor.py` 作为命令前缀。

```sh
CORE="$HOME/Applications/AgentDock.app/Contents/Resources/core/agentdock-core"
"$CORE" --manage status
"$CORE" --manage enable claude opencode
"$CORE" --manage repair all
"$CORE" --manage disable claude
"$CORE" --manage uninstall all
```

每行均为独立示例。支持的名称为 claude、opencode、codex、dsh 以及 Mac 的 companion。修复只处理已检测到的接入。Windows 和 Ubuntu 的 enable 脚本用于一次启用三个来源，日常建议通过界面按需启用。

若数据为空，核对当前账户、CODEX_HOME、CLAUDE_CONFIG_DIR、XDG_CONFIG_HOME 和 XDG_DATA_HOME。图形应用和终端可能使用不同环境变量。OpenCode 依赖新版 session_v2 表。Windows 系统可能拒绝窗口置前，Linux 的原生 Wayland 窗口不能通过 X11 保证定位。无法唯一匹配时，右键复制 ID 手动查找。OpenCode 同目录多终端问题继续挂起。
