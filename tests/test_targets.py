import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import monitor


class Routing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tabfile = self.root/"opencode/latest/tui/tabs.json"
        self.tabfile.parent.mkdir(parents=True)
        self.sid = "06914eae-d6c9-4ee0-94a9-d2aafb859d32"

    def claude(self, pid=101, entry="cli", sid=None):
        (self.root/f"{pid}.json").write_text(json.dumps(dict(
            pid=pid,sessionId=sid or self.sid,kind="interactive",entrypoint=entry)))

    def route(self, raw, app="claude"):
        row = dict(app=app, id=app+":"+(self.sid if app=="claude" else "ses_test"),
                   target="/dev/ttys999",pid=999)
        monitor.route_local([row], monitor.parse_processes(raw), self.root, self.root)
        return row["pid"],row["target"]

    def test_same_folder_different_clients(self):
        self.claude()
        self.tabfile.write_text(json.dumps({"cwd":{"/a/test":{"tabs":[{"sessionID":"ses_test"}]}}}))
        raw = ("p101\ncclaude.exe\nfcwd\nn/a/test\nf0\nn/dev/ttys000\n"
               "p202\ncopencode-cli\nfcwd\nn/a/test\nf0\nn/dev/ttys005\n"
               "p203\ncopencode-cli\nfcwd\nn/b/test\nf0\nn/dev/ttys006\n"
               "p204\ncopencode-cli\nfcwd\nn/a/test\nf0\nn/dev/null\n")
        self.assertEqual(self.route(raw), (101,"/dev/ttys000"))
        self.assertEqual(self.route(raw,"opencode"), (202,"/dev/ttys005"))
        self.assertEqual(self.route(raw+"p205\ncopencode-cli\nfcwd\nn/a/test\nf0\nn/dev/ttys007\n","opencode"), (0,""))

    def test_vscode(self):
        self.claude(entry="claude-vscode")
        raw = "p101\nR800\ncclaude\nf0\nn->socket\n"
        logs = "n/Code/logs/20261215/window3/exthost/exthost.log\n"
        with patch.object(monitor, "lsof",return_value=logs) as read:
            self.assertEqual(self.route(raw),(101,"vscode:3"))
            read.assert_called_once_with("-a","-p","800")
        with patch.object(monitor,"lsof",return_value=logs+logs.replace("window3","window4")):
            self.assertEqual(self.route(raw),(0,""))

    def test_ignore_reused_or_ambiguous_tty(self):
        raw = "p101\ncclaude\nf0\nn/dev/ttys007\n"
        self.claude(sid="another")
        self.assertEqual(self.route(raw),(0,""))
        self.claude()
        self.claude(102)
        self.assertEqual(self.route(raw+raw.replace("101","102").replace("007","008")),(0,""))
        self.assertEqual(self.route(""),(0,""))

    def test_missing_tab(self):
        raw="p202\ncopencode-cli\nfcwd\nn/test\nf0\nn/dev/ttys001\n"
        for body in ["{", "{}", '{"cwd":{"/test":{"tabs":[{"sessionID":"other"}]}}}']:
            self.tabfile.write_text(body)
            self.assertEqual(self.route(raw,"opencode"),(0,""))

    def test_direct_route_validates_parent_and_window(self):
        raw = "p101\nR800\ncclaude\nf0\nn->pipe\n"
        log = "n/Code/logs/test/window3/exthost/exthost.log\n"
        with patch.object(monitor.sys, "platform","darwin"), \
             patch.object(monitor,"lsof",side_effect=[raw,log,raw,log]), \
             patch.object(monitor,"request_focus",return_value="focused") as send:
            self.assertEqual(monitor.focus_claude(101,self.sid,1),"stale")
            self.assertEqual(monitor.focus_claude(101,self.sid+"!bad",3),"stale")
            send.assert_not_called()
            self.assertEqual(monitor.focus_claude(101,self.sid,3),"focused")
            send.assert_called_once_with(800,101,self.sid)

    @unittest.skipUnless(hasattr(monitor.socket,"AF_UNIX"),"Unix socket transport")
    def test_bridge_response(self):
        with patch.object(monitor.socket,"socket") as factory:
            client = factory.return_value.__enter__.return_value
            line = client.makefile.return_value.readline
            for reply, result in [(b"focused\n","focused"),(b"other","failed"),(b"","failed")]:
                line.return_value = reply
                self.assertEqual(monitor.request_focus(800,101,self.sid,self.root),result)
            self.assertEqual(json.loads(client.sendall.call_args[0][0]),
                             dict(host=800,pid=101,session=self.sid))
            client.connect.side_effect = FileNotFoundError
            self.assertEqual(monitor.request_focus(800,101,self.sid,self.root),"missing")
            client.connect.side_effect = monitor.socket.timeout
            self.assertEqual(monitor.request_focus(800,101,self.sid,self.root),"timeout")

    def test_integrated_terminals(self):
        raw = "p101\nf0\nn/dev/ttys002\np102\nf0\nn/dev/ttys003\n"
        devices = {"/dev/ttys002", "/dev/ttys003", "/dev/ttys004"}
        with patch.object(monitor, "lsof", return_value=raw), \
             patch.object(monitor, "window", return_value="2") as window:
            routes = monitor.integrated_targets(devices, [(800,101), (800,102), (800,103)])
            self.assertEqual(routes, {"/dev/ttys002":"integrated:2:800:101:ttys002",
                                      "/dev/ttys003":"integrated:2:800:102:ttys003"})
            window.assert_called_once_with(800)
            self.assertEqual(monitor.integrated_targets(devices, [(800,101), (801,101)]), {})

    def test_terminal_focus_revalidates_window_and_shell(self):
        raw = "p101\nf0\nn/dev/ttys002\n"
        with patch.object(monitor.sys, "platform", "darwin"), \
             patch.object(monitor, "lsof", return_value=raw), \
             patch.object(monitor, "window", return_value="2"), \
             patch.object(monitor, "exchange", return_value="focused") as send:
            for target in ["integrated:1:800:101:ttys002", "integrated:2:800:101:ttys003",
                           "integrated:2:800:102:ttys002", "integrated:2:800:101:ttys002\nbad"]:
                self.assertEqual(monitor.focus_terminal(target), "stale")
            send.assert_not_called()
            self.assertEqual(monitor.focus_terminal("integrated:2:800:101:ttys002"), "focused")
            send.assert_called_once_with(monitor.providers.STORE / "terminals/800-101.sock", "ttys002\n")

    @unittest.skipUnless(hasattr(monitor.socket, "AF_UNIX"), "Unix socket registration")
    def test_registered_terminal_preserves_owner_and_external_routes(self):
        folder = self.root / "terminals"
        folder.mkdir()
        path = folder / "800-101.sock"
        if len(bytes(path)) >= 104:
            self.skipTest("Temporary path too long for a Unix socket")
        rows = [dict(app=app, pid=200, target="/dev/ttys002") for app in ("claude", "opencode", "terminal")]
        rows += [dict(app="claude", pid=201, target="/dev/ttys003"),
                 dict(app="claude", pid=202, target="vscode:3"),
                 dict(app="opencode", pid=0, target="")]
        with monitor.socket.socket(monitor.socket.AF_UNIX) as sock, \
             patch.object(monitor.providers, "STORE", self.root), \
             patch.object(monitor, "lsof", return_value="p101\nf0\nn/dev/ttys002\n"), \
             patch.object(monitor, "window", return_value="2"):
            try:
                sock.bind(str(path))
            except PermissionError:
                # Sandbox may disallow bind. Keep the routing checks with a synthetic socket.
                path.touch()
                kind = patch.object(Path, "is_socket", lambda candidate: candidate == path)
                kind.start()
                self.addCleanup(kind.stop)
            (folder / "801-101.sock").touch()
            monitor.route_integrated(rows)
        self.assertEqual([(r["pid"], r["target"]) for r in rows],
                         [(200, "integrated:2:800:101:ttys002")] * 3 +
                         [(201, "/dev/ttys003"), (202, "vscode:3"), (0, "")])
