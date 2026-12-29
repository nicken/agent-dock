import SwiftUI
import AppKit

final class FloatingPanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }

    var isTab: () -> Bool = { false }
    var tabClicked: () -> Void = {}
    var tabDropped: (NSRect, NSPoint) -> Void = { _, _ in }
    private var press: TabPress?
    var trackingTab: Bool { press != nil }

    // Keep press and release together even when a refresh changes the SwiftUI tree.
    override func sendEvent(_ event: NSEvent) {
        switch event.type {
        case .leftMouseDown where isTab():
            press = TabPress(start: convertPoint(toScreen: event.locationInWindow), original: frame)
        case .leftMouseDragged, .leftMouseUp:
            guard var current = press else { super.sendEvent(event); return }
            let point = convertPoint(toScreen: event.locationInWindow)
            let proposed = current.frame(at: point)
            if event.type == .leftMouseUp {
                press = nil
                if let proposed { tabDropped(proposed, point) } else { tabClicked() }
            } else {
                press = current
                if let proposed { setFrameOrigin(proposed.origin) }
            }
        default:
            super.sendEvent(event)
        }
    }
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate {
    let board = Board()
    var panel: FloatingPanel!
    private lazy var marker = NSHostingView(rootView: EdgeMarker(board: board))
    private lazy var content = NSHostingView(rootView: PanelView(board: board))
    var item: NSStatusItem!
    var timer: Timer?
    var hoverTimer: Timer?
    var hover = TabHover()
    var menuOnly = false
    var dockScreen = NSRect.zero
    var anchor = NSPoint.zero
    var adjusting = false
    var targetFrame = NSRect.zero
    var settings: NSWindow?

    func showSettings() {
        if settings == nil {
            let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 545, height: 597),
                                  styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
            window.appearance = NSAppearance(named: .aqua)
            window.title = "Agent Dock"
            window.isReleasedWhenClosed = false
            window.center()
            settings = window
        }
        if settings?.isVisible != true { settings?.contentView = NSHostingView(rootView: SettingsPanel()) }
        NSApp.activate(ignoringOtherApps: true)
        settings?.makeKeyAndOrderFront(nil)
    }

    func applicationDidFinishLaunching(_ note: Notification) {
        setUpWindows()
        let pointerTimer = Timer(timeInterval: 0.05, repeats: true) { [weak self] _ in
            self?.updateVisibility()
        }
        RunLoop.main.add(pointerTimer, forMode: .common)
        hoverTimer = pointerTimer
        board.refresh()
        timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in self?.board.refresh() }
    }

    func setUpWindows() {
        NSApp.setActivationPolicy(.accessory)
        let screen = NSScreen.main!.visibleFrame
        anchor = NSPoint(x: screen.maxX - 20, y: screen.maxY - 110)
        if let saved = UserDefaults.standard.string(forKey: "dockAnchor") {
            let p = NSPointFromString(saved)
            if NSScreen.screens.contains(where: { $0.visibleFrame.contains(NSPoint(x: p.x - 1, y: p.y - 1)) }) { anchor = p }
        }
        panel = FloatingPanel(contentRect: NSRect(origin: .zero, size: board.size), styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.appearance = NSAppearance(named: .aqua)
        panel.isReleasedWhenClosed = false
        panel.backgroundColor = .clear
        panel.isOpaque = false
        panel.level = .floating
        panel.hidesOnDeactivate = false
        panel.isFloatingPanel = true
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        marker.sizingOptions = []
        content.sizingOptions = []
        panel.delegate = self
        panel.isMovableByWindowBackground = false
        panel.isTab = { [weak self] in self?.board.folded == true }
        panel.tabClicked = { [weak self] in self?.board.expand(true) }
        panel.tabDropped = { [weak self] frame, point in
            guard let self else { return }
            let screen = NSScreen.screens.first { $0.frame.contains(point) } ?? self.panel.screen ?? NSScreen.main
            if let screen { self.remember(frame, on: screen.visibleFrame) }
            self.layout()
        }
        NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(spaceChanged),
            name: NSWorkspace.activeSpaceDidChangeNotification, object: nil)
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.image = NSImage(systemSymbolName: "square.stack.3d.up", accessibilityDescription: "Agent Dock")
        item.button?.target = self
        item.button?.action = #selector(toggle)
        item.button?.toolTip = "展开或收起会话面板"
        board.openSettings = { [weak self] in self?.showSettings() }
        board.pointerInside = { [weak self] in
            guard let w = self?.panel, w.isVisible else { return false }
            return w.frame.contains(NSEvent.mouseLocation)
        }
        board.hideUntilReminder = { [weak self] in
            self?.menuOnly = true
            self?.board.expand(false)
        }
        board.reveal = { [weak self] in self?.panel.orderFrontRegardless() }
        board.changed = { [weak self] in self?.layout() }
        layout()
    }

    func applicationDidChangeScreenParameters(_ notification: Notification) { if panel != nil { layout() } }
    @objc func spaceChanged() {
        layout()
        ensureActiveSpace()
    }
    private func ensureActiveSpace() {
        // A Space switch can leave an ordered window outside the active Space.
        if panel.isVisible && !panel.isOnActiveSpace {
            panel.collectionBehavior.remove(.canJoinAllSpaces)
            panel.collectionBehavior.insert(.canJoinAllSpaces)
            panel.orderFrontRegardless()
        }
    }
    func remember(_ frame: NSRect, on screen: NSRect) {
        let position = PanelPosition(dropped: frame, on: screen)
        board.left = position.left
        board.gap = position.gap
        anchor = NSPoint(x: screen.midX, y: min(screen.maxY, position.top + tabInset))
        UserDefaults.standard.set(board.left, forKey: "dockLeft")
        UserDefaults.standard.set(Double(board.gap), forKey: "dockGap")
        UserDefaults.standard.set(NSStringFromPoint(anchor), forKey: "dockAnchor")
    }
    func windowDidMove(_ notification: Notification) {
        guard !adjusting, let w = notification.object as? FloatingPanel, w.isVisible,
              w.frame != targetFrame, !w.trackingTab, !board.folded, let screen = w.screen else { return }
        remember(w.frame, on: screen.visibleFrame)
    }
    // The stored anchor was the top of the old 72 pt tab. Preserve its centre.
    var tabInset: CGFloat { board.folded ? (72 - board.size.height) / 2 : 0 }
    func layout() {
        guard !panel.trackingTab,
              let screen = (NSScreen.screens.first { $0.visibleFrame.contains(NSPoint(x: anchor.x-1, y: anchor.y-1)) } ?? NSScreen.main)?.visibleFrame else { return }
        let position = PanelPosition(left: board.left, gap: board.gap, top: anchor.y - tabInset)
        let rect = position.frame(size: board.size, on: screen, folded: board.folded)
        dockScreen = screen
        targetFrame = rect
        item.button?.title = board.waiting > 0 ? " \(board.waiting)!" : " \(board.active)"
        updateVisibility(relayout: true)
    }
    func updateVisibility(point: NSPoint = NSEvent.mouseLocation, now: Date = Date(), relayout: Bool = false) {
        guard !panel.trackingTab else { return }
        let show: Bool
        if board.folded && !menuOnly {
            show = hover.update(point: point, tab: targetFrame, screen: dockScreen, now: now)
        } else {
            hover = TabHover()
            show = !board.folded
        }
        if !show && menuOnly {
            if panel.isVisible { panel.orderOut(nil) }
            return
        }
        // Keep one window ordered across Spaces. Swapping two panels with orderOut
        // can strand the interactive one in the Space where it was last used.
        let view: NSView = show ? content : marker
        let frame = show ? targetFrame : TabHover.markerFrame(tab: targetFrame, screen: dockScreen)
        if panel.contentView !== view || (relayout && panel.frame != frame) {
            adjusting = true
            if panel.contentView !== view {
                panel.ignoresMouseEvents = !show
                panel.hasShadow = show
                panel.contentView = view
            }
            panel.setFrame(frame, display: true)
            adjusting = false
        }
        if !panel.isVisible {
            panel.orderFrontRegardless()
            ensureActiveSpace()
        }
    }
    @objc func toggle() {
        menuOnly = false
        if panel.isVisible && !board.folded { board.expand(false) }
        else { board.expand(true); panel.orderFrontRegardless() }
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        menuOnly = false
        board.expand(true)
        panel?.orderFrontRegardless()
        return true
    }
}

#if SPACES_TESTS
SpacesTests.run()
#else
if CommandLine.arguments.contains("--check") {
    let data = Snapshot.read()
    for row in data.rows { print(row.source, row.label, row.id.prefix(8), row.bridgeWindow != nil ? "Companion" : (row.url?.scheme ?? "TTY")) }
    if let warnings = data.warnings, !warnings.isEmpty { print(warnings); exit(1) }
    if !data.error.isEmpty { print(data.error); exit(1) }
    for bundle in ["com.mitchellh.ghostty", "com.apple.Terminal", "com.googlecode.iterm2"] {
        if NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundle) == nil { continue }
        var error: NSDictionary?
        let code = Navigator.script(bundle, tty: "/dev/ttys000")!
        guard NSAppleScript(source: code)?.compileAndReturnError(&error) == true else {
            print(bundle, error ?? [:]); exit(1)
        }
        print(bundle, "script OK")
    }
    exit(0)
}
let defaults = UserDefaults.standard
if !defaults.bool(forKey: "didMigrateSettings") {
    let prior = defaults.persistentDomain(forName: "local.nicken.CodexFloat") ?? [:]
    for key in ["dockLeft","dockGap","dockAnchor","hideDesktopTasks","hideOrdinaryChats"] {
        if defaults.object(forKey: key) == nil, let value = prior[key] { defaults.set(value, forKey: key) }
    }
    defaults.set(true, forKey: "didMigrateSettings")
}
let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.run()
#endif
