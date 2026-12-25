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
