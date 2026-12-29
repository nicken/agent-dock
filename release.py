"""Validate the three CI artifacts and stage only public desktop downloads."""
import hashlib
from pathlib import Path
import re
import shutil
import sys


def packages(tag, version):
    if tag != "v" + version or not re.fullmatch(r"v\d+\.\d+\.\d+-beta\.\d+", tag):
        raise ValueError("Expected a beta tag matching VERSION")
    suffixes = {"macOS": "macOS-arm64.zip", "windows": "windows-x64.zip", "ubuntu": "ubuntu-x64.tar.gz"}
    return {system: f"AgentDock-{version}-{suffix}" for system, suffix in suffixes.items()}


def stage(tag, root, target, version):
    checks = []
    for system, name in packages(tag, version).items():
        folder = root / ("AgentDock-" + system)
        archive = folder / name
        manifest = folder / "SHA256SUMS"
        if folder.is_symlink() or archive.is_symlink() or manifest.is_symlink() or not archive.stat().st_size:
            raise ValueError("Invalid artifact " + system)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        line = f"{digest}  {name}"
        records = [s for s in manifest.read_text().splitlines() if s.endswith("  " + name)]
        if records != [line]:
            raise ValueError("Checksum mismatch " + system)
        checks.append((archive, line))
    target.mkdir()
    for archive, _ in checks:
        shutil.copyfile(archive, target / archive.name)
    (target / "SHA256SUMS").write_text("".join(line + "\n" for _, line in checks), encoding="ascii")


if __name__ == "__main__":
    stage(sys.argv[1], Path("artifacts"), Path("publish"), Path("VERSION").read_text().strip())
