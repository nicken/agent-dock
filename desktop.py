"""ChatGPT desktop adapter. Read local catalog status and notification metadata only."""
import datetime
import re
from pathlib import Path

UUID = r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"
SHOW = re.compile(r"show notification conversationId=(" + UUID + r") kind=(permission|question) .*?requestId=([^\s]+)")
ANSWER = re.compile(r"Sending server response id=([^\s]+) method=")
LOG = re.compile(r"codex-desktop-(" + UUID + r")-(\d+)-t0-.*\.log")


def desktop_files(raw):
    """Match logs by the launch UUID of the currently running desktop application."""
    pid = 0
    for line in raw.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            pid = int(line[1:])
        if not line.startswith("n/") or "/Logs/com.openai.codex/" not in line:
            continue
        p = Path(line[1:])
        m = LOG.fullmatch(p.name)
        if m and int(m[2]) == pid:
            logs = [q for q in p.parent.glob("codex-desktop-" + m[1] + "-*-t0-*.log")
                    if q.is_file() and not q.is_symlink()]
            return pid, m[1], logs
    return 0, "", []


def events(files):
    for path in files:
        try:
            with path.open("rb") as f:
                # Only inspect recent events for this launch. Bound work for large logs.
                f.seek(max(0, path.stat().st_size - 524288))
                for line in f:
                    if b"show notification conversationId=" not in line and b"Sending server response id=" not in line:
                        continue
                    text = line[:800].decode("utf-8", "replace")
                    show = SHOW.search(text)
                    reply = ANSWER.search(text)
                    if not (show or reply):
                        continue
                    try:
                        stamp = int(datetime.datetime.fromisoformat(text[:23]+"+00:00").timestamp()*1000)
                    except ValueError:
                        continue
                    if show:
                        yield stamp, show[3], show[1], "approval" if show[2] == "permission" else "input"
                    else:
                        yield stamp, reply[1], "", ""
        except OSError:
            continue


def pending(files, now):
    requests = {}
    for stamp, rid, tid, phase in sorted(events(files)):
        if not tid:
            requests.pop(rid, None)
        elif rid not in ("undefined", "null"):
            requests[rid] = (stamp, tid, phase)
        elif phase == "input" and 0 <= now - stamp/1000 < 600:
            requests["question-"+tid] = (stamp, tid, phase)
    return sorted(requests.values(), reverse=True)


def desktop_wait(history, notices, tid, start, turn):
    for stamp, who, phase in notices:
        if tid != who or stamp < start*1000:
            continue
        if phase == "input" and history.execute("""select 1 from thread_items
                where thread_id=? and turn_id=? and item_type='userMessage'
                and created_at_ms>? limit 1""", (tid, turn, stamp)).fetchone():
            continue
        return phase, str(stamp)
    return None, ""


def conversations(catalog, pid, launch, now, recent, notices=()):
    # Catalog contains both ordinary chats and local Codex threads. Never use the
    # full history as an activity list. 3 = streaming, 6 = realtime busy, 4 = unread.
    active = {tid: stamp//1000 for tid, stamp in catalog.execute(
        "select thread_id,observed_at_ms from active_chat_turns where launch_id=?", (launch,))}
    alerts = {}
    for ms, who, kind in notices:
        if 0 <= now - ms / 1000 < 600:
            alerts.setdefault(who, (ms, kind))
    rows = {}
    for tid, title, status, updated in catalog.execute("""
        select thread_id,substr(display_title,1,100),chatgpt_async_status,source_updated_at
        from local_thread_catalog where source_kind='chatgpt' and missing_candidate=0
        and (source_updated_at >= ? or thread_id in
             (select thread_id from active_chat_turns where launch_id=?))
        order by source_updated_at""", (now-6*3600, launch)):
        if not re.fullmatch(UUID, tid):
            continue
        when = int(updated)
        notice = ""
        if tid in alerts and alerts[tid][0] >= updated * 1000:
            ms, phase = alerts[tid]
            notice = str(ms)
        elif tid in active or status in (3, 6):
            phase = "running"
        elif status == 4 and now-when <= recent:
            phase = "completed"
        else:
            # Absence of a streaming flag alone does not imply a new completion.
            phase = "idle"
        rows[tid] = dict(id=tid, turn="chat-%s-%s" % (tid, when),
            app="chat", title=" ".join((title or "").split()) or "ChatGPT 对话",
            project="普通聊天", target="", pid=pid, phase=phase, exact=True,
            stamp=active.get(tid, when), notice=notice)
    return list(rows.values())
