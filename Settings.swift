import SwiftUI
import AppKit

struct Integration: Decodable, Identifiable {
    let key, label, state, detail: String
    let active: Bool
    var id: String { key }
    var tone: Color {
        state == "on" ? DockTheme.accent : state == "off" ? DockTheme.muted : DockTheme.attention
    }
    var glyph: String {
        switch key {
        case "claude": return "bubble.left.and.bubble.right"
        case "dsh": return "bubble.left.and.text.bubble.right"
        case "opencode": return "terminal"
        case "codex": return "chevron.left.forwardslash.chevron.right"
        default: return "rectangle.connected.to.line.below"
        }
    }
}

struct Diagnostic: Decodable {
    let version, error: String
    let items: [Integration]
}

final class SettingsModel: ObservableObject {
    @Published var rows: [Integration] = []
    @Published var version = ""
    @Published var message = ""
    @Published var failed = false
    @Published var busy = false
    @Published var confirming = false

    func run(_ action: String, _ key: String? = nil) {
        guard !busy else { return }
        busy = true
        message = action == "status" ? "正在检查本机配置…" : "正在更新接入…"
        failed = false
        let args = ["--manage", action] + (key.map { [$0] } ?? [])
        DispatchQueue.global(qos: .userInitiated).async { [self] in
            let report = Snapshot.runCore(args).flatMap { try? JSONDecoder().decode(Diagnostic.self, from: $0) }
            DispatchQueue.main.async { [self] in
                busy = false
                guard let result = report else {
                    failed = true
                    message = "无法读取接入状态，请检查应用安装是否完整。"
                    return
                }
                rows = result.items
                version = result.version
                failed = !result.error.isEmpty
                if failed { message = result.error }
                else if action == "uninstall" {
                    message = "已撤销接入。任务结束后重开客户端，再退出浮窗并移除应用。"
                } else if action == "status" {
                    message = "已配置 \(rows.filter(\.active).count) 项。客户端仍需加载相应设置。"
                } else {
                    message = "配置已更新。现有任务可继续，等任务结束后再重开相应客户端。"
                }
            }
        }
    }
}

struct SettingsPanel: View {
    @ObservedObject var model = SettingsModel()
    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text("接入管理").font(.title2.bold())
                Text(model.version).foregroundStyle(DockTheme.muted)
                Spacer()
                if model.busy { ProgressView().controlSize(.small) }
                Button("重新检测") { model.run("status") }
            }
            Text("按需启用本机助手。停用会撤销对应的监听或扩展，不会关闭正在执行的任务。")
                .font(.callout).foregroundStyle(DockTheme.muted)
            VStack(spacing: 0) {
                ForEach(model.rows) { row in
                    HStack(spacing: 12) {
                        Image(systemName: row.glyph).font(.title3)
                            .foregroundStyle(row.tone).frame(width: 34, height: 34)
                            .background(row.tone.opacity(0.08), in: RoundedRectangle(cornerRadius: 9))
                        VStack(alignment: .leading, spacing: 4) {
                            HStack {
                                Text(row.label).fontWeight(.medium)
                                Text(["on":"已配置", "off":"未启用", "blocked":"需检查", "repair":"待修复"][row.state] ?? "")
                                    .font(.caption.weight(.medium)).foregroundStyle(row.tone)
                                    .padding(.horizontal, 7).padding(.vertical, 3)
                                    .background(row.tone.opacity(0.08), in: Capsule())
                            }
                            Text(row.detail).foregroundStyle(DockTheme.muted).font(.callout).lineLimit(2)
                        }
                        Spacer()
                        if row.state != "on" && row.state != "blocked" {
                            Button(row.state == "repair" ? "修复" : "启用") {
                                model.run(row.state == "repair" ? "repair" : "enable", row.key)
                            }
                        }
                        if row.active { Button("停用") { model.run("disable", row.key) } }
                    }.padding(.horizontal, 14).frame(height: 69)
                    if row.id != model.rows.last?.id { Divider().padding(.leading, 54) }
                }
            }.background(DockTheme.paper, in: RoundedRectangle(cornerRadius: 12))
             .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(DockTheme.line).allowsHitTesting(false))
            Spacer(minLength: 0)
            Text(model.message).font(.callout).foregroundStyle(model.failed ? DockTheme.failure : DockTheme.muted)
                .frame(height: 36, alignment: .leading)
            Divider()
            HStack {
                Button("卸载全部接入", role: .destructive) { model.confirming = true }
                Spacer()
                Button("修复已启用项") { model.run("repair", "all") }
            }
        }.padding(24).frame(width: 545, height: 597)
        .background(DockTheme.canvas)
        .foregroundStyle(DockTheme.ink)
        .tint(DockTheme.accent)
        .environment(\.colorScheme, .light)
        .disabled(model.busy)
        .onAppear { if model.rows.isEmpty { model.run("status") } }
        .alert("卸载全部接入？", isPresented: $model.confirming) {
            Button("取消", role: .cancel) {}
            Button("卸载", role: .destructive) { model.run("uninstall", "all") }
        } message: {
            Text("将移除本工具的 Hook、OpenCode 和 Harness 插件、Codex 启动器设置和 VS Code 辅助扩展。保留应用、历史聊天和本机状态。")
        }
    }
}
