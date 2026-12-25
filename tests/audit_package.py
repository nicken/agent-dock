"""Offline distribution checks. Scan unpacked content rather than compressed bytes."""
from pathlib import Path
import sys
import tarfile
import zipfile


def audit(archive, banned):
    def check(name, content):
        if any(item in Path(name).parts for item in (".git", ".DS_Store", ".env", "events.db", ".agent-dock")):
            raise ValueError("Unexpected file " + name)
        if any(needle in content or needle in name.encode() for needle in banned):
            raise ValueError("Build host path in " + name)

    if archive.suffix == ".gz":
        with tarfile.open(archive) as tf:
            for entry in tf:
                if entry.issym() and Path(entry.linkname).is_absolute():
                    raise ValueError("Absolute symlink " + entry.name)
                check(entry.name, tf.extractfile(entry).read() if entry.isfile() else entry.linkname.encode())
    else:
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                check(item.filename, z.read(item))
    print("Archive checks OK", archive.name)


if __name__ == "__main__":
    version = Path("VERSION").read_text().strip()
    packages = [p for p in Path("dist").glob("AgentDock-" + version + "-*") if p.suffix in (".zip", ".gz", ".vsix")]
    if not packages:
        sys.exit("No packages to check")
    patterns = {str(Path.cwd()).encode(), str(Path.home()).encode() + b"/"}
    patterns.update(v.encode() for v in sys.argv[1:])
    for package in packages:
        audit(package, patterns)
