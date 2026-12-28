import AppKit

// No desktop windows or real sessions are opened by this executable.
final class FloatingPanel: NSPanel {}

@main struct PanelTests {
    static func main() {
        let t = Date()
        let board = Board()
        board.chats = true
        board.desktop = true
        var shown = 0
        board.reveal = { shown += 1 }
        func row(_ name: String, _ phase: String, app: String = "code", turn: String = "1") -> Session {
            Session(id: name, turn: name + turn, title: name, project: "test", app: app,
                    target: "", phase: phase, stamp: Int(t.timeIntervalSince1970), pid: 12, exact: true)
        }
        func tick(_ seconds: Double, _ rows: [Session], released: [String:Int] = [:]) {
            board.clock = t + seconds
            board.ingest(rows, released: released)
            board.update(scan: true)
        }
        let many = (0..<9).map { row("run-\($0)", "running") }
        let counter = Board()
        precondition(counter.markerColor == DockTheme.markerIdle && counter.tabTitle == "0 进行中")
        counter.rows = [row("fail","failed"), row("stop","interrupted")]
        precondition(counter.markerColor == DockTheme.markerIdle && counter.tabDetail == "2 已结束")
        counter.rows = [row("ok","completed")]
        precondition(counter.markerColor == DockTheme.markerDone && counter.tabDetail == "1 已完成")
        counter.rows += many + [row("maybe","uncertain")]
        precondition(counter.markerColor == DockTheme.markerRunning && counter.tabTitle == "9 进行中")
        precondition(counter.tabDetail == "1 待确认")
        counter.rows += [row("approval","approval"), row("input","input")]
        precondition(counter.markerColor == DockTheme.markerWaiting && counter.tabTitle == "9 进行中")
        precondition(counter.tabDetail == "2 待处理")
        let old = row("old", "completed")
        tick(0, many + [old, row("a","running")])
        precondition(shown == 0 && board.folded)
        let done = row("a","completed")
        tick(2, many + [old,done])
        precondition(shown == 1 && !board.folded && board.rows.first == done)
        tick(10, many + [old,done])
        precondition(shown == 1 && board.folded)
        tick(12, many + [old,done,row("b","approval",app:"desktop")])
        precondition(shown == 2 && !board.folded && board.rows.first?.id == "b")
        tick(24, many + [old,done,row("b","approval",app:"desktop")])
        precondition(shown == 2 && !board.folded)
        tick(26, [row("c","running",app:"chat")])
        tick(30, [row("c","idle",app:"chat")])
        precondition(shown == 3 && board.rows.first?.phase == "completed")
        tick(32, [row("c","idle",app:"chat"), row("d","running")])
        tick(34, [], released:["d/d1":Int(t.timeIntervalSince1970)+34])
        precondition(shown == 4 && board.rows.first?.pid == -1)
        tick(36, [row("a","running",turn:"2")])
        tick(38, [row("a","completed",turn:"2")])
        precondition(shown == 5 && !board.folded)
        let id = "06914eae-d6c9-4ee0-94a9-d2aafb859d32"
        func claude(_ sid: String, _ target: String) -> Session {
            Session(id: "claude:" + sid, turn: "turn", title: "", project: "", app: "claude",
                    target: target, phase: "completed", stamp: 1, pid: 42, exact: true)
        }
        let live = claude(id,"vscode:3")
        precondition(live.url == nil)
        precondition(live.focusArguments == ["--focus-claude","42",id,"3"])
        precondition(claude(id + "&prompt=x", "vscode:3").focusArguments == nil)
        precondition(claude(id, "vscode:0").focusArguments == nil)
        precondition(claude(id, "/dev/ttys003").focusArguments == nil)
        precondition(Snapshot(rows:[live]).current(claude(id, "vscode:1")) == nil)
        precondition(Snapshot(rows:[live]).current(live) == live)
        precondition(Navigator.focusCode(live, run: { _ in Data("focused\n".utf8) }).isEmpty)
        for error in ["stale","missing","tab-unconfirmed","timeout","background","failed",""] {
            precondition(!Navigator.focusCode(live, run: { _ in Data(error.utf8) }).isEmpty)
        }
        let tty = claude(id, "integrated:2:800:101:ttys002")
        precondition(tty.source == "Claude Code · VS Code #2 · ttys002")
        precondition(tty.bridgeWindow == 2 && tty.focusArguments == ["--focus-terminal",tty.target])
        precondition(claude(id, "integrated:2:800:0:ttys002").focusArguments == nil)
        precondition(Snapshot(rows:[tty]).current(claude(id,"integrated:2:800:102:ttys002")) == nil)
        precondition(Navigator.focusCode(tty, run: { _ in Data("focused\n".utf8) }).isEmpty)
        precondition(Navigator.focusCode(tty, run: { _ in Data("terminal-unconfirmed".utf8) }).contains("终端"))
        precondition(Navigator.jump(claude(id,""), failed: { _ in }).contains("无法唯一定位"))
        let question = row("dsh:demo", "input", app: "dsh")
        precondition(Entry(board: board, row: question).subtitle == "test  ·  DeepSeek Harness")
        let result = row("dsh:demo", "completed", app: "dsh")
        tick(50, [question])
        precondition(shown == 6 && !board.folded && board.waiting == 1)
        tick(52, [question])
        precondition(shown == 6)
        tick(54, [result])
        precondition(shown == 7 && board.active == 0 && board.waiting == 0)
        precondition(Snapshot(rows:[result]).current(row("dsh:demo","input",app:"dsh",turn:"2")) == nil)
        precondition(Navigator.focusHarness(result, run: { args in
            precondition(args == ["--focus-dsh", result.id, result.turn, result.target])
            return Data("focused".utf8)
        }).isEmpty)
        precondition(!Navigator.focusHarness(result, run: { _ in Data("timeout".utf8) }).isEmpty)
        print("Panel notification pipeline and Claude routes OK")
    }
}
