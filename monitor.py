"""Read-only local session inventory. Send small snapshots to the native panel."""
import datetime
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import desktop
import providers
import integrations

HOME = Path.home()
ROOT = Path(os.environ.get("CODEX_HOME", HOME / ".codex")).resolve()
CACHE = HOME / "Library/Caches/app.agentdock.desktop"
LEGACY_CACHE = HOME / "Library/Caches/local.nicken.CodexFloat"
UUID = r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"
RECENT = 900


def lsof(*args):
    p = subprocess.run(["/usr/sbin/lsof", "-nP", "-FpcRfn", *args],
                       capture_output=True, timeout=5)
    if p.returncode and (p.stderr or p.returncode != 1):
        raise RuntimeError("读取进程失败")
    return p.stdout.decode("utf-8", "replace")


def parse_processes(raw):
    procs = {}
    fd = ""
    for line in raw.splitlines():
        key, v = line[:1], line[1:]
        if key == "p":
            proc = procs[int(v)] = dict(parent=0, ids=[], cwd="", tty="", binary="", refs=[], command="")
            fd = ""
        elif key == "c":
            proc["command"] = v
        elif key == "R":
            proc["parent"] = int(v)
        elif key == "f":
            fd = v
        elif key == "n":
            if fd == "cwd":
                proc["cwd"] = v
            elif fd == "txt" and v.endswith("/codex"):
                proc["binary"] = v
            elif fd == "0" and re.fullmatch(r"/dev/tty[\w]+", v):
                proc["tty"] = v
            elif v.startswith(str(ROOT / "thread-writer-locks") + "/"):
                if re.fullmatch(UUID + r"\.lock", v.rsplit("/", 1)[1]):
                    proc["ids"].append(Path(v).stem)
            elif "/tui-thread-reference-capabilities/" in v:
                proc["refs"].append(Path(v).name)
    return procs


def bridge(pid, parent):
    for f in (file for folder in (CACHE, LEGACY_CACHE) for file in folder.glob("%d-%d-*.json" % (pid, parent))):
        try:
            host = int(f.stem.split("-")[2])
            if host > 1:
                return host, json.loads(f.read_bytes())
        except (ValueError, OSError):
            continue
    return parent, None


def window(host):
    if host <= 1:
        return ""
    files = lsof("-a", "-p", str(host))
    ids = set(re.findall(r"/Code/logs/[^/]+/window(\d+)/exthost/(?:exthost|openai.chatgpt/Codex)\.log$", files, re.M))
    return ids.pop() if len(ids) == 1 else ""


def open_tabs(state):
    """Only retain session IDs under their TUI workspace, never tab titles."""
    try:
        tabs = json.loads((state / "opencode/latest/tui/tabs.json").read_bytes())
        return {sid: folder for folder, group in tabs["cwd"].items()
                if isinstance(group, dict) and isinstance(group.get("tabs"), list)
                for tab in group["tabs"] if isinstance(tab, dict)
                for sid in [tab.get("sessionID")] if isinstance(sid, str)}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


def route_local(rows, procs, sessions, state):
    """Join each live owner to its host. A hook can have no controlling terminal."""
    matches = {}
    terminals = {}
    windows = {}
    for pid, proc in procs.items():
        cmd = proc["command"]
        if cmd in ("opencode", "opencode-cli") and proc["tty"] and proc["cwd"]:
            terminals.setdefault(proc["cwd"], []).append((pid, proc["tty"]))
        if cmd not in ("claude", "claude.exe"):
            continue
        try:
            meta = json.loads((sessions / (str(pid) + ".json")).read_bytes())
            if not isinstance(meta, dict) or meta.get("pid") != pid or meta.get("kind") != "interactive":
                continue
            sid = meta.get("sessionId")
            if not isinstance(sid, str) or not re.fullmatch(UUID, sid):
                continue
            target = proc["tty"]
            if meta.get("entrypoint") == "claude-vscode":
                parent = proc["parent"]
                if parent not in windows:
                    windows[parent] = window(parent)
                target = "vscode:" + windows[parent] if windows[parent] else ""
            if target:
                matches.setdefault("claude:" + sid, []).append((pid, target))
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
            continue
    if terminals:
        for sid, folder in open_tabs(state).items():
            matches["opencode:" + sid] = terminals.get(folder, [])
    for row in rows:
        if row["app"] in ("claude", "opencode"):
            routes = matches.get(row["id"], [])
            # Never depend on an old stored tty: its device number can be reused.
            row["pid"], row["target"] = routes[0] if len(routes) == 1 else (0, "")


def route_mac(rows):
    if not any(r["app"] in ("claude", "opencode") for r in rows):
        return
    try:
        raw = lsof("-a", "-c", "/^claude/", "-c", "/^opencode/", "-d", "0,cwd")
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        raw = ""
    route_local(rows, parse_processes(raw),
                Path(os.environ.get("CLAUDE_CONFIG_DIR", HOME / ".claude")) / "sessions",
                Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state")))


def integrated_targets(devices, endpoints):
    """Match known live TTYs to unique VS Code shells, independent of project names."""
    if not endpoints:
        return {}
    shells = ",".join(sorted({str(pid) for _, pid in endpoints}))
    live = parse_processes(lsof("-a", "-p", shells, "-d", "0"))
    windows, targets = {}, {}
    for host, pid in endpoints:
        tty = live.get(pid, {}).get("tty")
        if tty not in devices:
            continue
        if host not in windows:
            windows[host] = window(host)
        if windows[host]:
            target = f"integrated:{windows[host]}:{host}:{pid}:{tty[5:]}"
            targets.setdefault(tty, []).append(target)
    return {tty: entries[0] for tty, entries in targets.items() if len(entries) == 1}


def route_integrated(rows):
    candidates = [r for r in rows if r["app"] in ("claude", "terminal", "opencode")
                  and re.fullmatch(r"/dev/ttys[0-9]+", r["target"])]
    if not candidates:
        return
    try:
        endpoints = set()
        for path in (p for name in ("companion", "terminals") for p in (providers.STORE / name).glob("*-*.sock")):
            match = re.fullmatch(r"([1-9][0-9]{0,8})-([1-9][0-9]{0,8})\.sock", path.name)
            if match and not path.is_symlink() and path.is_socket():
                endpoints.add(tuple(map(int, match.groups())))
        targets = integrated_targets({r["target"] for r in candidates}, endpoints)
        for row in candidates:
            row["target"] = targets.get(row["target"], row["target"])
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return  # External terminal navigation remains available.


def focus_terminal(target):
    match = re.fullmatch(r"integrated:([1-9][0-9]{0,8}):([1-9][0-9]{0,8}):([1-9][0-9]{0,8}):(ttys[0-9]+)", target)
    if sys.platform != "darwin" or not match:
        return "stale"
    number, host, shell, device = match.groups()
    try:
        live = parse_processes(lsof("-a", "-p", shell, "-d", "0"))
        if live.get(int(shell), {}).get("tty") != "/dev/" + device or window(int(host)) != number:
            return "stale"
        endpoint = bridge_socket(providers.STORE, "terminals", f"{host}-{shell}.sock")
        return exchange(endpoint, device + "\n")
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return "failed"


def bridge_socket(root, legacy, name):
    preferred = root / "companion" / name
    return preferred if preferred.is_socket() else root / legacy / name


def request_focus(host, pid, sid, root=None):
    # Each window has a local extension host with a separate, user-private endpoint.
    endpoint = bridge_socket(root or providers.STORE, "code", f"{host}.sock")
    return exchange(endpoint, json.dumps(dict(pid=pid, host=host, session=sid)) + "\n")


def exchange(endpoint, data):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(5)
            client.connect(str(endpoint))
            client.sendall(data.encode())
            reply = client.makefile("rb").readline(64).decode("ascii").strip()
            if reply in {"focused", "inactive", "stale", "background", "tab-unconfirmed", "terminal-unconfirmed", "busy"}:
                return reply
    except (FileNotFoundError, ConnectionRefusedError):
        return "missing"
    except (socket.timeout, TimeoutError):
        return "timeout"
    except (OSError, UnicodeError):
        pass
    return "failed"


def focus_claude(pid, sid, number):
    if sys.platform != "darwin" or not re.fullmatch(UUID, sid) or pid < 2 or number < 1:
        return "stale"
    try:
        live = parse_processes(lsof("-a", "-p", str(pid), "-d", "0,cwd"))
        owner = live.get(pid)
        if not owner or owner["command"] not in ("claude", "claude.exe"):
            return "stale"
        host = owner["parent"]
        if host < 2 or window(host) != str(number):
            return "stale"
        return request_focus(host, pid, sid)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
        return "failed"


def db(name):
    handle = sqlite3.connect((ROOT / name).as_uri() + "?mode=ro", uri=True, timeout=0.3)
    handle.execute("pragma query_only=on")
    return handle


def terminal_for(proc, clients, tid, cwd):
    if proc["tty"]:
        return proc["tty"]
    for c in clients:
        if tid in c["refs"]:
            return c["tty"]
    matches = [c for c in clients if c["cwd"] == cwd]
    if len(matches) == 1:
        return matches[0]["tty"]
    return clients[0]["tty"] if len(clients) == 1 else ""


def phase(status, live, elapsed):
    if status in ("completed", "failed", "interrupted"):
        return status
    if live in ("approval", "input", "running"):
        return live
    return "uncertain" if elapsed >= 90 else "running"


def valid_user(source, kind):
    return kind in ("user", None, "") and source in ("vscode", "cli", "appServer", "app_server")


TURN_EVENTS = {
    "task_started": "inProgress", "task_complete": "completed",
    "turn_aborted": "interrupted", "task_failed": "failed",
}
TURN_TAGS = tuple(('"' + k + '"').encode() for k in TURN_EVENTS)


def reverse_events(stream):
    # Scan small blocks from the end, even for long sessions. Never deserialize
    # tool outputs, prompts or reasoning items. A partially written line is OK.
    pos = stream.seek(0, 2)
    # Read a small overlap for event prefixes crossing a block boundary.
    # Never hold a multi-megabyte tool output in the block accumulator.
    while pos:
        length = min(pos, 128 * 1024)
        pos -= length
        stream.seek(pos)
        block = stream.read(length + 256)
        offset = length
        while offset > 0:
            newline = block.rfind(b"\n", 0, offset)
            if newline < 0 and pos:
                break
            offset = newline
            head = block[newline+1:newline+257]
            if b'"event_msg"' not in head or not any(tag in head for tag in TURN_TAGS):
                continue
            try:
                stream.seek(pos + newline + 1)
                record = json.loads(stream.readline())
                payload = record["payload"]
                kind = payload["type"]
                if record["type"] != "event_msg" or kind not in TURN_EVENTS:
                    continue
                stamp = int(datetime.datetime.fromisoformat(
                    record["timestamp"].replace("Z", "+00:00")).timestamp())
                yield payload, stamp
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                continue


def rollout_turn(tid, filename):
    if not filename:
        return None
    try:
        path = Path(filename).resolve()
        if (ROOT / "sessions") not in path.parents or not path.name.endswith("-" + tid + ".jsonl"):
            return None
        with path.open("rb") as stream:
            terminal = None
            for payload, stamp in reverse_events(stream):
                status = TURN_EVENTS[payload["type"]]
                turn = payload.get("turn_id")
                start = payload.get("started_at")
                if not isinstance(start, int):
                    start = stamp if status == "inProgress" else None
                if status == "inProgress":
                    if not isinstance(turn, str) or not turn:
                        return None
                    state, end = terminal or (status, None)
                    return state, start, end, turn
                end = payload.get("completed_at")
                if not isinstance(end, int):
                    end = stamp
                if isinstance(turn, str) and turn:
                    return status, start or end, end, turn
                # Some interruption records only have a reason and timestamp.
                if not terminal:
                    terminal = (status, end)
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def snapshot():
    now = int(time.time())
    raw = lsof("-c", "/^codex$/", "-c", "/^ChatGPT$/")
    processes = parse_processes(raw)
    desktop_pid, launch, files = desktop.desktop_files(raw)
    clients = [p for p in processes.values() if p["tty"] and not p["ids"]]
    result = []
    windows = {}
    notices = desktop.pending(files, now)
    if desktop_pid:
        try:
            catalog = db("sqlite/codex.db")
            result.extend(desktop.conversations(catalog, desktop_pid, launch, now, RECENT, notices))
            catalog.close()
        except sqlite3.Error:
            pass
    if not any(p["ids"] for p in processes.values()):
        return result
    state = db("state_5.sqlite")
    history = db("thread_history_1.sqlite")
    columns = {c[1] for c in state.execute("pragma table_info(threads)")}
    extra = ",history_mode,rollout_path" if {"history_mode","rollout_path"} <= columns else ",null,null"
    for pid, proc in processes.items():
        if not proc["ids"]:
            continue
        host, states = bridge(pid, proc["parent"])
        for tid in set(proc["ids"]):
            meta = state.execute(f"""select source,thread_source,cwd,
                substr(coalesce(nullif(name,''),title),1,100),updated_at,originator{extra}
                from threads where id=? and archived=0""", (tid,)).fetchone()
            if not meta or not valid_user(*meta[:2]):
                continue
            _, _, cwd, name, updated, origin, mode, filename = meta
            turn = history.execute("""select status,started_at,completed_at,turn_id from thread_turns
                where thread_id=? order by rollout_ordinal desc limit 1""", (tid,)).fetchone()
            # A live VS Code writer may use a JSONL-only legacy thread, or
            # its SQLite projection may not have caught up with the first turn.
            if not turn or mode == "legacy" or (turn[2] and updated > turn[2]):
                event = rollout_turn(tid, filename)
                if event and (not turn or mode == "legacy" or
                              (event[1] or 0) >= (turn[1] or 0)):
                    turn = event
            if not turn:
                continue
            status, start, end, turn_id = turn
            if status != "inProgress" and now - (end or updated) > RECENT:
                continue
            binary = proc["binary"]
            target = ""
            if "/openai.chatgpt-" in binary or states is not None:
                app = "code"
                if host not in windows:
                    windows[host] = window(host)
                target = windows[host]
            elif "/ChatGPT.app/" in binary or "/Codex.app/" in binary:
                app = "desktop"
            elif proc["tty"] or "/app-server-daemon/" in binary or origin == "codex-tui":
                app = "terminal"
                target = terminal_for(proc, clients, tid, cwd)
                if "/app-server-daemon/" in binary and not clients:
                    continue
            else:
                continue
            live = (states or {}).get(tid)
            notice = ""
            if app == "desktop" and status == "inProgress":
                live, notice = desktop.desktop_wait(history, notices, tid, start or 0, turn_id)
            if app == "code" and states is not None:
                token = states.get("_events", {}).get(tid, "")
                notice = str(token)
            last = max(updated, start or 0)
            if status == "inProgress" and not live:
                item = history.execute("""select created_at_ms from thread_items where thread_id=?
                     and turn_id=? order by rollout_ordinal desc limit 1""", (tid, turn_id)).fetchone()
                last = max(last, (item[0] or 0) // 1000 if item else 0)
            result = [r for r in result if r["id"] != tid]
            result.append(dict(id=tid, turn=turn_id, notice=notice, title=" ".join((name or "").split()) or tid[:8],
                app=app, project=Path(cwd).name or "/", target=target, pid=pid,
                phase=phase(status, live, now-last), exact=live is not None,
                stamp=end or start or updated))
    state.close()
    history.close()
    return result


def released_completions(rows, watched, now):
    """Only confirm previously observed turns. Closing a process isn't success."""
    present = {row["id"] for row in rows}
    missing = [key for key in watched if key.partition("/")[0] not in present]
    if not missing:
        return {}
    history = db("thread_history_1.sqlite")
    done = {}
    state = None
    try:
        for key in missing:
            tid, _, turn = key.partition("/")
            result = history.execute("""select completed_at from thread_turns
                where thread_id=? and turn_id=? and status='completed'""", (tid, turn)).fetchone()
            if not result and (ROOT / "state_5.sqlite").is_file():
                try:
                    state = state or db("state_5.sqlite")
                    meta = state.execute("select rollout_path from threads where id=? and archived=0",
                                         (tid,)).fetchone()
                    event = rollout_turn(tid, meta[0]) if meta else None
                    if event and event[0] == "completed" and event[3] == turn:
                        result = (event[2],)
                except sqlite3.Error:
                    pass
            if result and result[0] and 0 <= now - result[0] <= 30:
                done[key] = result[0]
    finally:
        history.close()
        if state is not None:
            state.close()
    return done


def mac_report():
    try:
        rows = snapshot()
        watched = [arg[len("--finish="):] for arg in sys.argv if arg.startswith("--finish=")]
        released = released_completions(rows, watched, int(time.time()))
        return dict(rows=rows, error="", released=released)
    except (OSError, ValueError, sqlite3.Error, RuntimeError, subprocess.TimeoutExpired) as e:
        return dict(rows=[], error="无法读取会话 · " + type(e).__name__)


def report():
    rows, warnings = providers.collect()
    data = dict(rows=[], error="", released={})
    if sys.platform == "darwin":
        data = mac_report()
        route_mac(rows)
        if data["error"] and rows:
            warnings.append(data["error"])
            data["error"] = ""
    # macOS native rows know the host window. Do not duplicate an opt-in hook row.
    native = {r["id"] for r in data["rows"]}
    data["rows"].extend(r for r in rows if r["app"] != "codex" or r["id"][6:] not in native)
    if sys.platform == "darwin":
        route_integrated(data["rows"])
    data["warnings"] = warnings
    return data


if __name__ == "__main__":
    if getattr(sys, "frozen", False) and Path(sys.executable).name == "codex-bridge":
        import codex_bridge
        sys.exit(codex_bridge.main())
    if sys.argv[1:] == ["--probe-dsh"]:
        import harness
        print(json.dumps(harness.probe(HOME / ".dsh")))
        sys.exit(0)
    if sys.argv[1:2] == ["--manage"]:
        import manager
        sys.exit(manager.cli(sys.argv[2:]))
    if sys.argv[1:2] == ["--focus-dsh"]:
        import harness
        print(harness.focus(providers.STORE / "harness", *sys.argv[2:]) if len(sys.argv) == 5 else "stale")
        sys.exit(0)
    if sys.argv[1:2] == ["--focus-terminal"]:
        print(focus_terminal(sys.argv[2]) if len(sys.argv) == 3 else "stale")
        sys.exit(0)
    if sys.argv[1:2] == ["--focus-claude"]:
        try:
            print(focus_claude(int(sys.argv[2]), sys.argv[3], int(sys.argv[4])))
        except (ValueError, IndexError):
            print("stale")
        sys.exit(0)
    if sys.argv[1:2] == ["--agent-dock-hook"]:
        # Fail open and never print a decision, even if an event is malformed.
        try:
            providers.record(sys.argv[2], json.load(sys.stdin.buffer))
        except Exception:
            pass
        sys.exit(0)
    if sys.argv[1:2] in (["enable"], ["disable"]):
        if len(sys.argv) < 3:
            sys.exit("enable | disable  claude codex opencode")
        for name in sys.argv[2:]:
            try:
                changed = integrations.configure(name, sys.argv[1] == "enable")
                print(name, "已更新" if changed else "无需更改")
            except (OSError, ValueError) as error:
                sys.exit(name + " · " + str(error))
        sys.exit(0)
    if sys.argv[1:2] in (["--ui"], ["--ui-test"]):
        from portable import run
        run(sys.argv[1] == "--ui-test")
        sys.exit(0)

    while True:
        data = report()
        data["rows"] = [r for r in data["rows"] if r["phase"] != "idle" or "--watch=" + r["id"] in sys.argv]
        if "--check" in sys.argv:
            for row in data["rows"]:
                print(row["app"], row["target"], row["id"][:8], row["phase"], "live" if row["exact"] else "local")
            print(len(data["rows"]), "sessions", data["error"], *data["warnings"])
            sys.exit(bool(data["error"] or data["warnings"]))
        print(json.dumps(data, ensure_ascii=False), flush=True)
        if "--once" in sys.argv:
            break
        time.sleep(2)
