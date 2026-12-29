import AppKit

// Run in an interactive macOS session. No scanning, global input or real session data.
enum SpacesTests {
    static func run() {
        _ = NSApplication.shared
        let app = App()
        app.setUpWindows()
        let board = app.board
        let panel = app.panel!
        let number = panel.windowNumber
        func verify(_ state: String, _ size: NSSize, marker: Bool = false) {
            RunLoop.main.run(until: Date() + 0.12)
            let visible = CGWindowListCopyWindowInfo(.optionOnScreenOnly, kCGNullWindowID) as? [[String: Any]]
            guard panel.isVisible, panel.isOnActiveSpace, panel.frame.size == size,
                  panel.windowNumber == number, panel.ignoresMouseEvents == marker,
                  panel.collectionBehavior.contains(.canJoinAllSpaces),
                  visible?.contains(where: { $0["kCGWindowNumber"] as? Int == number }) == true else {
                print("FAIL", state, "expected shared window", number, size, "got", panel.frame.size, panel.isVisible)
                exit(1)
            }
            print("OK", state, number, size)
        }
        let line = NSSize(width: 3, height: 48)
        let away = NSPoint(x: -100000, y: -100000)
        func fold() {
            board.expand(false)
            app.updateVisibility(point: away)
            app.updateVisibility(point: away, now: Date() + 0.5)
            verify("marker", line, marker: true)
        }
        fold()
        let point = NSPoint(x: panel.frame.midX, y: panel.frame.midY)
        app.updateVisibility(point: point)
        app.updateVisibility(point: point, now: Date() + 0.1)
        verify("hover", NSSize(width: 116, height: 52))
        app.updateVisibility(point: away)
        app.updateVisibility(point: away, now: Date() + 0.5)
        verify("leave", line, marker: true)
        app.updateVisibility(point: point)
        app.updateVisibility(point: point, now: Date() + 0.1)
        verify("hover again", NSSize(width: 116, height: 52))
        for kind in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
            let event = NSEvent.mouseEvent(with: kind, location: NSPoint(x: 58, y: 26),
                modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                windowNumber: number, context: nil, eventNumber: 1, clickCount: 1, pressure: 1)!
            panel.sendEvent(event)
        }
        precondition(!board.folded)
        verify("click", board.size)
        app.spaceChanged()
        verify("still expanded", board.size)
        fold()
        board.hideUntilReminder()
        precondition(!panel.isVisible)
        app.toggle()
        verify("menu", board.size)
        fold()
        for phase in ["running", "input", "completed"] {
            board.ingest([Session(id: "demo", turn: "demo", title: "Demo", project: "Demo",
                app: "code", target: "", phase: phase, stamp: Int(Date().timeIntervalSince1970),
                pid: 1, exact: true)])
            board.update(scan: true)
            if phase != "running" {
                precondition(!board.folded)
                verify(phase, board.size)
                fold()
            }
        }
    }
}
