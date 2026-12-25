"""Exercise a built package against a clean disposable profile. No real agent invocation."""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

target = {"win32":"windows","linux":"ubuntu","darwin":"macOS"}[sys.platform]
cpu = platform.machine() if target == "macOS" else "x64"
suffix = "tar.gz" if target == "ubuntu" else "zip"
archive = next(Path("dist").glob(f"AgentDock-{Path('VERSION').read_text().strip()}-{target}-{cpu}.{suffix}"))
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    if target == "macOS":
        subprocess.run(["ditto","-xk",archive,root],check=True)
    else:
        shutil.unpack_archive(archive, root)
    folder = next(root.glob("AgentDock-*"))
    home = root / "test profile"
    home.mkdir()
    env = dict(os.environ, LOCALAPPDATA=str(home/"local"), HOME=str(home), USERPROFILE=str(home),
               XDG_DATA_HOME=str(home/"data"),XDG_CONFIG_HOME=str(home/".config"),
               CLAUDE_CONFIG_DIR=str(home/".claude"), CODEX_HOME=str(home/".codex"))
    if target == "macOS":
        import zipfile
        app = folder / "AgentDock.app"
        bundle = app / "Contents/Resources"
        with zipfile.ZipFile(bundle / "AgentDockCompanion.vsix") as extension:
            for js in ("extension.js","terminal.js","window.js"):
                assert extension.read("extension/" + js) == Path("companion", js).read_bytes()
            manifest = json.loads(extension.read("extension/package.json"))
            assert manifest == json.loads(Path("companion/package.json").read_bytes())
            assert manifest["version"] == (folder / "VERSION").read_text().strip()
        assert os.access(bundle / "core/codex-bridge", os.X_OK)
        subprocess.run(["bash",folder / "install.command", "--stage-only"], env=env, check=True)
        app = home / "Applications/AgentDock.app"
        registry = home / ".vscode/extensions/extensions.json"
        registry.parent.mkdir(parents=True)
        registry.write_text(json.dumps([{"identifier":{"id":"openai.chatgpt"},"version":"test"}]))
        subprocess.run(["codesign","--verify","--strict",app],check=True)
        cmd = [str(app/"Contents/Resources/core/agentdock-core")]
    else:
        exe = "python.exe" if target=="windows" else "bin/python3.13"
        installer = [str(folder/"runtime"/exe), "-IB", str(folder/"installer.py")]
        subprocess.run(installer+["install"],env=env,check=True)
        app = home / ("local/Programs/AgentDock" if target=="windows" else ".local/opt/AgentDock")
        cmd = [str(app/"runtime"/exe), "-IB", str(app/"monitor.py")]
        subprocess.run(cmd+["--ui-test"],env=env,check=True,timeout=20)
    assert json.loads(subprocess.check_output(cmd+["--probe-dsh"], env=env)) == {"status": "missing"}
    profile = home / ".dsh/profiles/desktop"
    profile.mkdir(parents=True)
    (profile / "package.json").write_text("{}")
    patch = profile / "cordis.patch.yml"
    original = b"- id: original\n  disabled: true\n"
    patch.write_bytes(original)
    sources = ["claude","opencode","codex","dsh"]
    def manage(*args):
        report = json.loads(subprocess.check_output(cmd+["--manage",*args], env=env))
        assert not report["error"], report
        return {item["key"]:item["state"] for item in report["items"]}
    for _ in range(2):
        states = manage("enable",*sources)
        assert all(states[k]=="on" for k in sources), states
    assert patch.read_bytes().count(b"dsh-agent-dock") == 1
    assert (profile / "node_modules/dsh-agent-dock/client.js").is_file()
    if target == "macOS":
        settings = home / "Library/Application Support/Code/User/settings.json"
        launcher = Path(json.loads(settings.read_bytes())["chatgpt.cliExecutable"])
        assert launcher == app / "Contents/Resources/core/codex-bridge", launcher
        import platform
        arch = "aarch64" if platform.machine()=="arm64" else "x86_64"
        fake = registry.parent / "openai.chatgpt-1/bin" / ("macos-"+arch) / "codex"
        fake.parent.mkdir(parents=True)
        fake.write_text("#!/bin/sh\necho isolated-codex\n")
        fake.chmod(0o755)
        assert subprocess.check_output([launcher,"--version"],env=env).strip()==b"isolated-codex"
    hooks = json.loads((home/".claude/settings.json").read_bytes())["hooks"]
    for event, phase in [("UserPromptSubmit","running"), ("PermissionRequest","approval"), ("Stop","completed")]:
        handler = hooks[event][0]["hooks"][0]
        result = subprocess.run([handler["command"], *handler["args"]],env=env,check=True,
            input=json.dumps(dict(session_id="demo",cwd="/tmp/sample",hook_event_name=event)).encode(),capture_output=True)
        assert not result.stdout and not result.stderr
        snapshot = json.loads(subprocess.check_output(cmd+["--once"],env=env))
        assert any(r["app"] == "claude" and r["phase"] == phase for r in snapshot["rows"])
    for _ in range(2):
        states = manage("uninstall", "all")
        assert all(states[k]=="off" for k in sources), states
    if target == "macOS":
        assert "chatgpt.cliExecutable" not in json.loads(settings.read_bytes())
        subprocess.run(["bash", folder/"uninstall.command"],env=env,input=b"UNINSTALL\n",check=True)
    else:
        subprocess.run(installer+["uninstall"],env=env,input=b"UNINSTALL\n",check=True)
    assert not app.exists()
    assert patch.read_bytes() == original
    assert not (profile / "node_modules/dsh-agent-dock/index.js").exists()
    assert not (home/".config/opencode/plugins/agent-dock.js").exists()
    assert json.loads((home/".claude/settings.json").read_bytes()) == {}
    print(target, "package OK")
