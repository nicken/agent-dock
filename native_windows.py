"""Map a hook to a unique local GUI window. Never guess from a title or current focus."""
import os
import re
import subprocess
import sys
import time
from pathlib import Path


def choose(windows, ancestors, hint=0):
    """Only accept a verified owner. An explicit window ID must match it too."""
    for pid in ancestors:
        matches = [wid for wid, owner in windows.items() if owner == pid]
        if matches:
            if hint:
                return hint if hint in matches else 0
            return matches[0] if len(matches) == 1 else 0
    return 0


def linux_process(pid):
    base = Path("/proc") / str(pid)
    if base.stat().st_uid != os.getuid():
        return 0, 0
    stat = (base / "stat").read_text().rsplit(")", 1)[1].split()
    return int(stat[1]), int(stat[19])


def xcmd(*args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=.45).decode(errors="ignore")


def xwindows():
    windows = {}
    for line in xcmd("wmctrl", "-lp").splitlines():
        cols = line.split(None, 4)
        if len(cols) >= 4 and cols[2].isdigit() and int(cols[2]) > 1:
            windows[int(cols[0], 16)] = int(cols[2])
    return windows


def parents(pid, parent):
    seen = set()
    while pid > 1 and pid not in seen and len(seen) < 24:
        seen.add(pid)
        yield pid
        pid = parent(pid)


def identify(wid, owners, birth):
    pid = owners.get(wid, 0)
    if wid and pid > 1 and (stamp := birth(pid)):
        return f"{sys.platform}:{wid}:{pid}:{stamp}"
    return ""


def capture():
    try:
        if sys.platform == "win32":
            from windows_api import windows, console, tree, birth
            owners = windows()
            wid = console()
            if wid not in owners:
                procs = tree()
                chain = parents(os.getpid(), lambda p: procs.get(p, (0, ""))[0])
                apps = {"windowsterminal.exe","openconsole.exe","wezterm-gui.exe","alacritty.exe",
                        "code.exe","cursor.exe","mintty.exe","conhost.exe","conemu64.exe"}
                wid = choose(owners, (p for p in chain if procs.get(p, (0, ""))[1] in apps))
            return identify(wid, owners, birth)
        if sys.platform == "linux" and os.getenv("DISPLAY"):
            owners = xwindows()
            chain = parents(os.getppid(), lambda p: linux_process(p)[0])
            wid = choose(owners, chain, int(os.environ.get("WINDOWID") or "0", 0))
            return identify(wid, owners, lambda p: linux_process(p)[1])
    except (ValueError, IndexError, OSError, subprocess.SubprocessError):
        pass
    return ""


def focus(target):
    match = re.fullmatch(r"(linux|win32):([1-9]\d{0,19}):([1-9]\d{0,9}):([1-9]\d{0,19})", target)
    if not match or match[1] != sys.platform:
        return "无法唯一定位窗口，右键复制 ID"
    wid, pid, stamp = map(int, match.groups()[1:])
    try:
        if sys.platform == "win32":
            from windows_api import windows, birth, activate
            if windows().get(wid) != pid or birth(pid) != stamp:
                return "原窗口已关闭或变化"
            return "" if activate(wid, pid) else "系统未允许窗口置前"
        if xwindows().get(wid) != pid or linux_process(pid)[1] != stamp:
            return "原窗口已关闭或变化"
        xcmd("wmctrl", "-ia", hex(wid))
        for _ in range(8):
            active = xcmd("xprop", "-root", "_NET_ACTIVE_WINDOW").split()[-1]
            if int(active, 0) == wid and xwindows().get(wid) == pid:
                return ""
            time.sleep(.06)
        return "窗口管理器未确认焦点"
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return "无法确认窗口，请检查桌面环境"
