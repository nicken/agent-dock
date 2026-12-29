import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import reuse


class ReuseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name) / "publish"
        self.repo = "example/agent-dock"
        self.sha = "a" * 40
        self.version = "1.2.3-beta.4"
        self.tag = "v" + self.version
        repo = {"id": 12, "full_name": self.repo}
        self.run = dict(id=21, head_sha=self.sha, head_branch="main", event="push",
                        repository=repo, head_repository=repo, path=".github/workflows/build.yml",
                        status="completed", conclusion="success")
        self.item = dict(id=456, name="verified-downloads", expired=False,
                         workflow_run=dict(id=21, head_sha=self.sha, head_branch="main",
                                           repository_id=12, head_repository_id=12))
        self.files = {name: name.encode() for name in reuse.packages(self.tag, self.version).values()}
        self.files["SHA256SUMS"] = "".join(
            f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in self.files.items()
        ).encode()
        self.pack()
        mock = patch("reuse.api")
        self.api = mock.start()
        self.addCleanup(mock.stop)
        quiet = patch("reuse.print")
        quiet.start()
        self.addCleanup(quiet.stop)

    def pack(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for name, content in self.files.items():
                archive.writestr(name, content)
        self.data = data.getvalue()
        self.item["digest"] = "sha256:" + hashlib.sha256(self.data).hexdigest()

    def lookup(self, *responses):
        self.api.side_effect = responses
        return reuse.reuse(self.repo, self.sha, self.tag, self.version, self.target)

    def runs(self, **changes):
        return json.dumps({"workflow_runs": [dict(self.run, **changes)]})

    def artifacts(self, **changes):
        return json.dumps({"artifacts": [dict(self.item, **changes)]})

    @patch("reuse.time.sleep")
    def test_wait_then_reuse_exact_run(self, sleep):
        self.assertTrue(self.lookup('{"workflow_runs": []}', self.runs(status="queued"), self.runs(status="in_progress"),
                                    self.runs(), self.artifacts(), self.data))
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [10, 30, 30])
        self.assertEqual({p.name: p.read_bytes() for p in self.target.iterdir()}, self.files)
        paths = [c.args[0] for c in self.api.call_args_list]
        self.assertIn(f"build.yml/runs?branch=main&event=push&head_sha={self.sha}", paths[0])
        self.assertIn("/runs/21/artifacts", paths[-2])
        self.assertEqual(paths[-1], "repos/example/agent-dock/actions/artifacts/456/zip")

    def test_never_download_from_another_source(self):
        for change in [dict(event="pull_request"), dict(event="workflow_dispatch"),
                       dict(head_branch="feature"), dict(head_sha="b"*40),
                       dict(path=".github/workflows/other.yml"),
                       dict(repository={"full_name": "elsewhere/project"}),
                       dict(head_repository={"full_name": "fork/project"}),
                       dict(conclusion="failure"), dict(conclusion="cancelled")]:
            with self.subTest(change=change):
                self.assertFalse(self.lookup(self.runs(**change)))
        self.assertFalse(self.target.exists())

    @patch("reuse.time.sleep")
    def test_no_main_run_after_retry(self, sleep):
        self.assertFalse(self.lookup('{"workflow_runs": []}', '{"workflow_runs": []}'))
        sleep.assert_called_once_with(10)

    def test_rebuild_missing_expired_or_deleted(self):
        for result in ['{"artifacts": []}', self.artifacts(expired=True), self.artifacts(name="other")]:
            self.assertFalse(self.lookup(self.runs(), result))
        error = subprocess.CalledProcessError(1, "gh")
        self.assertFalse(self.lookup(self.runs(), self.artifacts(), error, '{"artifacts": []}'))
        with self.assertRaises(subprocess.CalledProcessError):
            self.lookup(self.runs(), self.artifacts(), error, self.artifacts())

    def test_timeout_and_api_error_do_not_start_duplicate_builds(self):
        self.api.return_value = self.runs(status="in_progress")
        with self.assertRaises(TimeoutError):
            reuse.main_run(self.repo, self.sha, wait_seconds=0)
        with self.assertRaises(subprocess.CalledProcessError):
            self.lookup(subprocess.CalledProcessError(1, "gh"))

    def test_wrong_version_or_artifact_source_blocks_release(self):
        self.tag = "v1.2.3-beta.5"
        with self.assertRaises(ValueError):
            self.lookup()
        self.api.assert_not_called()
        self.tag = "v" + self.version
        for field, value in [("id", 22), ("head_sha", "b"*40), ("head_branch", "other"),
                             ("head_repository_id", 13), ("repository_id", 13)]:
            source = dict(self.item["workflow_run"], **{field: value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.lookup(self.runs(), self.artifacts(workflow_run=source))

    def test_digest_files_and_manifest_fail_closed(self):
        with self.assertRaises(ValueError):
            self.lookup(self.runs(), self.artifacts(digest="sha256:bad"), self.data)
        package = next(iter(self.files))
        for change in [{package: b"tampered"}, {"../extra.zip": b"extra"},
                       {"SHA256SUMS": self.files["SHA256SUMS"] * 2}, {"SHA256SUMS": b""}]:
            with patch.dict(self.files, change):
                self.pack()
                with self.assertRaises(ValueError):
                    self.lookup(self.runs(), self.artifacts(), self.data)
        del self.files[package]
        self.pack()
        with self.assertRaises(ValueError):
            self.lookup(self.runs(), self.artifacts(), self.data)
        self.assertFalse(self.target.exists())
