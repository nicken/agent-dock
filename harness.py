"""Opt-in DeepSeek Harness desktop diagnostics. Never infer alerts from cached turns."""
import json
from pathlib import Path
import re

SESSION = re.compile(r"(?:session-)?[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
LIMIT = 8 * 1024 * 1024


def _load(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError
    return json.loads(raw)


def _ids(values):
    if not isinstance(values, list) or not all(isinstance(v, str) and SESSION.fullmatch(v) for v in values):
        raise ValueError
    return set(values)


def _signals(path):
    rows = _load(path)["record"]["rows"]
    blank = rows["sessionListMetadata"]["val"]["blank"]
    if blank is True:
        return "blank", False
    start = rows["turnBoundary"]["val"]["openTurnStartSeq"]
    opened = rows["approvalState"]["val"]["turnOpen"]
    questions = rows["userQuestions"]["val"]["questions"]["active"]
    if blank is not False or not isinstance(questions, list):
        raise ValueError
    if start is None and opened is False:
        return "closed", bool(questions)
    if type(start) is int and start >= 0 and opened is True:
        return "open", bool(questions)
    raise ValueError


def probe(root: Path):
    base = root / "storages"
    workspace = base / "workspace.json"
    cache = base / "session_projcache" / "sessions"
    errors = (OSError, ValueError, KeyError, TypeError, RecursionError)
    try:
        if any(p.is_symlink() for p in (root, base, cache.parent, cache, workspace)):
            raise ValueError
        if not workspace.exists():
            return {"status": "missing"}
        data = _load(workspace)
        workspaces = data["tables"]["workspaces"]
        if not isinstance(workspaces, dict):
            raise ValueError
        ids = set()
        for item in workspaces.values():
            ids.update(_ids(item["sessionIds"]))
        ids.difference_update(_ids(data["global"]["archivedSessionIds"]))
    except errors:
        return {"status": "unavailable"}

    result = dict(status="ok", unarchived=len(ids), blank=0, open=0, closed=0, with_questions=0, unknown=0)
    for sid in ids:
        try:
            state, questions = _signals(cache / (sid + ".json"))
            result[state] += 1
            result["with_questions"] += int(questions)
        except errors:
            result["unknown"] += 1
            result["status"] = "partial"
    return result


def current(directory, now=None):
    import time
    try:
        if directory.is_symlink() or directory.parent.is_symlink() or not (directory/"enabled.json").is_file():
            return None
        data = _load(directory/"live.json")
        if (isinstance(data, dict) and isinstance(data.get("host"), str) and SESSION.fullmatch(data["host"])
                and isinstance(data.get("rows"), list) and type(data.get("at")) is int
                and -2 <= (time.time() if now is None else now) - data["at"]/1000 <= 10):
            return data
    except (OSError, ValueError, RecursionError, OverflowError):
        pass
    return None


def display_name(value, limit, fallback):
    if not isinstance(value, str):
        return fallback
    value = " ".join(value.split())
    if SESSION.fullmatch(value):
        return fallback
    return "".join(c for c in value[:limit] if c.isprintable()).strip() or fallback


def rows(directory, now):
    import providers
    live = current(directory, now)
    if not live:
        return []
    result = {}
    for item in live["rows"]:
        if not isinstance(item, dict):
            continue
        sid, turn, phase, notice, stamp = (item.get(k, "") for k in ("id", "turn", "phase", "notice", "stamp"))
        if not all(isinstance(x, str) for x in (sid, turn, phase, notice)):
            continue
        if not SESSION.fullmatch(sid) or not SESSION.fullmatch(turn) or type(stamp) is not int:
            continue
        if phase not in providers.ENDED | providers.WAIT | {"running"} or stamp > (now + 2)*1000:
            continue
        if phase in providers.ENDED and now - stamp//1000 > providers.RECENT:
            continue
        if notice and not SESSION.fullmatch(notice):
            continue
        project = display_name(item.get("project"), 80, "未分组")
        entry = providers.row("dsh", sid, turn, phase, stamp//1000, project, live["host"], notice)
        entry["title"] = display_name(item.get("title"), 160, "未命名会话")
        result[sid] = entry
    return list(result.values())


def activate():
    import os
    import subprocess
    import sys
    if sys.platform == "win32":
        os.startfile("dsh://open")
        return
    command = (["/usr/bin/open", "-b", "com.deepseek.dsh", "dsh://open"] if sys.platform == "darwin"
               else ["xdg-open", "dsh://open"])
    subprocess.run(command, check=True, timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def focus(directory, key, turn, target, foreground=activate):
    import integrations
    import subprocess
    import time
    import uuid
    if not any((r["id"], r["turn"], r["target"]) == (key, turn, target)
               for r in rows(directory, int(time.time()))):
        return "stale"
    sid = key.split(":", 1)[1]
    nonce = uuid.uuid4().hex
    request = directory / "request.json"
    try:
        foreground()
        before = request.read_bytes() if request.is_file() and not request.is_symlink() else None
        payload = dict(id=sid, turn=turn.split(":")[-1], instance=target, nonce=nonce,
                       until=int(time.time()*1000) + 5500)
        integrations.replace(request, before, json.dumps(payload).encode())
        deadline = time.monotonic() + 5.7
        while time.monotonic() < deadline:
            try:
                if _load(directory / "reply.json") == dict(id=sid, nonce=nonce, host=target):
                    return "focused"
            except (OSError, ValueError):
                pass
            time.sleep(.075)
        return "timeout"
    except (OSError, ValueError, subprocess.SubprocessError):
        return "unavailable"
