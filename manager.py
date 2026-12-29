"""Per-user integration manager. No mutation during status, no auto-enrollment."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

import configure
import integrations
import harness_install

MAC = sys.platform == "darwin"
ROOT = Path.home()
FROZEN = getattr(sys, "frozen", False)
RESOURCE = Path(sys.executable).parent.parent if FROZEN else Path(__file__).resolve().parent
VERSION = (RESOURCE / "VERSION").read_text().strip()
VSIX = RESOURCE / "AgentDockCompanion.vsix"
COMPANION = "agentdock.companion"
OLD = ("local-nicken.agent-dock-window", "local-nicken.agent-dock-terminal")
LABELS = {"claude": "Claude Code", "opencode": "OpenCode",
          "codex": "Codex · VS Code" if MAC else "Codex"}
if MAC:
    LABELS["companion"] = "VS Code Companion"
LABELS["dsh"] = "DeepSeek Harness"


def extensions():
    registry = ROOT / ".vscode/extensions/extensions.json"
    if not registry.exists():
        return {}
    entries = json.loads(registry.read_bytes())
    return {item["identifier"]["id"].lower(): item["version"] for item in entries}


def code_cli():
    for base in (Path("/Applications"), ROOT / "Applications"):
        path = base / "Visual Studio Code.app/Contents/Resources/app/bin/code"
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return shutil.which("code")


def invoke(*args):
    cli = code_cli()
    if not cli:
        raise ValueError("找不到 VS Code，请检查安装位置")
    result = subprocess.run([cli, *args], capture_output=True, timeout=60, cwd=str(ROOT))
    if result.returncode:
        raise ValueError("VS Code 操作失败，请检查扩展权限和默认配置文件")


def live_companion():
    count = 0
    for path in (ROOT / ".agent-dock/companion").glob("*.sock"):
        if not path.stem.isdigit() or path.is_symlink() or not path.is_socket():
            continue
        try:
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(.12)
                client.connect(str(path))
                count += 1
        except OSError:
            pass
    return count


def compatible_companion(version):
    # Panel-only upgrades retain the same Companion protocol and scripts.
    compatible = {"2.0.0-beta.8", "2.0.0-beta.9", "2.0.0-beta.10", "2.0.0-beta.11"}
    return version == VERSION or (VERSION in compatible and version in compatible)


def extension_change(enable):
    before = extensions()
    obsolete = [name for name in OLD if name in before]
    if enable and not compatible_companion(before.get(COMPANION)):
        if not VSIX.is_file():
            raise ValueError("缺少随包提供的 Companion")
        invoke("--install-extension", str(VSIX), "--force")
        if extensions().get(COMPANION) != VERSION:
            raise ValueError("未确认新版扩展，已保留旧扩展")
    if enable and obsolete and not live_companion():
        # Never remove the previous handler until the replacement is live.
        import time
        for _ in range(15):
            time.sleep(.3)
            if live_companion():
                break
        else:
            raise ValueError("新扩展尚未连接，已保留旧扩展。打开可信窗口后选择修复")
    for name in obsolete + ([] if enable or COMPANION not in before else [COMPANION]):
        invoke("--uninstall-extension", name)
        if name in extensions():
            raise ValueError("扩展尚未卸载，请检查 VS Code 默认配置")


def prepare(key, enable):
    if MAC and key == "codex":
        return configure.plan(configure.SETTINGS, enable)
    return integrations.plan(key, enable)


def status(key):
    def item(state, detail, active=False):
        return dict(key=key, label=LABELS[key], state=state, detail=detail, active=active)
    try:
        if key == "dsh":
            mark = ROOT / ".agent-dock/harness/enabled.json"
            if not mark.is_file():
                return item("off", "桌面会话、交互提醒和精确跳转")
            if any(before != after for _, before, after in harness_install.plans(ROOT, RESOURCE, True)):
                return item("repair", "请修复本地 Harness 插件", True)
            import harness
            online = harness.current(mark.parent) is not None
            return item("on", "已连接桌面客户端" if online else "已安装，等待 Harness 重启或连接", True)
        if key == "companion":
            installed = extensions()
            old = any(k in installed for k in OLD)
            current = installed.get(COMPANION)
            if not code_cli():
                return item("blocked", "未找到 VS Code 客户端", bool(current or old))
            if old or current and not compatible_companion(current):
                return item("repair", "需要迁移或更新扩展", True)
            if current:
                count = live_companion()
                return item("on", f"已连接 {count} 个窗口" if count else "已安装，等待可信窗口连接", True)
            return item("off", "Claude 编辑器与集成终端定位")
        _, before, after = prepare(key, True)
        _, _, removed = prepare(key, False)
        active = before != removed
        if before == after:
            if MAC and key == "codex":
                if "openai.chatgpt" not in extensions():
                    return item("on", "已配置，未检测到官方扩展", True)
                return item("on", "已配置内置启动器，新窗口生效", True)
            return item("on", "已配置本地插件" if key == "opencode" else "已配置状态 Hook", True)
        if active:
            return item("repair", "检测到旧版启动器或缺失的监听项", True)
        return item("off", {"codex": "精确审批与回复提醒", "opencode": "审批和表单事件",
                            "claude": "运行、审批及结束事件"}[key])
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return item("blocked", str(e) if type(e) == ValueError else "配置不可读或格式不兼容")


def change(keys, action):
    """Validate every file before writes. Roll back only bytes we still own."""
    if action not in ("enable", "repair", "disable", "uninstall"):
        raise ValueError("不支持的操作")
    if not keys or any(k not in LABELS for k in keys):
        raise ValueError("请选择有效组件")
    enable = action in ("enable", "repair")
    if action == "repair":
        keys = [k for k in keys if status(k)["state"] in ("on", "repair")]
    plans = [prepare(k, enable) for k in keys if k not in ("companion", "dsh")]
    if "dsh" in keys:
        plans.extend(harness_install.plans(ROOT, RESOURCE, enable))
    if MAC and "codex" in keys and enable and "openai.chatgpt" not in extensions():
        raise ValueError("请先安装官方 Codex 扩展")
    written = []
    try:
        for path, prev, new in plans:
            if integrations.replace(path, prev, new):
                written.append((path, prev, new))
        if "companion" in keys:
            extension_change(enable)
    except Exception as exc:
        missed = []
        for path, prev, new in reversed(written):
            try:
                integrations.replace(path, new, prev)
            except (OSError, ValueError):
                missed.append(path.name)
        if missed:
            raise ValueError("文件已被外部更改，请检查 " + ", ".join(missed)) from exc
        raise


def manage(args):
    result = {"version": VERSION, "error": "", "items": []}
    try:
        if args != ["status"]:
            if not args:
                raise ValueError("缺少操作")
            keys = list(LABELS) if args[1:] == ["all"] else list(dict.fromkeys(args[1:]))
            change(keys, args[0])
    except (ValueError, OSError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as e:
        result["error"] = str(e) if type(e) == ValueError else "操作失败，请检查配置格式、访问权限及客户端状态"
    result["items"] = [status(k) for k in LABELS]
    if sys.platform == "linux":
        ready = os.getenv("DISPLAY") and all(shutil.which(k) for k in ("wmctrl","xprop"))
        result["navigation"] = "可检测 X11 窗口" if ready else "X11 定位需要 DISPLAY、wmctrl 和 xprop"
    elif sys.platform == "win32":
        result["navigation"] = "Win32 窗口定位 · 无法区分多个窗口时保留原焦点"
    else:
        result["navigation"] = "macOS"
    return result


def cli(args):
    result = manage(args)
    print(json.dumps(result, ensure_ascii=False))
    return int(bool(result["error"]))
