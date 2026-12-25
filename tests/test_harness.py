import json
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

from harness import probe


class ProbeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.workspace = self.root / "storages/workspace.json"
        self.cache = self.workspace.parent / "session_projcache/sessions"
        self.cache.mkdir(parents=True)
        self.ids = [str(UUID(int=n)) for n in range(1, 6)]

    def index(self, ids, archived=()):
        group = {"sessionIds": ids}
        self.workspace.write_text(json.dumps({"tables": {"workspaces": {"a": group, "b": group}},
                                              "global": {"archivedSessionIds": archived}}))

    def session(self, n, start=None, opened=False, questions=False, blank=False):
        payload = {"sessionListMetadata": {"blank": blank}, "turnBoundary": {"openTurnStartSeq": start},
                   "approvalState": {"turnOpen": opened}, "message": "hidden",
                   "userQuestions": {"questions": {"active": ["hidden"] if questions else []}}}
        rows = {k: {"val": v} for k, v in payload.items()}
        (self.cache / (self.ids[n] + ".json")).write_text(json.dumps({"record": {"rows": rows}}))

    def test_counts_only_unique_unarchived(self):
        self.ids[0] = "session-" + self.ids[0]
        self.index(self.ids, self.ids[-2:])
        self.session(0, 0, True, True)
        self.session(1)
        self.session(2, blank=True)
        self.assertEqual(probe(self.root), dict(status="ok", unarchived=3, blank=1,
                                               open=1, closed=1, with_questions=1, unknown=0))

    def test_unreadable_and_inconsistent_are_unknown(self):
        self.index(self.ids)
        self.session(0, 4, False)
        self.session(1, None, True)
        (self.cache / (self.ids[2] + ".json")).write_text("{")
        self.assertEqual(probe(self.root), dict(status="partial", unarchived=5, blank=0,
                                               open=0, closed=0, with_questions=0, unknown=5))

    def test_missing_bad_schema_and_invalid_paths(self):
        self.assertEqual(probe(self.root), {"status": "missing"})
        self.workspace.write_text("{}")
        self.assertEqual(probe(self.root), {"status": "unavailable"})
        self.index(["../../outside"])
        self.assertEqual(probe(self.root), {"status": "unavailable"})


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        import time
        import uuid
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.directory = self.root / ".agent-dock/harness"
        self.directory.mkdir(parents=True)
        self.now = int(time.time())
        self.item = dict(id=str(uuid.uuid4()), turn=str(uuid.uuid4()), phase="approval",
                         stamp=self.now*1000, notice=str(uuid.uuid4()))
        self.live = dict(host=str(uuid.uuid4()), at=self.now*1000, rows=[self.item])
        self.write("enabled", {})
        self.write("live", self.live)

    def write(self, name, data):
        (self.directory / (name+".json")).write_text(json.dumps(data))

    def test_heartbeat_and_filter(self):
        from harness import rows
        from providers import collect
        data, _ = collect(self.directory.parent, self.now, self.root / "missing")
        self.assertEqual([(row["app"], row["phase"]) for row in data], [("dsh", "approval")])
        self.assertEqual(rows(self.directory, self.now + 11), [])
        self.item["id"] = "../bad"
        self.write("live", self.live)
        self.assertEqual(rows(self.directory, self.now), [])

    def test_names_are_display_only(self):
        from harness import rows
        before, = rows(self.directory, self.now)
        self.assertEqual((before["title"], before["project"]), ("未命名会话", "未分组"))
        self.item.update(title="  测试\n标题  ", project="编辑器")
        self.write("live", self.live)
        after, = rows(self.directory, self.now)
        self.assertEqual((after["title"], after["project"]), ("测试 标题", "编辑器"))
        self.assertEqual(before, dict(after, title="未命名会话", project="未分组"))
        self.item.update(title=self.item["id"], project=33)
        self.write("live", self.live)
        self.assertEqual(rows(self.directory, self.now), [before])

    def test_focus(self):
        import harness
        from unittest.mock import patch
        r, = harness.rows(self.directory, self.now)
        def respond(_):
            request = json.loads((self.directory / "request.json").read_text())
            self.write("reply", dict(host=request["instance"], id=request["id"], nonce=request["nonce"]))
        with patch("time.sleep", respond):
            self.assertEqual(harness.focus(self.directory, r["id"], "changed", r["target"], self.fail), "stale")
            self.assertEqual(harness.focus(self.directory, r["id"], r["turn"], r["target"], lambda: None), "focused")

    def test_managed_install_and_removal(self):
        import manager
        from unittest.mock import patch
        profile = self.root / ".dsh/profiles/desktop"
        profile.mkdir(parents=True)
        (profile / "package.json").write_text("{}")
        config = profile / "cordis.patch.yml"
        base = b"# user patch\n- id: sample\n  disabled: true\n"
        config.write_bytes(base)
        (self.directory / "enabled.json").unlink()
        with patch.object(manager, "ROOT", self.root):
            manager.change(["dsh"], "enable")
            manager.change(["dsh"], "enable")
            self.assertEqual(config.read_bytes().count(b"- insert:"), 1)
            self.assertEqual(manager.status("dsh")["state"], "on")
            plugin = profile / "node_modules/dsh-agent-dock/index.js"
            original = plugin.read_bytes()
            plugin.write_bytes(b"user edit")
            with self.assertRaises(ValueError):
                manager.change(["dsh"], "disable")
            self.assertEqual(plugin.read_bytes(), b"user edit")
            plugin.write_bytes(original)
            manager.change(["dsh"], "disable")
            self.assertFalse(plugin.exists())
            self.assertEqual(config.read_bytes(), base)
