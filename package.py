"""Produce Windows and Ubuntu archives without executing the target interpreter."""
import argparse
import hashlib
import json
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"
VERSION = (HERE / "VERSION").read_text().strip()
TARGETS = {"windows": "windows-x86_64-none", "ubuntu": "linux-x86_64-gnu"}
PYTHON = "3.13.18"


def stage(target, runtimes, folder):
    windows = target == "windows"
    runtime = runtimes / ("cpython-" + PYTHON + "-" + TARGETS[target])
    files = ("python.exe", "pythonw.exe", "DLLs/_tkinter.pyd", "tcl/tk8.6/tk.tcl") if windows else (
        "bin/python3.13", "lib/libpython3.13.so.1.0", "lib/tk9.0/tk.tcl")
    for f in files:
        if not (runtime / f).is_file():
            raise FileNotFoundError(runtime / f)
    folder.mkdir()
    for f in ("README.md", "CHANGELOG.md", "VERSION", "monitor.py", "providers.py", "integrations.py",
              "harness_install.py", "palette.py", "harness.py", "portable.py", "desktop.py", "opencode.js", "LICENSE", "configure.py", "manager.py",
              "native_windows.py", "windows_api.py", "portable_settings.py", "installer.py"):
        shutil.copy2(HERE / f, folder)
    shutil.copytree(HERE / "dsh-plugin", folder / "dsh-plugin")
    shutil.copytree(HERE / "docs", folder / "docs")
    def ignore(path, entries):
        excluded = {"__pycache__", "site-packages", "include", "libs", "Scripts", "share", "pkgconfig"}
        if Path(path) == runtime:
            excluded.add("python")
        if Path(path) == runtime / "bin":
            return set(entries) - {"python3.13"}
        return excluded
    shutil.copytree(runtime, folder / "runtime", symlinks=True, ignore=ignore)
    if not windows:
        # uv rewrites the standalone interpreter's build prefix on installation.
        # Resolve it on the user's machine, without changing the source runtime.
        for data in (folder / "runtime/lib/python3.13").glob("_sysconfigdata*.py"):
            text = data.read_text()
            prefix = str(runtime.resolve())
            if prefix in text:
                text = text.replace(prefix, "@AGENTDOCK_PREFIX@")
                text += """
import sys as _sys
build_time_vars = {key: (value.replace("@AGENTDOCK_PREFIX@", _sys.base_prefix)
                         if isinstance(value, str) else value)
                   for key, value in build_time_vars.items()}
"""
                compile(text, str(data), "exec")
                data.write_text(text)
    actions = {"AgentDock":"--ui", "enable":"enable claude opencode codex",
               "disable":"--manage uninstall all", "check":"--manage status",
               "install":"install", "uninstall":"uninstall"}
    for name, args in actions.items():
        if windows:
            script = folder / (name + ".cmd")
            exe = 'start "" "%~dp0runtime\\pythonw.exe"' if name == "AgentDock" else '"%~dp0runtime\\python.exe"'
            body = '@echo off\r\nsetlocal\r\n' + exe + ' -IB "%~dp0monitor.py" ' + args + '\r\n'
            if name != "AgentDock":
                body += "set result=%errorlevel%\r\nif not defined CI pause\r\nexit /b %result%\r\n"
        else:
            script = folder / (name + ".sh")
            body = '#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\nexec ./runtime/bin/python3.13 -IB monitor.py ' + args + '\n'
        if name in ("install","uninstall"):
            body = body.replace("monitor.py","installer.py")
        script.write_bytes(body.encode())
        script.chmod(0o755)
    (folder / "payload.json").write_text(json.dumps(sorted(f.name for f in folder.iterdir())))


def package(target, runtimes):
    name = "AgentDock-" + VERSION + "-" + target + "-x64"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / name
        stage(target, runtimes, folder)
        if target == "windows":
            dest = DIST / (name + ".zip")
            with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
                for file in sorted(folder.rglob("*")):
                    if file.is_file():
                        z.write(file, file.relative_to(tmp))
            with zipfile.ZipFile(dest) as z:
                if z.testzip():
                    raise RuntimeError("Invalid zip")
        else:
            dest = DIST / (name + ".tar.gz")
            def clean(info):
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                return info
            with tarfile.open(dest, "w:gz") as tar:
                tar.add(folder, arcname=name, filter=clean)
        print(dest.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runtime", type=Path)
    parser.add_argument("targets", nargs="*", default=list(TARGETS))
    options = parser.parse_args()
    DIST.mkdir(exist_ok=True)
    for target in options.targets:
        if target not in TARGETS:
            parser.error("expected ubuntu or windows")
        package(target, options.runtime)
    with (DIST / "SHA256SUMS").open("w") as out:
        for path in sorted(DIST.glob("AgentDock-" + VERSION + "-*")):
            if path.is_file():
                print(hashlib.sha256(path.read_bytes()).hexdigest(), " " + path.name, file=out)
