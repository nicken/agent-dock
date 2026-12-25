"""Small local event projections. No conversation text or approval decisions."""
import contextlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path

HOME = Path.home()
STORE = HOME / ".agent-dock"
OP_DB = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local/share")) / "opencode/opencode.db"
RECENT = 900
ENDED = {"completed", "interrupted", "failed"}
WAIT = {"approval", "input"}
NAMES = {"dsh": "DeepSeek Harness", "opencode": "OpenCode", "claude": "Claude Code", "codex": "Codex"}
EVENTS = {"UserPromptSubmit": "running", "PermissionRequest": "approval",
          "PostToolUse": "running", "PostToolUseFailure": "running",
          "Stop": "completed", "StopFailure": "failed", "Interrupt": "interrupted",
          "SessionEnd": "closed"}


def project_name(path):
    return re.split(r"[\\/]", (path or "").rstrip("/\\"))[-1][:72] or "本地"


def terminal():
    if sys.platform != "darwin":
        from native_windows import capture
        return capture()
    try:
        tty = subprocess.check_output(["/bin/ps", "-p", str(os.getpid()), "-o", "tty="],
                                      timeout=0.3, stderr=subprocess.DEVNULL).decode().strip()
        return "/dev/" + tty if re.fullmatch("ttys[0-9]+", tty) else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def record(app, event, root=STORE, now=None):
    sid = event.get("session_id")
    if app not in ("claude", "codex") or not isinstance(sid, str) or not re.fullmatch(r"[\w-]{1,128}", sid):
        return
    if event.get("agent_id") or event.get("agent_type") == "subagent":
        return
    name = event.get("hook_event_name")
    phase = EVENTS.get(name)
    if name == "Notification":
        phase = {"permission_prompt": "approval", "elicitation_dialog": "input",
                 "elicitation_url_dialog": "input", "elicitation_complete": "running",
                 "elicitation_response": "running"}.get(event.get("notification_type"))
    if event.get("tool_name") == "AskUserQuestion" and name in ("PreToolUse", "PermissionRequest"):
        phase = "input"
    if not phase:
        return
    stamp = int(time.time()) if now is None else now
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = terminal()
    with contextlib.closing(sqlite3.connect(root / "events.db", timeout=0.6)) as db, db:
        db.execute("begin immediate")
        db.execute("""create table if not exists events
          (app text, sid text, turn text, phase text, stamp integer, project text,
           target text, notice text, primary key(app,sid))""")
        db.execute("delete from events where stamp<?", (stamp - 86400,))
        old = db.execute("select turn,phase,project,target,notice from events where app=? and sid=?",
                         (app, sid)).fetchone()
        if phase == "closed":
            db.execute("delete from events where app=? and sid=? and phase not in ('completed','failed','interrupted')",
                       (app, sid))
            return
        if name != "UserPromptSubmit" and old and old[1] in ENDED:
            return
        if not old and (phase in ENDED or name.startswith("Post") or phase == "running" and name != "UserPromptSubmit"):
            return
        new = name == "UserPromptSubmit" or not old
        turn = uuid.uuid4().hex if new else old[0]
        notice = ""
        if phase in WAIT:
            if name == "Notification" and old and old[1] in WAIT:
                return
            notice = uuid.uuid4().hex
        db.execute("insert or replace into events values(?,?,?,?,?,?,?,?)",
                   (app, sid, turn, phase, stamp, project_name(event.get("cwd")),
                    target or ("" if new else old[3]), notice))


def row(app, sid, turn, phase, stamp, project, target="", notice=""):
    key = app + ":" + sid
    return dict(id=key, turn=key + ":" + str(turn), app=app, phase=phase, stamp=int(stamp),
                title=project + " · " + sid[-8:], project=project, pid=0, target=target,
                notice=notice, exact=phase != "uncertain")


def read_db(path):
    return contextlib.closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.2))


def hooked(root, now):
    path = root / "events.db"
    if not path.is_file():
        return []
    result = []
    with read_db(path) as db:
        for app, sid, turn, phase, stamp, project, target, notice in db.execute(
                "select app,sid,turn,phase,stamp,project,target,notice from events where stamp>=?", (now-86400,)):
            if phase in ENDED and now - stamp > RECENT:
                continue
            if phase not in ENDED and now - stamp > 3600:
                phase = "uncertain"
            result.append(row(app, sid, turn, phase, stamp, project, target, notice))
    return result


def opencode(root, now, path):
    if not path.is_file():
        return []
    result = []
    with read_db(path) as db:
        for sid, folder, busy, idle, outcome in db.execute("""
            select id,directory,time_busy,time_idle,idle_outcome from session_v2
            where parent_id is null and time_archived is null and time_suspended is null
            and time_busy is not null and (time_idle is null or time_busy>time_idle or time_idle>=?)
            """, ((now-RECENT)*1000,)):
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", sid):
                continue
            notice = ""
            if idle and idle >= busy:
                phase = {"succeeded":"completed","failed":"failed","error":"failed"}.get(outcome,"interrupted")
                stamp = idle
            else:
                if busy < (now - 86400) * 1000:
                    continue
                stamp = busy
                phase = "uncertain" if busy < (now - 3600)*1000 else "running"
                requests = []
                for file in (root / "wait").glob(sid + ".*"):
                    parts = file.name.split(".")
                    if len(parts) == 3 and parts[1] in WAIT:
                        try:
                            if file.stat().st_mtime * 1000 >= busy:
                                requests.append((parts[1], parts[2]))
                        except OSError:
                            continue
                if requests:
                    phase = min(requests)[0]
                    notice = ",".join(sorted(k for _, k in requests))
            result.append(row("opencode", sid, busy, phase, stamp//1000, project_name(folder), notice=notice))
    return result


def collect(root=STORE, now=None, path=OP_DB):
    stamp = int(time.time()) if now is None else now
    rows, warnings = [], []
    for label, fn, args in [("Hooks", hooked, (root, stamp)), ("OpenCode", opencode, (root, stamp, path))]:
        try:
            rows.extend(fn(*args))
        except (sqlite3.Error, OSError, TypeError, ValueError):
            warnings.append(label + " 数据暂不可用")
    import harness
    rows.extend(harness.rows(root / "harness", stamp))
    return rows, warnings
