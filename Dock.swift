import AppKit

struct DockState {
    var folded = true
    private var alerts = Set<String>()
    private var dismissed = Set<String>()
    private var previousActive = Set<String>()
    private var seen = [String: Date]()
    private var lastScan: Date?
    private var automaticRequest = false
    private var closeAfter = Date.distantPast
    private(set) var highlights = Set<String>()

    // Only successful scans advance the baseline. Don't replay the initial history.
    mutating func ingest(_ incoming: Set<String>, active: Set<String> = [],
                         completed: [String: Int] = [:], now: Date) -> Bool {
        let newRequest = !incoming.subtracting(alerts).isEmpty
        alerts = incoming
        dismissed.formIntersection(incoming)
        seen = seen.filter { now.timeIntervalSince($0.value) < 1800 }
        var fresh = Set<String>()
        for (key, stamp) in completed {
            if let lastScan, seen[key] == nil,
               previousActive.contains(key) || stamp >= Int(lastScan.timeIntervalSince1970) - 2 {
                fresh.insert(key)
            }
            seen[key] = now
        }
        previousActive = active
        lastScan = now
        highlights.formIntersection(completed.keys)
        if newRequest || !fresh.isEmpty {
            folded = false
            if newRequest { automaticRequest = true }
            if !fresh.isEmpty {
                highlights.formUnion(fresh)
                closeAfter = now + 8
            }
        }
        if automaticRequest && incoming.isEmpty {
            automaticRequest = false
            closeAfter = max(closeAfter, now + 3)
        }
        return newRequest || !fresh.isEmpty
    }

    mutating func show(_ expanded: Bool, now: Date) {
        folded = !expanded
        automaticRequest = false
        if !expanded {
            dismissed = alerts
            highlights.removeAll()
        }
        closeAfter = expanded ? now + 8 : .distantPast
    }

    mutating func idle(pointerInside: Bool, now: Date) {
        guard !folded else { return }
        if pointerInside { closeAfter = now + 8 }
        if now >= closeAfter {
            highlights.removeAll()
            if alerts.isSubset(of: dismissed) { folded = true }
        }
    }
}

// AppKit screen coordinates are in points, with the origin at the bottom left.
struct TabPress {
    let start: NSPoint
    let original: NSRect
    private(set) var moved = false

    mutating func frame(at point: NSPoint) -> NSRect? {
        let dx = point.x - start.x
        let dy = point.y - start.y
        if !moved && dx * dx + dy * dy < 16 { return nil }
        moved = true
        return original.offsetBy(dx: dx, dy: dy)
    }
}

struct PanelPosition {
    let left: Bool
    let gap: CGFloat
    let top: CGFloat

    init(left: Bool, gap: CGFloat, top: CGFloat) {
        self.left = left
        self.gap = gap
        self.top = top
    }

    init(dropped frame: NSRect, on screen: NSRect) {
        left = frame.midX < screen.midX
        let distance = left ? frame.minX - screen.minX : screen.maxX - frame.maxX
        gap = distance <= 12 ? 0 : distance
        top = min(screen.maxY, max(screen.minY + frame.height, frame.maxY))
    }

    func frame(size: NSSize, on screen: NSRect, folded: Bool) -> NSRect {
        let inset = max(folded ? 0 : 8, gap)
        let x = left ? screen.minX + inset : screen.maxX - size.width - inset
        return NSRect(x: max(screen.minX, min(screen.maxX - size.width, x)),
                      y: max(screen.minY, min(screen.maxY - size.height, top - size.height)),
                      width: size.width, height: size.height)
    }
}

// Keep the hidden panel out of the window stack. Its last frame remains the hover target.
struct TabHover {
    private var since: Date?
    private(set) var visible = false

    // Even a detached tab is reachable from the edge at the same height.
    static func markerFrame(tab: NSRect, screen: NSRect) -> NSRect {
        let size = NSSize(width: 3, height: 48)
        let x = tab.midX < screen.midX ? screen.minX : screen.maxX - size.width
        return NSRect(x: x, y: tab.midY - size.height / 2, width: size.width, height: size.height)
    }

    mutating func update(point: NSPoint, tab: NSRect, screen: NSRect, now: Date) -> Bool {
        let left = tab.midX < screen.midX
        let edge = left ? screen.minX : screen.maxX - 12
        let strip = NSRect(x: edge, y: tab.midY - 40, width: 12, height: 80)
        // Before reveal keep the hit area narrow. The wider counter must not
        // intercept normal pointer travel over the neighbouring application.
        let handle = NSRect(x: left ? tab.minX : tab.maxX - 30, y: tab.midY - 36, width: 30, height: 72)
        // After revealing a detached tab, let the user cross the gap to reach it.
        let inside = visible ? tab.union(strip).insetBy(dx: -4, dy: -4).contains(point)
            : handle.contains(point) || strip.contains(point)
        if inside == visible {
            since = nil
        } else if let start = since {
            if now.timeIntervalSince(start) >= (visible ? 0.35 : 0.04) {
                visible = inside
                since = nil
            }
        } else {
            since = now
        }
        return visible
    }
}
