import contextlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import providers
import integrations
from portable import Alerts, TabHover, tab_summary
from palette import MARK_WAIT, MARK_RUN, MARK_DONE, MARK_IDLE


class HoverTests(unittest.TestCase):
    def test_status_and_counter(self):
        def summary(*phases):
            return tab_summary([dict(phase=p) for p in phases])
        self.assertEqual(summary(), (MARK_IDLE, "0 进行中", ""))
        self.assertEqual(summary("failed", "interrupted"), (MARK_IDLE, "0 进行中", "2 已结束"))
        self.assertEqual(summary("completed"), (MARK_DONE, "0 进行中", "1 已完成"))
        self.assertEqual(summary("completed", "running"), (MARK_RUN, "1 进行中", "1 已完成"))
        self.assertEqual(summary("uncertain", "running"), (MARK_RUN, "1 进行中", "1 待确认"))
        self.assertEqual(summary("input", "approval", "running", "completed"),
                         (MARK_WAIT, "1 进行中", "2 待处理"))

    def test_count_tab_on_brief_hover(self):
        hover = TabHover()
        self.assertFalse(hover.update(.05, (1, 215), 0, 190, 1200))
        self.assertTrue(hover.update(.10, (1, 215), 0, 190, 1200))
        self.assertTrue(hover.update(.2, (100, 215), 0, 190, 1200))
        self.assertTrue(hover.update(.7, (100, 215), 0, 190, 1200))
        self.assertTrue(hover.update(.8, (400, 215), 0, 190, 1200))
        self.assertFalse(hover.update(1.2, (400, 215), 0, 190, 1200))

    def test_edge_marker(self):
        for x, edge in [(0, 0), (240, 0), (880, 1197), (1162, 1197)]:
            left, top, w, h = TabHover.marker_frame(x, 190, 1200)
            self.assertEqual((left, top, w, h), (edge, 205, 3, 48))
            hover = TabHover()
            for t in (0, .2):
                hover.update(t, (left+1, top+h//2), x, 190, 1200)
            self.assertTrue(hover.visible)

    def test_hover_both_sides(self):
        for anchor, edge in ((240, 0), (880, 1199)):
            hover = TabHover()
            def sample(t, x, y=200):
                return hover.update(t, (x, y), anchor, 190, 1200)
            self.assertFalse(sample(0, edge))
            self.assertFalse(sample(.1, edge, 500))
            self.assertFalse(sample(.25, edge))
            self.assertTrue(sample(.4, edge))
            self.assertTrue(sample(.8, (anchor + edge)//2))
            self.assertTrue(sample(.9, anchor))
            self.assertTrue(sample(1, 500))
            self.assertFalse(sample(1.4, 500))
            self.assertFalse(sample(2, anchor))
            self.assertTrue(sample(2.2, anchor))


class Providers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / ".agent-dock"
        self.db = self.home / "opencode.db"
        self.now = 20000

    def emit(self, name, app="claude", **extra):
        providers.record(app, dict(session_id="s1", cwd="C:\\work\\demo",
                         hook_event_name=name, prompt="never-store-this", **extra), self.root, self.now)

    def rows(self):
        rows, errors = providers.collect(self.root, self.now, self.db)
        self.assertEqual(errors, [])
        return rows

    def test_lifecycle_and_privacy(self):
        self.emit("UserPromptSubmit")
        first = self.rows()[0]
        self.assertEqual(first["project"], "demo")
        self.emit("PermissionRequest")
        wait = self.rows()[0]
        self.assertEqual(wait["phase"], "approval")
        self.emit("Notification", notification_type="permission_prompt")
        self.assertEqual(wait, self.rows()[0])
        self.emit("PostToolUse")
        self.assertEqual(self.rows()[0]["phase"], "running")
        self.emit("PreToolUse", tool_name="AskUserQuestion")
        self.assertEqual(self.rows()[0]["phase"], "input")
        self.emit("Stop")
        self.emit("SessionEnd")
        self.assertEqual(self.rows()[0]["phase"], "completed")
        self.assertEqual(self.rows()[0]["turn"], first["turn"])
        self.emit("UserPromptSubmit")
        self.assertNotEqual(self.rows()[0]["turn"], first["turn"])
        self.emit("StopFailure")
        self.assertEqual(self.rows()[0]["phase"], "failed")
        self.now += 901
        self.assertFalse(self.rows())
        self.assertNotIn(b"never-store-this", (self.root/"events.db").read_bytes())

    def test_namespace_and_end(self):
        self.emit("UserPromptSubmit", agent_id="worker")
        self.assertFalse(self.rows())
        self.emit("UserPromptSubmit", "codex")
        self.emit("UserPromptSubmit")
        self.assertEqual(len(self.rows()), 2)
        self.emit("SessionEnd")
        self.emit("Interrupt", "codex")
        self.assertEqual([x["phase"] for x in self.rows()], ["interrupted"])

    def test_alerts(self):
        a = Alerts()
        self.emit("UserPromptSubmit")
        self.emit("Stop")
        self.assertFalse(a.update(self.rows(), self.now))
        self.emit("UserPromptSubmit")
        self.emit("PermissionRequest")
        self.assertTrue(a.update(self.rows(), self.now))
        self.assertFalse(a.update(self.rows(), self.now))
        self.emit("Stop")
        self.assertTrue(a.update(self.rows(), self.now))
        self.assertFalse(a.update(self.rows(), self.now))

    def test_opencode(self):
        busy = self.now * 1000
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.execute("""create table session_v2(id,directory,time_busy,time_idle,idle_outcome,
                       parent_id,time_archived,time_suspended)""")
            db.executemany("insert into session_v2 values(?,?,?,?,?,?,?,?)", [
                ("s1","/a",busy,None,None,None,None,None),
                ("s2","/b",busy,busy+1,"succeeded",None,None,None),
                ("s3","/c",busy,None,None,"s1",None,None),
                ("s4","/d",busy,None,None,None,1,None),
                ("s5","/e",busy-2000000,busy-1000000,"succeeded",None,None,None)])
        self.assertEqual([r["phase"] for r in self.rows()], ["running","completed"])
        folder = self.root / "wait"
        folder.mkdir(parents=True)
        (folder/"s1.input.q").touch()
        (folder/"s1.approval.r").touch()
        self.assertEqual(self.rows()[0]["phase"], "approval")
        (folder/"s1.approval.r").unlink()
        self.assertEqual(self.rows()[0]["phase"], "input")
        os.utime(folder/"s1.input.q", (1,1))
        self.assertEqual(self.rows()[0]["phase"], "running")

    def test_isolate_bad_schema(self):
        self.db.touch()
        self.emit("UserPromptSubmit")
        rows, warnings = providers.collect(self.root, self.now, self.db)
        self.assertEqual(len(rows),1)
        self.assertEqual(len(warnings),1)

    def test_integrations(self):
        for app, file in [("claude",".claude/settings.json"),("codex",".codex/hooks.json")]:
            path = self.home/file
            path.parent.mkdir()
            doc = {"other":"keep","hooks":{"Stop":[{"hooks":[{"type":"command","command":"other"}]}]}}
            path.write_text(json.dumps(doc))
            self.assertTrue(integrations.configure(app,True,self.home))
            self.assertFalse(integrations.configure(app,True,self.home))
            self.assertTrue(integrations.configure(app,False,self.home))
            self.assertEqual(json.loads(path.read_bytes()),doc)
        self.assertTrue(integrations.configure("opencode",True,self.home))
        self.assertFalse(integrations.configure("opencode",True,self.home))
        self.assertTrue(integrations.configure("opencode",False,self.home))

    def test_no_overwrite(self):
        for app, filename in [("claude",".claude/settings.json"),("opencode",".config/opencode/plugins/agent-dock.js")]:
            path = self.home / filename
            path.parent.mkdir(parents=True)
            path.write_text("other")
            with self.assertRaises(ValueError):
                integrations.configure(app,True,self.home)
            self.assertEqual(path.read_text(),"other")

    def test_installed_handler(self):
        integrations.configure("claude",True,self.home)
        hooks = json.loads((self.home/".claude/settings.json").read_bytes())["hooks"]
        env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home))
        for name, expected in [("UserPromptSubmit","running"),("PermissionRequest","approval"),("Stop","completed")]:
            handler = hooks[name][0]["hooks"][0]
            p = subprocess.run([handler["command"], *handler["args"]], env=env, check=True,
                               input=json.dumps(dict(session_id="s",hook_event_name=name)).encode(),capture_output=True)
            self.assertEqual((p.stdout,p.stderr),(b"",b""))
            self.assertEqual(self.rows()[0]["phase"], expected)

    def test_cli_silent(self):
        env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home))
        for body in [b"not-json", b'{"session_id":"s","hook_event_name":"UserPromptSubmit"}']:
            p = subprocess.run([sys.executable,"-IB","monitor.py","--agent-dock-hook","claude"],
                               env=env,input=body,capture_output=True,check=True)
            self.assertEqual((p.stdout,p.stderr),(b"",b""))
        self.assertEqual(len(self.rows()), 1)


if __name__ == "__main__":
    unittest.main()
