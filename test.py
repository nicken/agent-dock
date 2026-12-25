import json
import runpy
import tempfile
import sqlite3
import time
from unittest.mock import patch
import unittest
import uuid
from pathlib import Path

here = Path(__file__).resolve().parent
bridge = runpy.run_path(str(here / "codex-bridge"))
monitor = runpy.run_path(str(here / "monitor.py"))
config = runpy.run_path(str(here / "configure.py"))


class Checks(unittest.TestCase):
    def setUp(self):
        self.a, self.b = str(uuid.uuid4()), str(uuid.uuid4())
        self.o = bridge["Observer"]()

    def emit(self, method, tid=None, req=1, **params):
        self.o.event(dict(id=req, method=method, params=dict(threadId=tid or self.a, **params)))

    def test_parallel_requests(self):
        self.emit("turn/started")
        self.emit("item/permissions/requestApproval", req=3)
        self.emit("item/tool/requestUserInput", req=4, questions=["sensitive text"])
        self.emit("item/fileChange/requestApproval", self.b)
        self.assertEqual(self.o.states, {self.a:"approval", self.b:"approval"})
        self.emit("serverRequest/resolved", requestId=3)
        self.assertEqual(self.o.states[self.a], "input")
        self.emit("serverRequest/resolved", requestId=4)
        self.assertEqual(self.o.states[self.a], "running")
        self.emit("turn/completed")
        self.assertEqual(self.o.states, {self.b:"approval"})

    def test_flags(self):
        for f, expected in [("waitingOnApproval","approval"),("waitingOnUserInput","input"),("","running")]:
            self.emit("thread/status/changed", status=dict(type="active",activeFlags=[f]))
            self.assertEqual(self.o.states[self.a], expected)
        self.emit("thread/status/changed",status=dict(type="idle"))
        self.assertFalse(self.o.states)

    def test_lsof(self):
        root = monitor["ROOT"]
        raw = f"p17\nR9\nftxt\nn/x/codex\nf0\nn/dev/ttys003\nf9\nn{root}/thread-writer-locks/{self.a}.lock\nn{root}/thread-writer-locks/.coordination.lock\n"
        proc = monitor["parse_processes"](raw)[17]
        self.assertEqual((proc["parent"], proc["ids"], proc["tty"]), (9,[self.a],"/dev/ttys003"))

    def test_terminal_ambiguity(self):
        terminal = monitor["terminal_for"]
        clients = [dict(tty="/dev/ttys00"+i, cwd="/p",refs=[]) for i in "12"]
        self.assertEqual(terminal(dict(tty=""),clients,self.a,"/p"),"")
        clients[1]["refs"] = [self.a]
        self.assertEqual(terminal(dict(tty=""),clients,self.a,"/p"),"/dev/ttys002")

    def test_phase(self):
        fn = monitor["phase"]
        self.assertEqual(fn("inProgress",None,130),"uncertain")
        self.assertEqual(fn("inProgress","running",140),"running")
        self.assertEqual(fn("inProgress","approval",0),"approval")
        self.assertEqual(fn("completed","approval",0),"completed")
        self.assertFalse(monitor["valid_user"]("vscode","guardian_review"))
        self.assertFalse(monitor["valid_user"]('{"subagent":{}}',None))

    def test_combined_inventory(self):
        # Two windows on the same project, an internal reviewer, an old completed
        # session, one CLI and a stale lock file with no open file descriptor.
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            state = sqlite3.connect(root/"state_5.sqlite")
            history = sqlite3.connect(root/"thread_history_1.sqlite")
            state.execute("create table threads(id,source,thread_source,cwd,name,title,updated_at,originator,archived)")
            history.execute("create table thread_turns(thread_id,status,started_at,completed_at,turn_id,rollout_ordinal)")
            history.execute("create table thread_items(thread_id,turn_id,created_at_ms,rollout_ordinal)")
            now = int(time.time())
            raw = ""
            for n, (tid,kind,end) in enumerate([(self.a,"user",0),(self.b,"user",now-8),
                    (str(uuid.uuid4()),"guardian_review",0),(str(uuid.uuid4()),"user",now-901),
                    (str(uuid.uuid4()),"user",0),(str(uuid.uuid4()),"user",0)]):
                state.execute("insert into threads values(?,?,?,?,?,?,?,?,?)",
                              (tid,"vscode",kind,"/same","task","",now,"codex_vscode",0))
                history.execute("insert into thread_turns values(?,?,?,?,?,?)",
                                (tid,"completed" if end else "inProgress",now-10,end,tid,1))
                if n==5:
                    continue
                binary = "/bin/codex" if n==4 else "/openai.chatgpt-123/bin/codex"
                raw += f"p{100+n}\nR{200+n}\nftxt\nn{binary}\n"
                if n==4:
                    raw += "f0\nn/dev/ttys012\n"
                raw += f"f55\nn{root}/thread-writer-locks/{tid}.lock\n"
            state.commit()
            history.commit()
            state.close()
            history.close()
            (root/"100-200-300.json").write_text(json.dumps({self.a:"approval"}))
            def descriptors(*args):
                if args[0]=="-c":
                    return raw
                return f"n/User/Code/logs/20261213/window{args[-1]}/exthost/exthost.log\n"
            with patch.dict(monitor["snapshot"].__globals__,ROOT=root,CACHE=root,lsof=descriptors):
                rows = monitor["snapshot"]()
                self.assertEqual([(r["target"],r["phase"]) for r in rows],
                                 [("300","approval"), ("201","completed"), ("/dev/ttys012","running")])

    def test_legacy_vscode_window_and_release(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            path = root/"sessions"/("rollout-example-"+self.a+".jsonl")
            path.parent.mkdir()
            now = int(time.time())
            state = sqlite3.connect(root/"state_5.sqlite")
            history = sqlite3.connect(root/"thread_history_1.sqlite")
            state.execute("create table threads(id,source,thread_source,cwd,name,title,updated_at,originator,archived,history_mode,rollout_path)")
            state.execute("insert into threads values(?,?,?,?,?,?,?,?,?,?,?)",
                          (self.a,"vscode","user","/project",None,"test",now,"codex_vscode",0,"legacy",str(path)))
            history.execute("create table thread_turns(thread_id,status,started_at,completed_at,turn_id,rollout_ordinal)")
            history.execute("create table thread_items(thread_id,turn_id,created_at_ms,rollout_ordinal)")
            state.commit()
            history.commit()
            state.close()
            history.close()
            raw = f"p101\nR201\nftxt\nn/openai.chatgpt-new/bin/codex\nf9\nn{root}/thread-writer-locks/{self.a}.lock\n"
            def descriptors(*args):
                return raw if args[0]=="-c" else "n/User/Code/logs/today/window4/exthost/exthost.log\n"
            def emit(kind, **extra):
                with path.open("a") as f:
                    print(json.dumps(dict(timestamp="2026-12-14T01:51:11.780Z",type="event_msg",
                                          payload=dict(type=kind,turn_id=self.b,**extra))), file=f)
            emit("task_started",started_at=now-1)
            with path.open("a") as f:
                print(json.dumps({"type":"response_item","payload":{"type":"message","text":"x"*1700000}}),file=f)
            with patch.dict(monitor["snapshot"].__globals__,ROOT=root,CACHE=root,lsof=descriptors):
                rows = monitor["snapshot"]()
                self.assertEqual([(r["target"],r["phase"],r["turn"]) for r in rows],[("4","running",self.b)])
                (root/"101-201-301.json").write_text(json.dumps({self.a:"approval"}))
                self.assertEqual(monitor["snapshot"]()[0]["phase"],"approval")
                emit("task_complete",started_at=now-1,completed_at=now)
                self.assertEqual(monitor["snapshot"]()[0]["phase"],"completed")
                key = self.a+"/"+self.b
                self.assertEqual(monitor["released_completions"]([], [key], now+2),{key:now})
                self.assertFalse(monitor["released_completions"]([], [self.a+"/different"], now+2))

    def test_legacy_boundaries_and_incomplete_write(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            path = root/"sessions"/("rollout-example-"+self.a+".jsonl")
            path.parent.mkdir()
            read = monitor["rollout_turn"]
            def record(kind, **extra):
                return json.dumps(dict(timestamp="2026-12-14T01:51:11.780Z",type="event_msg",
                                       payload=dict(type=kind,**extra)))+"\n"
            first = record("task_complete",turn_id="previous")
            start = record("task_started",turn_id="next")
            stop = record("turn_aborted",reason="interrupted")
            with patch.dict(read.__globals__,ROOT=root):
                for delta in [-1,0,1,45]:
                    path.write_text(first+start+"x"*(131072-len(start)+delta))
                    self.assertEqual(read(self.a,path)[3],"next")
                path.write_text(first+start+stop[:100])
                self.assertEqual(read(self.a,path)[0],"inProgress")
                path.write_text(first+start+stop)
                row = read(self.a,path)
                self.assertEqual((row[0],row[3]),("interrupted","next"))
                self.assertIsNone(read(self.b,path))
                self.assertIsNone(read(self.a,root/path.name))
                self.assertIsNone(read(self.a,None))

    def test_chatgpt_catalog(self):
        db = sqlite3.connect(":memory:")
        db.execute("create table active_chat_turns(thread_id,observed_at_ms,launch_id)")
        db.execute("create table local_thread_catalog(thread_id,display_title,chatgpt_async_status,source_updated_at,source_kind,missing_candidate)")
        now = int(time.time())
        for tid, flag, age, kind in [(self.a,3,0,"chatgpt"), (self.b,4,30,"chatgpt"),
                (str(uuid.uuid4()),3,0,"vscode"),(str(uuid.uuid4()),4,30000,"chatgpt")]:
            db.execute("insert into local_thread_catalog values(?,?,?,?,?,0)",(tid,"test",flag,now-age,kind))
        rows = monitor["desktop"].conversations(db,88,"current",now,900)
        self.assertEqual({r["id"]: r["phase"] for r in rows}, {self.a:"running",self.b:"completed"})
        alert = [(now*1000,self.a,"input")]
        rows = monitor["desktop"].conversations(db,88,"current",now,900,alert)
        self.assertEqual(next(r for r in rows if r["id"] == self.a)["phase"],"input")
        db.close()

    def test_desktop_alerts(self):
        adapter = monitor["desktop"]
        with tempfile.TemporaryDirectory() as d:
            log = Path(d)/"test.log"
            log.write_text(f"2026-12-13T12:10:00.000Z info show notification conversationId={self.a} kind=permission x=0 requestId=9\n"
                           f"2026-12-13T12:10:00.500Z info show notification conversationId={self.b} kind=question x=0 requestId=undefined\n")
            stamp = list(adapter.events([log]))[0][0]//1000
            notices = adapter.pending([log],stamp+2)
            db = sqlite3.connect(":memory:")
            db.execute("create table thread_items(thread_id,turn_id,item_type,created_at_ms)")
            self.assertEqual(adapter.desktop_wait(db, notices,self.a,stamp,"t")[0],"approval")
            self.assertEqual(adapter.desktop_wait(db, notices,self.b,stamp,"t")[0],"input")
            with log.open("a") as f:
                f.write("2026-12-13T12:10:03.000Z info Sending server response id=9 method=item/fileChange/requestApproval\n")
            db.execute("insert into thread_items values(?,?,?,?)",(self.b,"t","userMessage",(stamp+4)*1000))
            notices = adapter.pending([log],stamp+5)
            self.assertIsNone(adapter.desktop_wait(db, notices,self.a,stamp,"t")[0])
            self.assertIsNone(adapter.desktop_wait(db, notices,self.b,stamp,"t")[0])
            db.close()

    def test_request_identity(self):
        self.emit("item/commandExecution/requestApproval",req=1)
        old = self.o.events[self.a]
        self.emit("item/commandExecution/requestApproval",req=1)
        self.assertEqual(old, self.o.events[self.a])
        self.emit("item/commandExecution/requestApproval",req=2)
        self.assertNotEqual(old, self.o.events[self.a])

    def test_released_completion(self):
        with tempfile.TemporaryDirectory() as d:
            db = sqlite3.connect(Path(d)/"thread_history_1.sqlite")
            db.execute("create table thread_turns(thread_id,turn_id,status,completed_at)")
            now = int(time.time())
            db.executemany("insert into thread_turns values(?,?,?,?)",
                [(self.a,"one","completed",now-2), (self.b,"two","interrupted",now-1)])
            db.commit()
            db.close()
            watched = [self.a+"/one",self.a+"/older",self.b+"/two"]
            read = monitor["released_completions"]
            with patch.dict(read.__globals__,ROOT=Path(d)):
                self.assertEqual(read([],watched,now),{self.a+"/one":now-2})
                self.assertEqual(read([{"id":self.a}],watched,now),{})
                self.assertEqual(read([],watched,now+31),{})

    def test_settings(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"settings.json"
            edit = config["edit"]
            for before in ["{}", '{\n  "other": {"a": 1}\n}\n']:
                p.write_text(before)
                self.assertTrue(edit(p, True))
                self.assertFalse(edit(p, True))
                self.assertTrue(edit(p, False))
                self.assertEqual(before, p.read_text())
            p.write_text('{"chatgpt.cliExecutable":"custom"}')
            self.assertRaises(ValueError, edit, p, True)


if __name__ == "__main__":
    unittest.main()
