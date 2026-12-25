import AppKit
import SwiftUI

@main
struct SettingsTests {
    @MainActor static func main() throws {
        _ = NSApplication.shared
        let data = FileHandle.standardInput.readDataToEndOfFile()
        let report = try JSONDecoder().decode(Diagnostic.self, from: data)
        precondition(Set(report.items.map(\.key)) == ["claude", "codex", "opencode", "companion", "dsh"])
        let model = SettingsModel()
        model.rows = report.items
        model.version = report.version
        model.message = report.error.isEmpty ? "已完成本机检测" : report.error
        let view = SettingsPanel(model: model)
        let host = NSHostingView(rootView: view)
        precondition(host.fittingSize.width >= 500 && host.fittingSize.height >= 500)
        if let path = CommandLine.arguments.dropFirst().first {
            let renderer = ImageRenderer(content: view.background(Color(nsColor: .windowBackgroundColor)))
            renderer.scale = 1
            let bitmap = NSBitmapImageRep(cgImage: renderer.cgImage!)
            try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: path))
        }
        print("Settings view layout and five integrations OK")
    }
}
