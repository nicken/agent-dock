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
