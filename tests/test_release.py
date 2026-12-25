import hashlib
from pathlib import Path
import tempfile
import unittest

from release import stage


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.target = self.root / "publish"
        self.version = "1.2.3-beta.4"
        for target, suffix in (("macOS", "macOS-arm64.zip"), ("windows", "windows-x64.zip"),
                               ("ubuntu", "ubuntu-x64.tar.gz")):
            folder = self.root / ("AgentDock-" + target)
            folder.mkdir()
            archive = folder / ("AgentDock-" + self.version + "-" + suffix)
            archive.write_bytes(b"demo")
            (folder / "private.txt").write_text("ignore")
            (folder / "SHA256SUMS").write_text(hashlib.sha256(b"demo").hexdigest() + "  " + archive.name + "\n")

    def test_exact_assets(self):
        stage("v" + self.version, self.root, self.target, self.version)
        self.assertEqual(len(list(self.target.iterdir())), 4)
        self.assertEqual(len((self.target / "SHA256SUMS").read_text().splitlines()), 3)
        self.assertFalse((self.target / "private.txt").exists())

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            stage("v1.2.3", self.root, self.target, self.version)
        (self.root / "AgentDock-ubuntu/SHA256SUMS").write_text("bad")
        with self.assertRaises(ValueError):
            stage("v" + self.version, self.root, self.target, self.version)
        self.assertFalse(self.target.exists())
