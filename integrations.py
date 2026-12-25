"""Install and remove only Agent Dock's own event listeners."""
import json
import os
import shlex
import sys
import tempfile
from pathlib import Path

CLAUDE = {"UserPromptSubmit": "", "PermissionRequest": "", "Stop": "", "StopFailure": "",
          "SessionEnd": "", "Interrupt": "", "PostToolUse": "", "PostToolUseFailure": "",
          "PreToolUse": "AskUserQuestion",
          "Notification": "permission_prompt|elicitation_dialog|elicitation_url_dialog|elicitation_complete|elicitation_response"}
CODEX = {k: "" for k in ("UserPromptSubmit", "PermissionRequest", "PostToolUse", "Stop", "Interrupt", "SessionEnd")}


def replace(path, before, after):
    if path.is_symlink():
        raise ValueError("配置是符号链接，未修改")
    if before == after:
        return False
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        if after is not None:
            f.write(after)
    tmp = Path(f.name)
    try:
        if path.is_symlink() or (path.read_bytes() if path.exists() else None) != before:
            raise ValueError("配置已变化，未修改")
        if after is None:
            path.unlink()
        else:
            if before is not None:
                tmp.chmod(path.stat().st_mode & 0o777)
            os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return True


def handler_for(app):
    exe = Path(sys.executable)
    if os.name == "nt" and exe.name.lower() == "pythonw.exe":
        exe = exe.with_name("python.exe")
    args = [str(exe)]
    if not getattr(sys, "frozen", False):
        args += ["-IB", str(Path(__file__).resolve().with_name("monitor.py"))]
    args += ["--agent-dock-hook", app]
    base = {"type":"command", "timeout":3}
    if app == "claude":
        return dict(base, command=args[0], args=args[1:], onFailure="continue")
    if os.name == "nt":
        if any(any(c in a for c in '"$%!`\n\r') for a in args):
            raise ValueError("请使用不含特殊 shell 字符的安装路径")
        cmd = " ".join('"' + a.replace("\\","/") + '"' for a in args)
    else:
        cmd = shlex.join(args)
    return dict(base, command=cmd)


def location(app, home=None):
    base = home or Path.home()
    if app == "opencode":
        config = Path(os.environ.get("XDG_CONFIG_HOME", base / ".config")) if not home else base / ".config"
        path = config / "opencode/plugins/agent-dock.js"
        return path
    if app not in ("claude", "codex"):
        raise ValueError("未知来源")
    if app == "claude":
        folder, filename = "CLAUDE_CONFIG_DIR", "settings.json"
    else:
        folder, filename = "CODEX_HOME", "hooks.json"
    default = base / ("." + app)
    path = (default if home else Path(os.environ.get(folder, default))) / filename
    return path


def plan(app, enable, home=None):
    path = location(app, home)
    if path.is_symlink():
        raise ValueError("配置是符号链接，未修改")
    prev = path.read_bytes() if path.exists() else None
    if app == "opencode":
        plugin = Path(__file__).with_name("opencode.js").read_bytes()
        if prev is not None and prev != plugin:
            if not enable:
                return path, prev, prev
            raise ValueError("同名插件内容不同，已保留")
        return path, prev, plugin if enable else None
    spec = CLAUDE if app == "claude" else CODEX
    doc = json.loads(prev) if prev is not None else {}
    if not isinstance(doc, dict) or not isinstance(doc.get("hooks", {}), dict):
        raise ValueError("配置格式不兼容")
    hooks = doc.setdefault("hooks", {})
    if any(not isinstance(entries, list) for entries in hooks.values()):
        raise ValueError("Hook 配置格式不可用")
    changed = False
    for event, matcher in spec.items():
        entries = hooks.get(event, [])
        if not isinstance(entries, list):
            raise ValueError("Hook 列表格式不兼容")
        handler = handler_for(app)
        entry = {"hooks":[handler]}
        if matcher:
            entry["matcher"] = matcher
        if any(e != entry and "--agent-dock-hook" in json.dumps(e) for e in entries) or entries.count(entry)>1:
            raise ValueError("存在其他安装路径或重复 Hook，已保留")
        if entry in entries:
            if not enable:
                entries.remove(entry)
                if not entries:
                    del hooks[event]
                changed = True
        elif enable:
            hooks[event] = entries + [entry]
            changed = True
    if not changed:
        return path, prev, prev
    if not hooks:
        del doc["hooks"]
    after = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode()
    return path, prev, after


def configure(app, enable, home=None):
    return replace(*plan(app, enable, home))
