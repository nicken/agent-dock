import SwiftUI
import AppKit

extension Session {
    var eventKey: String { id + "/" + turn }
    var label: String {
        switch phase {
        case "approval": return "待审批"
        case "input": return "待回复"
        case "uncertain": return "待确认"
        case "completed": return "已完成"
        case "interrupted": return "已中断"
        case "failed": return "失败"
        default: return "进行中"
        }
    }
    var symbol: String {
        switch phase {
        case "approval": return "hand.raised.fill"
        case "input": return "bubble.left.fill"
        case "uncertain": return "questionmark.circle"
        case "completed": return "checkmark.circle.fill"
        case "interrupted": return "pause.circle"
        case "failed": return "exclamationmark.triangle.fill"
        default: return "waveform"
        }
    }
    var tint: Color {
        switch phase {
        case "approval", "input": return DockTheme.attention
        case "uncertain": return DockTheme.muted
        case "completed": return DockTheme.accent
        case "interrupted", "failed": return DockTheme.failure
        default: return DockTheme.running
        }
    }
}

final class Board: ObservableObject {
    @Published var rows: [Session] = []
    @Published var hovered = ""
    @Published var dock = DockState()
    @Published var left = UserDefaults.standard.bool(forKey: "dockLeft")
    var gap = CGFloat(UserDefaults.standard.double(forKey: "dockGap"))
    @Published var desktop = !UserDefaults.standard.bool(forKey: "hideDesktopTasks")
    @Published var chats = !UserDefaults.standard.bool(forKey: "hideOrdinaryChats")
    @Published var message = ""
    @Published var clock = Date()
    @Published var ready = false
    private var hidden = Set<String>()
    private var all = [Session]()
    private var scanning = false
    private var queuedJump: Session?
    private var lastError = ""
    private var noticeUntil = Date.distantPast
    private var tracking = [String: (row: Session, until: Date)]()
    private var finishedChats: [String: Session] = [:]
    var changed: () -> Void = {}
    var reveal: () -> Void = {}
    var openSettings: () -> Void = {}
    var hideUntilReminder: () -> Void = {}
    var pointerInside: () -> Bool = { false }
    var folded: Bool { dock.folded }
    var active: Int { rows.filter { !$0.ended }.count }
    var running: Int { rows.filter { $0.phase == "running" }.count }
    var completed: Int { rows.filter { $0.phase == "completed" }.count }
    var markerColor: Color {
        if waiting > 0 { return DockTheme.markerWaiting }
        if running > 0 { return DockTheme.markerRunning }
        if completed > 0 { return DockTheme.markerDone }
        return DockTheme.markerIdle
    }
    var tabTitle: String { "\(running) 进行中" }
    var tabDetail: String {
        if waiting > 0 { return "\(waiting) 待处理" }
        if uncertain > 0 { return "\(uncertain) 待确认" }
        if completed > 0 { return "\(completed) 已完成" }
        if rows.count > active { return "\(rows.count - active) 已结束" }
        return ""
    }
    var waiting: Int { rows.filter(\.waiting).count }
    var uncertain: Int { rows.filter { $0.phase == "uncertain" }.count }
    var count: Int { min(6, rows.count) }
    var size: NSSize {
        if folded { return NSSize(width: 116, height: 52) }
        return NSSize(width: 356, height: 44 + (count == 0 ? 78 : 62 * count) + 32 + (message.isEmpty ? 0 : 32))
    }
    func expand(_ open: Bool) {
        dock.show(open, now: Date())
        changed()
    }
    func switchSide() {
        left.toggle()
        gap = 0
        UserDefaults.standard.set(0, forKey: "dockGap")
        UserDefaults.standard.set(left, forKey: "dockLeft")
        changed()
    }
    func filters() {
        UserDefaults.standard.set(!desktop, forKey: "hideDesktopTasks")
        UserDefaults.standard.set(!chats, forKey: "hideOrdinaryChats")
        update()
    }
    @discardableResult
    func update(scan: Bool = false) -> Bool {
        let visible = all.filter { (desktop || $0.app != "desktop") && (chats || $0.app != "chat") && !hidden.contains($0.turn) }
        var pop = false
        if scan {
            let requests = Set(visible.filter(\.waiting).map { [$0.id,$0.turn,$0.phase,$0.notice ?? ""].joined(separator:"/") })
            let active = Set(visible.filter { !$0.ended }.map(\.eventKey)).union(tracking.keys)
            let completed = Dictionary(visible.filter { $0.phase == "completed" }.map { ($0.eventKey, $0.stamp) }, uniquingKeysWith: max)
            pop = dock.ingest(requests, active: active, completed: completed, now: clock)
            dock.idle(pointerInside: pointerInside(), now: clock)
        }
        func priority(_ row: Session) -> Int {
            if row.waiting { return 0 }
            return dock.highlights.contains(row.eventKey) ? 1 : row.rank + 1
        }
        let next = visible.sorted {
            let a = priority($0), b = priority($1)
            if a != b { return a < b }
            return $0.stamp == $1.stamp ? $0.id < $1.id : $0.stamp > $1.stamp
        }
        if next != rows { rows = next }
        changed()
        if pop { reveal() }
        return pop
    }
    func hide(_ row: Session) {
        hidden.insert(row.turn)
        update()
    }
    func clear() {
        hidden.formUnion(rows.filter(\.ended).map(\.turn))
        update()
    }
    func warn(_ text: String) {
        message = text
        noticeUntil = Date().addingTimeInterval(6)
        expand(true)
        reveal()
    }
    func ingest(_ data: [Session], released: [String: Int] = [:]) {
        let now = Int(clock.timeIntervalSince1970)
        let previous = Dictionary(uniqueKeysWithValues: all.filter { $0.app == "chat" && !$0.ended }.map { ($0.id, $0) })
        var next = [Session]()
        for row in data {
            if row.app != "chat" { next.append(row); continue }
            if row.phase != "idle" {
                finishedChats[row.id] = nil
                next.append(row)
            } else {
                if let old = previous[row.id], old.pid == row.pid {
                    finishedChats[row.id] = Session(id: row.id, turn: old.turn, title: row.title, project: row.project,
                        app: row.app, target: "", phase: "completed", stamp: now, pid: row.pid, exact: false)
                }
                if let done = finishedChats[row.id], done.pid == row.pid, now - done.stamp < 900 { next.append(done) }
            }
        }
        finishedChats = finishedChats.filter { now - $0.value.stamp < 900 }
        // The owner can release its lock before the next poll. Keep the original
        // label briefly, and surface a result only when SQLite confirms success.
        let present = Set(next.map(\.id))
        tracking = tracking.filter { $0.value.until > clock && !present.contains($0.value.row.id) }
        for (key, stamp) in released {
            guard let old = tracking[key]?.row else { continue }
            next.append(Session(id: old.id, turn: old.turn, title: old.title,
                project: "会话已关闭", app: old.app, target: old.target,
                phase: "completed", stamp: stamp, pid: -1, exact: true))
        }
        for row in next where ["code","desktop","terminal"].contains(row.app) && !row.ended {
            tracking[row.eventKey] = (row, clock + 30)
        }
        all = next
        hidden.formIntersection(next.map(\.turn))
    }
    func refresh(jump: Session? = nil) {
        if scanning {
            if let jump { queuedJump = jump }
            return
        }
        scanning = true
        if jump?.app == "dsh" {
            message = "正在定位 Harness 会话…"
            noticeUntil = .distantPast
            changed()
        } else if let window = jump?.bridgeWindow {
            message = "正在定位 VS Code #\(window) 中的会话…"
            noticeUntil = .distantPast
            changed()
        }
        let finishing = Array(tracking.keys)
        let watched = all.filter { $0.app == "chat" }.map(\.id)
        DispatchQueue.global(qos: .utility).async {
            let snap = Snapshot.read(watching: watched, finishing: finishing)
            let current = jump.flatMap { snap.current($0) }
            let response = current.flatMap { row -> String? in
                if row.app == "dsh" { return Navigator.focusHarness(row) }
                return row.bridgeWindow != nil ? Navigator.focusCode(row) : nil
            }
            DispatchQueue.main.async {
                self.scanning = false
                self.ready = true
                self.clock = Date()
                self.lastError = snap.error.isEmpty ? (snap.warnings?.joined(separator: " · ") ?? "") : snap.error
                if snap.error.isEmpty { self.ingest(snap.rows, released: snap.released ?? [:]) }
                if self.clock >= self.noticeUntil { self.message = self.lastError }
                let popped = self.update(scan: snap.error.isEmpty)
                if jump != nil {
                    if let current {
                        let error = response ?? Navigator.jump(current, failed: self.warn)
                        if !error.isEmpty { self.warn(error) } else if !popped { self.expand(false) }
                    } else { self.warn("会话已关闭或窗口已改变，请重新选择") }
                }
                if let request = self.queuedJump {
                    self.queuedJump = nil
                    self.refresh(jump: request)
                }
            }
        }
    }
}

struct DragArea: NSViewRepresentable {
    final class Surface: NSView {
        override func mouseDown(with event: NSEvent) { window?.performDrag(with: event) }
    }
    func makeNSView(context: Context) -> Surface { Surface() }
    func updateNSView(_ view: Surface, context: Context) {}
}

struct Entry: View {
    @ObservedObject var board: Board
    let row: Session
    var hover: Bool { board.hovered == row.id }
    var justFinished: Bool { row.phase == "completed" && board.dock.highlights.contains(row.eventKey) }
    var backgroundTint: Color {
        if hover { return DockTheme.running.opacity(0.08) }
        if row.waiting { return DockTheme.attention.opacity(0.065) }
        return justFinished ? DockTheme.accent.opacity(0.065) : .clear
    }
    var unresolved: Bool { row.assistant && row.target.isEmpty }
    var subtitle: String {
        if row.app == "dsh" { return "\(row.project)  ·  \(row.source)" }
        return row.assistant ? row.source : "\(row.source)  /  \(row.project)"
    }
    var contents: some View {
                HStack(spacing: 10) {
                    Image(systemName: row.symbol).font(.system(size: 14, weight: .medium))
                        .foregroundStyle(row.tint).frame(width: 30, height: 30)
                        .background(row.tint.opacity(0.12), in: RoundedRectangle(cornerRadius: 9))
                    VStack(alignment: .leading, spacing: 5) {
                        Text(row.title).font(.system(size: 13, weight: .medium)).lineLimit(1)
                        Text(subtitle).font(.system(size: 10.5))
                            .foregroundStyle(DockTheme.muted).lineLimit(1).truncationMode(.middle)
                    }.frame(maxWidth: .infinity, alignment: .leading)
                    VStack(alignment: .trailing, spacing: 5) {
                        Text(justFinished ? "刚完成" : row.label).font(.system(size: 11, weight: .semibold)).foregroundStyle(row.tint)
                        Text(hover ? (unresolved ? "未定位" : "前往 ↗") : elapsed).font(.system(size: 10)).foregroundStyle(DockTheme.muted)
                    }
                }.contentShape(Rectangle())
    }
    var hint: String {
        if row.pid == -1 { return "任务已完成，原会话已关闭" }
        let detail = unresolved ? "无法唯一定位原窗口，右键可复制会话 ID" : (row.phase == "uncertain" ? "状态暂不明确，可能仍在执行长命令。" : "点击返回会话")
        return "\(row.title)\n\(subtitle)\n\(detail)"
    }
    var openButton: some View {
        Button(action: { board.refresh(jump: row) }, label: { self.contents })
            .buttonStyle(PlainButtonStyle()).disabled(row.pid == -1).help(Text(hint))
            .contextMenu {
                if row.assistant {
                    Button("复制会话 ID") {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(row.sessionID, forType: .string)
                    }
                }
            }
    }
    var elapsed: String {
        let sec = max(0, Int(board.clock.timeIntervalSince1970) - row.stamp)
        return sec < 60 ? "刚刚" : sec < 3600 ? "\(sec/60) 分" : "\(sec/3600) 时"
    }
    var body: some View {
        HStack(spacing: 0) {
            openButton
            if row.ended {
                Button { board.hide(row) } label: {
                    Image(systemName: "xmark").font(.system(size: 10)).foregroundStyle(.secondary).frame(width: 20, height: 30)
                }.buttonStyle(.plain).help("移除此提醒")
            }
        }.padding(.horizontal, 10).frame(height: 58)
         .background(RoundedRectangle(cornerRadius: 10).fill(backgroundTint))
         .padding(.vertical, 2).padding(.horizontal, 7)
         .onHover { if $0 { board.hovered = row.id } else if hover { board.hovered = "" } }
    }
}

struct EdgeMarker: View {
    @ObservedObject var board: Board
    var body: some View {
        Capsule().fill(board.markerColor)
            .overlay(Capsule().strokeBorder(Color.white.opacity(0.62), lineWidth: 0.5))
    }
}

struct PanelView: View {
    @ObservedObject var board: Board
    var header: some View {
        HStack(spacing: 8) {
            Image(systemName: "square.stack.3d.up.fill").foregroundStyle(board.waiting > 0 ? DockTheme.attention : DockTheme.accent)
            if !board.folded { Text("会话").font(.system(size: 15, weight: .bold)) }
            Text(board.tabTitle).font(.system(size: 12, weight: .medium)).monospacedDigit()
            if board.waiting > 0 {
                Text("\(board.waiting) 待处理").foregroundStyle(DockTheme.attention).font(.system(size: 11, weight: .bold))
            } else if !board.dock.highlights.isEmpty {
                Text("\(board.dock.highlights.count) 刚完成").foregroundStyle(DockTheme.accent).font(.system(size: 11, weight: .bold))
            } else if board.uncertain > 0 {
                Text("\(board.uncertain) 待确认").foregroundStyle(.secondary).font(.system(size: 11))
            } else if board.rows.count > board.active {
                Text("\(board.rows.count - board.active) 已结束").foregroundStyle(DockTheme.accent).font(.system(size: 11))
            }
            Spacer(minLength: 0)
        }
    }
    var menu: some View {
        Menu {
            Button("接入管理…") { board.openSettings() }
            Divider()
            Button(board.left ? "停靠到右侧" : "停靠到左侧") { board.switchSide() }
            Divider()
            Button(board.desktop ? "✓ ChatGPT · Codex" : "ChatGPT · Codex") { board.desktop.toggle(); board.filters() }
            Button(board.chats ? "✓ ChatGPT · 普通聊天" : "ChatGPT · 普通聊天") { board.chats.toggle(); board.filters() }
            Button("清除已结束提醒") { board.clear() }.disabled(board.rows.count == board.active)
            Button("立即刷新") { board.refresh() }
            Divider()
            Button("仅保留菜单栏，有提醒时弹出") { board.hideUntilReminder() }
            Button("退出 Agent Dock") { NSApp.terminate(nil) }
        } label: { Image(systemName: "ellipsis").frame(width: 22, height: 22) }
            .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize().help("选项")
    }
    var footer: String {
        if board.rows.contains(where: { $0.app == "code" && !$0.exact && !$0.ended }) { return "基础监测 · 重载 VS Code 窗口启用实时状态" }
        if board.uncertain > 0 { return "待确认 · 长时间无新记录，可能仍在执行" }
        if board.rows.contains(where: { $0.ended }) { return "结束提醒保留 15 分钟" }
        return "Agent Dock  ·  本地会话监控"
    }
    var tab: some View {
        Button { board.expand(true) } label: {
            HStack(spacing: 7) {
                Circle().fill(board.markerColor).frame(width: 8, height: 8)
                VStack(alignment: .leading, spacing: 2) {
                    Text(board.tabTitle).font(.system(size: 13, weight: .semibold))
                    if !board.tabDetail.isEmpty {
                        Text(board.tabDetail).font(.system(size: 11))
                            .foregroundStyle(board.waiting > 0 ? DockTheme.attention : DockTheme.muted)
                    }
                }.lineLimit(1).minimumScaleFactor(0.7).monospacedDigit()
                Spacer(minLength: 0)
                Image(systemName: board.left ? "chevron.right" : "chevron.left")
                    .font(.system(size: 10, weight: .bold)).foregroundStyle(DockTheme.muted)
            }.padding(.horizontal, 10).frame(width: board.size.width, height: board.size.height)
             .contentShape(Rectangle())
        }.buttonStyle(.plain).accessibilityLabel("展开会话面板，\(board.tabTitle)，\(board.tabDetail)")
         .help("拖动移位，单击展开 · \(board.tabTitle)，\(board.waiting) 待处理")
    }
    var body: some View {
        Group {
            if board.folded { tab } else { details }
        }
        .frame(width: board.size.width, height: board.size.height)
        .foregroundStyle(DockTheme.ink)
        .background(DockTheme.paper)
        .clipShape(RoundedRectangle(cornerRadius: board.folded ? 11 : 16, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: board.folded ? 11 : 16, style: .continuous).strokeBorder(DockTheme.line, lineWidth: 1).allowsHitTesting(false))
        .environment(\.colorScheme, .light)
    }
    var details: some View {
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                header.overlay(DragArea()).help("拖动调整悬浮窗位置")
                if !board.folded { menu }
                Button { board.expand(false) } label: {
                    Image(systemName: board.left ? "chevron.left" : "chevron.right")
                        .font(.system(size: 11, weight: .bold)).frame(width: 22, height: 22)
                }.buttonStyle(.plain).help("收回屏幕边缘")
            }.padding(.horizontal, 14).frame(height: 44)
            if !board.folded {
                if !board.message.isEmpty {
                    Text(board.message).font(.system(size: 11)).foregroundStyle(DockTheme.attention).frame(height: 32)
                }
                if board.rows.isEmpty {
                    VStack(spacing: 6) {
                        Text(board.ready ? "暂无活跃会话" : "正在读取会话…").font(.system(size: 13, weight: .medium))
                        Text("新任务开始后会自动出现").font(.system(size: 11)).foregroundStyle(.secondary)
                    }.frame(height: 78)
                } else {
                    ScrollView(.vertical, showsIndicators: board.rows.count > 6) {
                        VStack(spacing: 0) { ForEach(board.rows) { row in Entry(board: board, row: row) } }
                    }.frame(height: CGFloat(board.count * 62))
                }
                HStack(spacing: 6) {
                    Circle().fill(board.message.isEmpty ? DockTheme.accent : DockTheme.attention).frame(width: 5, height: 5)
                    Text(footer).lineLimit(1).minimumScaleFactor(0.85)
                    Spacer()
                    Text(board.clock, format: .dateTime.hour(.twoDigits(amPM: .omitted)).minute().second()).monospacedDigit()
                }.padding(.horizontal, 15).frame(height: 32).font(.system(size: 10.5)).foregroundStyle(DockTheme.muted)
                  .overlay(alignment: .top) { Divider().opacity(0.55) }
            }
        }
    }
}
