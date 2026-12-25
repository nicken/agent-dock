#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
src="$PWD/AgentDock.app"
dest="$HOME/Applications/AgentDock.app"
rollback="$HOME/Library/Application Support/Agent Dock/Rollback"
mkdir -p "$HOME/Applications" "$rollback"
codesign --verify --strict "$src"
[[ $(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$src/Contents/Info.plist") == app.agentdock.desktop ]]
[[ "$src" != "$dest" && ! -L "$dest" ]] || { echo '请从解压目录运行安装器，目标不能是软链接'; exit 1; }
tmp=$(mktemp -d "$HOME/Applications/.agentdock.XXXXXX")
ditto "$src" "$tmp/AgentDock.app"
codesign --verify --strict "$tmp/AgentDock.app"
if [[ -e "$dest" ]]; then
  oldid=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$dest/Contents/Info.plist")
  case "$oldid" in
    app.agentdock.desktop|local.nicken.CodexFloat) ;;
    *) echo '目标不是 Agent Dock，已停止'; exit 1 ;;
  esac
  for exe in AgentDock CodexFloat; do
    file="$dest/Contents/MacOS/$exe"
    [[ -f "$file" ]] || continue
    for pid in $(/usr/sbin/lsof -t -a -d txt "$file" || true); do
      [[ "${1:-}" == --restart ]] || { echo '请先在浮窗菜单退出 Agent Dock 再安装'; exit 1; }
      kill -TERM "$pid"
      sleep .6
      if kill -0 "$pid" 2>/dev/null; then echo '浮窗仍在运行，未替换'; exit 1; fi
    done
  done
  prior=$(mktemp -d "$rollback/previous.XXXXXX")/AgentDock.app
  mv "$dest" "$prior"
  echo "上一版保留在 $prior"
fi
if ! mv "$tmp/AgentDock.app" "$dest"; then
  if [[ -n "${prior:-}" ]]; then mv "$prior" "$dest"; fi
  exit 1
fi
rmdir "$tmp"
echo '应用已安装。打开浮窗「… → 接入管理」按需启用或修复。'
if [[ "${1:-}" != --stage-only ]]; then open "$dest"; fi
