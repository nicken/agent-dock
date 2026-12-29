#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -B -m unittest discover -s tests
node tests/plugin.mjs
node tests/harness.mjs
node tests/window.mjs
node tests/terminal.mjs
if [[ $(uname -s) = Darwin ]]; then
  python3 -IB test.py
  mkdir -p build
  swiftc -module-cache-path "$PWD/build/swift" Dock.swift DockTests.swift -o build/test-dock
  build/test-dock
  swiftc -module-cache-path "$PWD/build/swift" PanelTests.swift Dock.swift Panel.swift Navigate.swift Theme.swift -o build/test-panel
  build/test-panel
  if [[ ${TEST_SPACES:-0} == 1 ]]; then
    swiftc -swift-version 5 -module-cache-path "$PWD/build/swift" -D SPACES_TESTS main.swift Navigate.swift Theme.swift Panel.swift Dock.swift Settings.swift tests/SpacesTests.swift -o build/test-spaces
    build/test-spaces
  fi
  swiftc -swift-version 5 -module-cache-path "$PWD/build/swift" tests/SettingsTests.swift Settings.swift Navigate.swift Theme.swift -o build/test-settings
  python3 -IB monitor.py --manage status | build/test-settings
fi
