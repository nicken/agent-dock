"""Install the extracted portable runtime per user. Never delete a user directory."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

SOURCE = Path(__file__).resolve().parent
WIN = os.name == "nt"
BASE = Path(os.environ["LOCALAPPDATA"]) / "Programs" if WIN else Path.home() / ".local/opt"
DEST = BASE / "AgentDock"
MARK = ".agentdock-installed"
ID = "app.agentdock.desktop"
PYTHON = "runtime/python.exe" if WIN else "runtime/bin/python3.13"


def owned():
    return (not DEST.is_symlink() and (DEST / MARK).is_file() and
            (DEST / MARK).read_text() == ID and (DEST / PYTHON).is_file())


def preserve():
    if not owned():
        raise ValueError("目录不属于本安装器，操作已停止")
    backup = Path(tempfile.mkdtemp(prefix="AgentDock-previous-", dir=BASE)) / "AgentDock"
    DEST.rename(backup)
    print("Retained:", backup)
    return backup


def install():
    if SOURCE == DEST or DEST in SOURCE.parents or SOURCE in DEST.parents:
        raise ValueError("请在应用目录外解压安装包并运行")
    if DEST.is_symlink() or DEST.exists() and not owned():
        raise ValueError("现有目录未由安装器管理，已保留")
    BASE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BASE) as work:
        staging = Path(work) / "AgentDock"
        staging.mkdir()
        for name in json.loads((SOURCE / "payload.json").read_bytes()) + ["payload.json"]:
            if Path(name).name != name or name in ("", ".", ".."):
                raise ValueError("安装清单无效")
            src = SOURCE / name
            if src.is_dir():
                shutil.copytree(src, staging / name, symlinks=True)
            else:
                shutil.copy2(src, staging / name)
        (staging / MARK).write_text(ID)
        command = [str(staging/PYTHON), "-IB", str(staging/"monitor.py"), "--manage", "status"]
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        previous = preserve() if DEST.exists() else None
        try:
            staging.rename(DEST)
        except OSError:
            if previous:
                previous.rename(DEST)
            raise
    print("Installed:", DEST / ("AgentDock.cmd" if WIN else "AgentDock.sh"))


def uninstall():
    if not DEST.exists():
        print("Not installed")
        return
    if SOURCE == DEST or not owned():
        raise ValueError("请退出浮窗后，在外部解压目录运行卸载器")
    if input("Type UNINSTALL to detach integrations and move the app to rollback storage: ") != "UNINSTALL":
        return
    args = [str(DEST/PYTHON), "-IB", str(DEST/"monitor.py"), "--manage", "uninstall", "all"]
    subprocess.run(args, check=True)
    preserve()
    print("Uninstalled. Local state retained.")


if __name__ == "__main__":
    if sys.argv[1:] == ["install"]:
        install()
    elif sys.argv[1:] == ["uninstall"]:
        uninstall()
    else:
        sys.exit("install | uninstall")
