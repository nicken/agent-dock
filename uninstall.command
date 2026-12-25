#!/bin/bash
set -euo pipefail
app="$HOME/Applications/AgentDock.app"
if [[ ! -e "$app" ]]; then echo '未安装'; exit 0; fi
[[ ! -L "$app" && $(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Contents/Info.plist") == app.agentdock.desktop ]]
codesign --verify --strict "$app"
if /usr/sbin/lsof -t -a -d txt "$app/Contents/MacOS/AgentDock" >/dev/null; then
  echo '请先在浮窗菜单中退出 Agent Dock'; exit 1
fi
echo '将卸载接入并把应用移入废纸篓。保留历史聊天、本地状态及回退包。'
read -r -p '输入 UNINSTALL 继续  ' confirm
[[ "$confirm" == UNINSTALL ]] || exit 0
"$app/Contents/Resources/core/agentdock-core" --manage uninstall all
mkdir -p "$HOME/.Trash"
holding=$(mktemp -d "$HOME/.Trash/AgentDock.XXXXXX")
mv "$app" "$holding/AgentDock.app"
echo '已卸载，任务结束后请重开相应客户端。'
