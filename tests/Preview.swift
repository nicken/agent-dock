import AppKit
import SwiftUI

// Render real SwiftUI components with fixture data only.
final class FloatingPanel: NSPanel {}

@main struct Preview {
    @MainActor static func main() throws {
        _ = NSApplication.shared
        let board = Board()
        board.left = false
        let now = 1_700_000_000
        board.clock = Date(timeIntervalSince1970: Double(now))
        func row(_ title: String, _ app: String, _ target: String, _ phase: String, _ age: Int) -> Session {
            Session(id: app, turn: "demo", title: title, project: "studio", app: app, target: target,
                    phase: phase, stamp: now - age, pid: 10, exact: true)
        }
        board.rows = [
            row("确认数据库迁移方案", "claude", "vscode:2", "approval", 0),
            row("补齐搜索页的空状态", "dsh", "demo", "running", 180),
            row("运行导出功能测试", "opencode", "/dev/ttys003", "completed", 90)
        ]
        board.expand(true)
        let panel = PanelView(board: board)
        let scene = HStack(spacing: 36) {
            VStack(alignment: .leading, spacing: 10) {
                Image(systemName: "square.stack.3d.up.fill").font(.system(size: 30)).foregroundStyle(DockTheme.accent)
                Text("Agent Dock").font(.system(size: 35, weight: .bold, design: .rounded))
                Text("多个助手，一个浮窗。").font(.system(size: 18, weight: .medium))
                Text("拖动移位   ·   单击返回会话").font(.system(size: 13)).foregroundStyle(DockTheme.muted)
            }
            VStack(spacing: 0) {
                HStack {
                    panel.header
                    Image(systemName: "ellipsis")
                    Image(systemName: "chevron.right").padding(.leading, 10)
                }.padding(.horizontal, 15).frame(height: 44)
                ForEach(board.rows) { Entry(board: board, row: $0) }
                Divider()
                HStack {
                    Circle().fill(DockTheme.accent).frame(width: 5, height: 5)
                    Text(panel.footer)
                    Spacer()
                    Text("10:24:08")
                }.padding(.horizontal, 15).frame(height: 32).font(.system(size: 11)).foregroundStyle(DockTheme.muted)
            }
            .frame(width: 356)
            .background(RoundedRectangle(cornerRadius: 16).fill(DockTheme.paper)
                .shadow(color: DockTheme.ink.opacity(0.08), radius: 10, y: 5))
            .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(DockTheme.line))
        }
        .frame(width: 690, height: 320)
        .foregroundStyle(DockTheme.ink)
        .background(DockTheme.canvas)
        .environment(\.colorScheme, .light)
        let renderer = ImageRenderer(content: scene)
        renderer.scale = 2
        let bitmap = NSBitmapImageRep(cgImage: renderer.cgImage!)
        try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "docs/preview.png"))
    }
}
