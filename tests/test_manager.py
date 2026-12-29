import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import configure
import manager
import native_windows as native


class ManagerTests(unittest.TestCase):
    def test_marker_update_leaves_compatible_companion_installed(self):
        with patch.object(manager, "VERSION", "2.0.0-beta.11"), \
             patch.object(manager, "extensions", return_value={manager.COMPANION: "2.0.0-beta.8"}), \
             patch.object(manager, "invoke") as invoke:
            manager.extension_change(True)
            invoke.assert_not_called()
            self.assertTrue(manager.compatible_companion("2.0.0-beta.9"))
            self.assertTrue(manager.compatible_companion("2.0.0-beta.10"))
            self.assertFalse(manager.compatible_companion("2.0.0-beta.7"))
            self.assertFalse(manager.compatible_companion(None))

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.settings = self.root / "settings.json"
        self.claude = self.root / ".claude"
        self.config = self.root / ".config"
        env = patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.claude),
                         XDG_CONFIG_HOME=str(self.config), CODEX_HOME=str(self.root / ".codex"))
        env.start()
        self.addCleanup(env.stop)
        self.bridge = self.root / "app with spaces" / "codex-bridge"
        self.bridge.parent.mkdir()
        self.bridge.write_text("test")
        self.bridge.chmod(0o755)

    def test_jsonc_roundtrip_and_legacy(self):
        before = b'\xef\xbb\xbf// settings\n{\n "url":"https://local", /* nested */ "a":{"b":true,},\n}\n'
        self.settings.write_bytes(before)
        _, _, after = configure.plan(self.settings, True, self.bridge)
        self.settings.write_bytes(after)
        self.assertEqual(configure.plan(self.settings, False, self.bridge)[2], before)
        self.settings.write_text(json.dumps({configure.KEY: str(Path("codex-bridge").resolve()),"other":7}))
        updated = configure.plan(self.settings, True, self.bridge)[2]
        self.assertEqual(json.loads(updated), {configure.KEY:str(self.bridge), "other":7})

    def test_protect_custom_launcher_and_duplicate_keys(self):
        for original in ['{"chatgpt.cliExecutable":"/other"}', '{"a":1,"a":2}', '{"bad":']:
            self.settings.write_text(original)
            with self.assertRaises(ValueError):
                configure.plan(self.settings, True, self.bridge)
            self.assertEqual(self.settings.read_text(), original)
        self.settings.write_text('{"chatgpt.cliExecutable":"/custom"}')
        _, before, after = configure.plan(self.settings, False, self.bridge)
        self.assertEqual(before, after)

    def test_repair_does_not_enroll(self):
        manager.change(["claude","opencode"], "repair")
        self.assertFalse(self.claude.exists())
        manager.change(["claude"], "enable")
        file = self.claude / "settings.json"
        obj = json.loads(file.read_bytes())
        del obj["hooks"]["Stop"]
        file.write_text(json.dumps(obj))
        self.assertEqual(manager.status("claude")["state"], "repair")
        manager.change(["claude", "opencode"], "repair")
        self.assertEqual(manager.status("claude")["state"], "on")
        self.assertFalse(self.config.exists())

    def test_conflict_before_writes_and_rollback_after_error(self):
        plugin = self.config / "opencode/plugins/agent-dock.js"
        plugin.parent.mkdir(parents=True)
        plugin.write_text("custom")
        with self.assertRaises(ValueError):
            manager.change(["claude","opencode"], "enable")
        self.assertFalse(self.claude.exists())
        with patch.dict(manager.LABELS, companion="Test"), \
             patch.object(manager, "extension_change", side_effect=OSError()):
            with self.assertRaises(OSError):
                manager.change(["claude","companion"], "enable")
        self.assertFalse((self.claude/"settings.json").exists())
        self.assertEqual(plugin.read_text(), "custom")

    def test_install_before_retire_and_no_other_uninstall(self):
        installed = {name:"old" for name in manager.OLD}
        installed["third.party"] = "1"
        calls = []
        def invoke(op, name, *args):
            calls.append(op)
            if op == "--install-extension":
                installed[manager.COMPANION] = manager.VERSION
            else:
                installed.pop(name)
        with patch.object(manager, "extensions", side_effect=lambda: dict(installed)), \
             patch.object(manager, "VSIX", self.bridge), patch.object(manager, "invoke", invoke), \
             patch.object(manager, "live_companion", return_value=1):
            manager.extension_change(True)
            manager.extension_change(True)
            self.assertEqual(calls, ["--install-extension","--uninstall-extension","--uninstall-extension"])
            manager.extension_change(False)
            self.assertEqual(installed, {"third.party":"1"})

    def test_no_uninstall_if_new_extension_unconfirmed(self):
        with patch.object(manager, "extensions", return_value={manager.OLD[0]:"old"}), \
             patch.object(manager, "VSIX", self.bridge), patch.object(manager, "invoke") as invoke:
            with self.assertRaises(ValueError):
                manager.extension_change(True)
            self.assertEqual(invoke.call_count, 1)


class WindowTests(unittest.TestCase):
    def test_window_identity(self):
        self.assertEqual(native.choose({11:32,12:32}, [30,32]), 0)
        self.assertEqual(native.choose({11:32,12:32}, [30,32], 12), 12)
        self.assertEqual(native.choose({11:32}, [30,32], 12), 0)
        self.assertEqual(native.choose({11:32}, [30]), 0)
        self.assertEqual(native.choose({11:32}, [30,32]), 11)
        self.assertEqual(list(native.parents(4, {4:3,3:4}.get)), [4,3])
        self.assertTrue(native.focus("win32:5:99:4;exit"))

    def test_linux_reuse_and_focus(self):
        with patch.object(sys, "platform", "linux"), patch.object(native, "linux_process", return_value=(1,70)), \
             patch.object(native, "xwindows", return_value={42:100}), \
             patch.object(native, "xcmd", return_value="window id # 0x2a") as command:
            self.assertTrue(native.focus("linux:42:100:50"))
            self.assertTrue(native.focus("linux:42:99:70"))
            command.assert_not_called()
            self.assertFalse(native.focus("linux:42:100:70"))
            command.assert_any_call("wmctrl", "-ia", "0x2a")

    def test_win32_reuse_and_focus(self):
        from unittest.mock import Mock
        api = Mock()
        api.windows.return_value = {34:123}
        api.birth.return_value = 700
        with patch.object(sys, "platform", "win32"), patch.dict(sys.modules, windows_api=api):
            self.assertTrue(native.focus("win32:34:123:600"))
            api.activate.assert_not_called()
            self.assertFalse(native.focus("win32:34:123:700"))
            api.activate.assert_called_once_with(34,123)
