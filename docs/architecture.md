# 架构与隐私边界

[返回首页](../README.md) · [接入说明](setup.md)

## 数据流

客户端事件或本地状态 → providers.py 与 monitor.py → 每约 2 秒一份快照 → 原生 Swift 面板或 portable.py。macOS 通过短生命周期子进程读取 JSON，Windows 和 Ubuntu 通过单独工作线程轮询。窗口行为独立维护，跨端回归用相同事件序列。

| 来源 | 输入 | 边界与保留 |
|---|---|---|
| Mac Codex / ChatGPT | 进程锁、只读 SQLite、任务事件和桌面日志 | 进入快照的标题可能含任务内容。客户端缓存与日志由原客户端管理。详见 [Mac 说明](legacy-mac.md) |
| Claude Code、可选的 Codex | 用户级 command Hook 的标准输入 | 读取事件 JSON，在本机 ~/.agent-dock/events.db 投影单会话最新状态。只保留来源、ID、轮次、状态、时间、项目末级名、TTY 和事件标记。忽略提示词、回复和工具参数。不向客户端输出审批决定 |
| OpenCode 2 | 默认 ~/.local/share/opencode/opencode.db 的 session_v2 表 | 只取 ID、目录、忙闲时间和结果，排除归档、挂起和子会话。权限与表单插件在 ~/.agent-dock/wait/ 建空文件，名称含会话、状态与请求 ID，回应后移除。只接受本轮开始后的请求 |
| 界面 | Mac 应用偏好或 ~/.agent-dock/position.json | 保存位置。用户主动点复制时会话 ID 进入系统剪贴板 |

默认配置在 ~/.claude/settings.json、~/.codex/hooks.json 和 ~/.config/opencode/plugins/agent-dock.js。Hook 接入支持标准 JSON，VS Code 的单项设置支持 JSONC 注释和尾逗号，拒绝覆盖异名启动器、冲突插件与目标文件软链。已有 JSON 字段保留，格式可能重排。按来源独立写入，若组合操作部分成功，请按命令输出逐项检查。启用后即使浮窗退出，监听仍会运行。监测器不上传遥测、不启动外部服务。用户主动点击链接或切换窗口由目标应用处理。

## 快照约定

- 每个来源每个会话至多一行。新来源使用来源名和会话 ID 组合，避免重名。每轮有唯一 turn，同一轮的 notice 用于区分后续交互。stamp 为 Unix 秒。目标缺失时禁止猜测窗口。
- running 表示执行，approval / input 表示已观察到待审批或提问。completed 仅接受明确的成功信号。failed / interrupted 不触发成功提示。初次扫描不补弹历史完成。新一轮或新请求可再次展开。
- Hook 的 PostToolUse 只代表工具事件，多个工具并行时可能提前清除等待。异常退出可能留下旧行。新来源持续一小时没有进展时可能转为 uncertain，24 小时后不再显示，已结束最多展示 15 分钟。旧 Hook 记录在后续写入时清理，停止使用后磁盘数据可能仍存在。OpenCode 事件丢失时，历史空标记可能残留，不跨轮次生效。
- OpenCode 的时间字段与数据库表来自本地 2.4.3，非稳定公共接口。事件与数据库都在本机时才能匹配。数据库无法读取时单独提示，其他来源继续更新。

## macOS 窗口定位

- 监测程序读取本机 Claude Code 和 OpenCode 进程的 PID、父 PID、工作目录和标准输入设备。Claude Code 以当前 PID 查找 ~/.claude/sessions 下的同名 JSON，核对交互类型和会话 ID。VS Code 插件进程向上匹配扩展宿主打开的窗口日志，识别窗口号及扩展宿主进程。
- OpenCode 使用 ~/.local/state/opencode/latest/tui/tabs.json 中的工作目录与会话关系，排除无终端的后台服务，要求完整目录和唯一终端客户端匹配。尊重 XDG_STATE_HOME。终端号可能被系统复用，因此不依赖 Hook 缓存的旧值。
- 点击时重新采集并比对 ID、PID 和目标。Ghostty 执行 focus 后核验选中标签的焦点终端。Claude Code 的 VS Code 路径通过本机扩展确认。目录和进程匹配表仅驻留内存，不写入新的持久化文件。

## VS Code 本地回执

每个本地扩展宿主在当前用户的 ~/.agent-dock/companion 下创建独立 Unix 套接字。目录必须为本人所有，其他用户不可访问。插件仅在可信工作区启动，不监听网络端口。请求只含扩展宿主 PID、Claude 子进程 PID 和会话 UUID。浮窗按窗口号复核进程，扩展再次检查父进程、交互类型和会话登记。校验失败不会跳到其他窗口。

校验通过后，扩展仅执行固定的 `workbench.action.focusWindow` 和 `claude-vscode.editor.open`，后者只接收会话 UUID。两条命令依赖当前 VS Code 与 Claude Code 的具体实现。扩展轮询窗口焦点和当前 Webview 类型，最多约 1.8 秒，调用方的本地通信等待上限为 5 秒。没有确认就报告具体原因，不再尝试不带目标的链接。

VS Code 标签接口没有暴露 Claude 内部会话 ID。回执证明目标宿主执行了指定会话的命令、窗口获得焦点且当前标签为 Claude Code，不能从标签独立回读 UUID。没有采集编辑器正文、对话文本或令牌。

## macOS 集成终端定位

Companion 为每个已取得 shell PID 的本地终端建立 `~/.agent-dock/companion/<扩展宿主 PID>-<shell PID>.sock`。目录仅限当前用户访问。浮窗将已有的会话终端设备名与 shell 的标准输入设备匹配，再通过宿主找到窗口号。仅有唯一匹配时使用扩展，外部终端沿用原有路径。

点击时重新采集会话并比对 ID、进程和目标，复查设备和窗口号。发给扩展的请求仅包含设备名。扩展核验当前终端对象、进程号和设备，聚焦窗口后调用 [Terminal.show(false)](https://code.visualstudio.com/api/references/vscode-api#Terminal)。只有该窗口获得焦点且选中终端仍对应同一进程时才报告成功。扩展不读取终端正文，不向终端输入命令，不打开网络端口。

## Windows 和 Ubuntu 的窗口归属

Hook 触发时记录可验证的窗口句柄、进程号及创建时间。Windows 优先选择可见的控制台窗口，也可从已知终端和编辑器的父进程中找唯一顶层窗口。Ubuntu 在 X11 环境中将窗口 PID 和进程链匹配，存在 WINDOWID 时额外核对该编号。窗口标题不用于匹配。

点击前重新查询会话和窗口，校验进程创建时间，调用 Win32 或 wmctrl 并复核前台窗口。无法判定时显示失败原因。应用无法据此选中 Windows Terminal 或 X11 内的具体标签，也无法从 OpenCode 的服务进程推断终端。当前 Companion 限本机 macOS。

## 安装边界

管理入口统一调用 manager.py，接入文件先计算变更并逐项复核，失败后只回退仍与本次写入一致的文件。VS Code 通过本地 CLI 安装随包提供的 VSIX。迁移先检查新扩展，若旧扩展仍在且尚无新连接则保留旧扩展。发现非本工具管理的自定义启动器时不覆盖。应用更新不主动重载 VS Code。

## 参考接口

[Claude Code Hooks](https://code.claude.com/docs/en/hooks)、[OpenCode 服务插件](https://opencode.ai/docs/build/plugins/server/)、[Codex Hooks](https://developers.openai.com/codex/hooks/)、[Codex App Server](https://developers.openai.com/codex/app-server/)。

## DeepSeek Harness

Beta 7 提供可选本地插件，在 macOS 的 DeepSeek Harness 0.3.0-rc.5 上验证。适配[桌面插件机制](https://github.com/deepseek-ai/deepseek-harness)，只接入 desktop 配置。SDK、独立命令行和网页实例不在范围内。

1. 界面端订阅工作区、运行状态和待交互对象，排除归档项。每个新请求分配临时标识。相同请求持续等待时只弹出一次，用户手动收起后等待下一次新请求。审批显示「待审批」，提问和其他表单显示「待回复」。
2. 后台从回合开始和结束事件得到回合边界。成功才弹出完成提示，中断和失败分开显示。只在已验证的本机客户端与插件之间通过 Harness 自带的已认证 owner 路由同步 ID、状态、显示名称和跳转回执。插件不监听额外端口，不接管审批，不读取聊天正文或将数据发给 Agent Dock 服务器。
3. `~/.agent-dock/harness` 保存插件文件摘要、实例标识、当前状态和最近一次定位请求与回执。状态文件 live.json 包含活跃和近期结束的会话 ID、状态、标题及所属项目名。标题来自 Harness 会话列表，可能包含用户输入的片段。优先显示工作区名称，缺失时取目录末级名称。插件不读取正文或发送完整项目路径。仅更新显示名称不会再次触发提醒，跳转始终校验原 ID、实例与回合。心跳超出 10 秒即忽略快照，结束提醒保留 15 分钟。关闭客户端不算任务成功。停用后停止采集，残留的状态文件可在退出客户端后删除。
4. 点选时复核实例、会话和回合，用 `dsh://open` 唤起桌面端。插件通过 `uiWorkspace.openSession` 选择目标，确认主视图打开该会话且获得焦点，再回传本次随机请求编号。归档、过期及不同实例的请求不会执行。未获确认会提示失败。桌面客户端需要已在运行。

### 可选缓存诊断

下面的命令独立读取历史缓存，只用于检查结构。实时提醒无需运行这条命令。

```sh
# 已安装的 Mac 应用
~/Applications/AgentDock.app/Contents/Resources/core/agentdock-core --probe-dsh
# 源码目录
python3 -IB monitor.py --probe-dsh
```

检测器从 `~/.dsh/storages/workspace.json` 合并各工作区的会话 ID，去重并排除归档项。仅对这些 ID 解析 `session_projcache/sessions` 下的 JSON。缓存可能包含正文，程序在内存中解析，只输出数量和检测结果，不记录 ID、标题、问题或正文，不连接网络，不修改客户端配置。常规浮窗轮询不读取这些文件。

| 输出 | 含义 |
|---|---|
| status | ok 表示结构可读，missing 表示未找到索引，unavailable 表示无法安全解析索引，partial 表示部分缓存不可用 |
| unarchived | 未归档会话数，含历史任务和空白页 |
| blank / open / closed / unknown | 空白、回合开启、回合关闭、信息不足。四项合计等于 unarchived |
| with_questions | 有未清空问题列表的会话数，可能与回合计数重叠 |

例如，启动客户端时即使发现多条 closed 记录，也不会弹出完成通知。turnOpen 只描述回合边界，不能据此判断待审批。回合字段冲突、单文件超过 8 MiB 或读取中断时保留未知状态。
