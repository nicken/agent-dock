#!/bin/bash
# Self-contained macOS app. Keep staged files out of previous release folders.
set -euo pipefail
cd "$(dirname "$0")"
version=$(cat VERSION)
name="AgentDock-$version-macOS-$(uname -m)"
mkdir -p build dist
stage=$(mktemp -d "$PWD/build/stage.XXXXXX")
folder="$stage/$name"
app="$folder/AgentDock.app"
dir="$app/Contents"
mkdir -p "$dir/MacOS" "$dir/Resources" "$stage/lib"
cp Info.plist "$dir/Info.plist"
cp VERSION LICENSE "$dir/Resources/"
cp -R dsh-plugin "$dir/Resources/"
cp codex-bridge "$stage/lib/codex_bridge.py"
python3 -m PyInstaller --noconfirm --clean --log-level WARN --onedir --distpath "$stage/runtime" --workpath build/work --specpath build --name agentdock-core --paths "$stage/lib" --exclude-module tkinter --add-data "$PWD/opencode.js:." monitor.py
ditto "$stage/runtime/agentdock-core" "$dir/Resources/core"
cp "$dir/Resources/core/agentdock-core" "$dir/Resources/core/codex-bridge"
swiftc -swift-version 5 -module-cache-path "$PWD/build/swift" -target "$(uname -m)-apple-macos14.0" -O main.swift Navigate.swift Theme.swift Panel.swift Dock.swift Settings.swift -o "$dir/MacOS/AgentDock"
cp -R companion "$stage/companion"
cp LICENSE "$stage/companion/"
cmd=("${VSCE_BIN:-}")
if [[ -z "${VSCE_BIN:-}" ]]; then
  cmd=(npm exec --yes --package=@vscode/vsce@3.9.2 -- vsce)
fi
vsix="$dir/Resources/AgentDockCompanion.vsix"
(cd "$stage/companion" && "${cmd[@]}" package --no-dependencies --allow-missing-repository -o "$vsix")
cp "$vsix" "dist/AgentDock-$version-companion.vsix"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
cp README.md CHANGELOG.md VERSION LICENSE "$folder/"
mkdir -p "$folder/licenses"
python3 - "$folder/licenses" <<'COPY'
from importlib.metadata import distribution
from pathlib import Path
import shutil
import sys
target = Path(sys.argv[1])
source = Path(sys.base_prefix)
licenses = [source / "lib/python3.13/LICENSE.txt", source / "LICENSE.txt", source / "LICENSE"]
shutil.copy(next(f for f in licenses if f.is_file()), target / "Python.txt")
dist = distribution("pyinstaller")
license_file = next(f for f in dist.files if str(f).endswith("/COPYING.txt"))
shutil.copy(dist.locate_file(license_file), target / "PyInstaller.txt")
COPY
ditto docs "$folder/docs"
cp install.command uninstall.command "$folder/"
ditto -c -k --keepParent --norsrc "$folder" "dist/$name.zip"
(cd dist && shasum -a 256 "AgentDock-$version-companion.vsix" "$name.zip" > SHA256SUMS)
echo "$folder"
