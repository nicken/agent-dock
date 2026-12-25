import AppKit

struct Session: Codable, Identifiable, Equatable {
    let id, turn, title, project, app, target, phase: String
    let stamp, pid: Int
    let exact: Bool
    var notice: String? = nil
    var ended: Bool { ["completed", "failed", "interrupted"].contains(phase) }
    var waiting: Bool { ["approval", "input"].contains(phase) }
    var rank: Int { waiting ? 0 : phase == "uncertain" ? 1 : ended ? 3 : 2 }
    var claudeWindow: Int? {
        guard app == "claude", target.hasPrefix("vscode:"),
              let n = Int(target.dropFirst(7)), n > 0 else { return nil }
        return n
    }
    var integratedWindow: Int? {
        guard ["terminal", "claude", "opencode"].contains(app),
              target.range(of: #"^integrated:([1-9][0-9]{0,8}:){3}ttys[0-9]+$"#,
                           options: .regularExpression) != nil else { return nil }
        return Int(target.split(separator: ":")[1])
    }
    var bridgeWindow: Int? { integratedWindow ?? claudeWindow }
    var assistant: Bool { ["dsh", "claude", "opencode", "codex"].contains(app) }
    var sessionID: String { String(id.split(separator: ":").last ?? "") }
    var source: String {
        if let n = integratedWindow, let device = target.split(separator: ":").last {
            let name = app == "claude" ? "Claude Code" : app == "opencode" ? "OpenCode" : "Codex"
            return "\(name) · VS Code #\(n) · \(device)"
        }
        switch app {
        case "code": return target.isEmpty ? "VS Code" : "VS Code · 窗口 \(target)"
        case "terminal": return target.isEmpty ? "终端" : "终端 · \(target.dropFirst(5))"
        case "dsh": return "DeepSeek Harness"
        case "chat": return "ChatGPT"
        case "claude", "opencode":
            let name = app == "claude" ? "Claude Code" : "OpenCode"
            if let n = claudeWindow { return "Claude Code · VS Code #\(n)" }
            if target.hasPrefix("/dev/tty") { return name + " · " + target.dropFirst(5) }
            return name
        case "codex": return "Codex"
        default: return "ChatGPT · Codex"
        }
    }
    var focusArguments: [String]? {
        if integratedWindow != nil { return ["--focus-terminal", target] }
        guard let n = claudeWindow, pid > 1, id == "claude:" + sessionID,
              UUID(uuidString: sessionID) != nil else { return nil }
        return ["--focus-claude", String(pid), sessionID, String(n)]
    }
    var url: URL? {
        guard UUID(uuidString: id) != nil else { return nil }
        if app == "chat" { return URL(string: "https://chatgpt.com/c/\(id)") }
        if app == "desktop" { return URL(string: "codex://threads/\(id)") }
        guard app == "code", let n = Int(target), n > 0 else { return nil }
        return URL(string: "vscode://openai.chatgpt/local/\(id)?windowId=\(n)")
    }
}

struct Snapshot: Codable {
    var rows: [Session] = []
    var error = ""
    var released: [String: Int]?
    var warnings: [String]?
    func current(_ row: Session) -> Session? {
        guard error.isEmpty else { return nil }
        return rows.first { $0.id == row.id && $0.pid == row.pid && $0.target == row.target && (row.app != "dsh" || $0.turn == row.turn) }
    }
    static func runCore(_ args: [String]) -> Data? {
        let file = Bundle.main.path(forResource: "monitor", ofType: "py") ?? ""
        let proc = Process(), pipe = Pipe()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        var options = ["-IB", file]
        if let core = Bundle.main.url(forResource: "agentdock-core", withExtension: nil, subdirectory: "core") {
            proc.executableURL = core
            options = []
        }
        proc.arguments = options + args
        proc.standardOutput = pipe
        do {
            try proc.run()
            let data = pipe.fileHandleForReading.readDataToEndOfFile()
            proc.waitUntilExit()
            return proc.terminationStatus == 0 || args.first == "--manage" ? data : nil
        } catch { return nil }
    }
    static func read(watching: [String] = [], finishing: [String] = []) -> Snapshot {
        let args = ["--once"] + watching.map { "--watch=" + $0 } + finishing.map { "--finish=" + $0 }
        guard let data = runCore(args), let result = try? JSONDecoder().decode(Self.self, from: data) else {
            return Snapshot(error: "监测未启动，请检查应用程序")
        }
        return result
    }
}

enum Navigator {
    // Run on the scan queue. Only an acknowledgement from the owning host counts.
    static func focusHarness(_ row: Session, run: ([String]) -> Data? = Snapshot.runCore) -> String {
        let response = run(["--focus-dsh", row.id, row.turn, row.target])
        switch response.flatMap({ String(data: $0, encoding: .utf8) })?.trimmingCharacters(in: .whitespacesAndNewlines) {
        case "focused": return ""
        case "stale": return "Harness 会话已变化，请重新选择"
        case "timeout": return "未确认 Harness 目标会话，请检查桌面插件"
        default: return "无法唤起 DeepSeek Harness"
        }
    }

    static func focusCode(_ row: Session, run: ([String]) -> Data? = Snapshot.runCore) -> String {
        guard let args = row.focusArguments else { return "VS Code 会话标识无效，请刷新" }
        let reply = run(args).flatMap { String(data: $0, encoding: .utf8) }
        switch reply?.trimmingCharacters(in: .whitespacesAndNewlines) {
        case "focused": return ""
        case "stale": return "会话已关闭或所属窗口已改变，请刷新"
        case "inactive": return "请在目标窗口启用 Claude Code 插件"
        case "missing": return row.integratedWindow == nil
            ? "目标窗口未加载 Agent Dock Companion" : "请检查目标窗口的 Companion 扩展"
        case "terminal-unconfirmed": return "窗口已聚焦，尚未确认终端标签"
        case "background": return "目标窗口仍在后台，请检查 VS Code 弹窗"
        case "tab-unconfirmed": return "窗口已聚焦，尚未确认 Claude Code 标签"
        case "timeout": return "目标窗口未及时回应，请稍后重试"
        case "busy": return "目标窗口正在切换，请稍后重试"
        default: return "未收到目标窗口的有效确认，请检查扩展"
        }
    }

    static func script(_ bundle: String, tty: String) -> String? {
        guard tty.range(of: #"^/dev/tty[a-zA-Z0-9]+$"#, options: .regularExpression) != nil else { return nil }
        switch bundle {
        case "com.mitchellh.ghostty":
            return """
            tell application id "com.mitchellh.ghostty"
                repeat with surface in every terminal
                    if (tty of surface as text) is "\(tty)" then
                        focus surface
                        activate
                        repeat 10 times
                            if (tty of focused terminal of selected tab of front window as text) is "\(tty)" then return true
                            delay 0.04
                        end repeat
                        return false
                    end if
                end repeat
            end tell
            return false
            """
        case "com.apple.Terminal":
            return """
            tell application id "com.apple.Terminal"
                repeat with win in windows
                    repeat with tabRef in tabs of win
                        if (tty of tabRef as text) is "\(tty)" then
                            set selected of tabRef to true
                            set miniaturized of win to false
                            set index of win to 1
                            activate
                            return true
                        end if
                    end repeat
                end repeat
            end tell
            return false
            """
        case "com.googlecode.iterm2":
            return """
            tell application id "com.googlecode.iterm2"
                repeat with win in windows
                    repeat with tabRef in tabs of win
                        repeat with pane in sessions of tabRef
                            if (tty of pane as text) is "\(tty)" then
                                select win
                                select tabRef
                                select pane
                                activate
                                return true
                            end if
                        end repeat
                    end repeat
                end repeat
            end tell
            return false
            """
        default: return nil
        }
    }

    static func jump(_ row: Session, failed: @escaping (String) -> Void) -> String {
        if row.app == "chat" {
            guard let url = row.url, let target = NSRunningApplication(processIdentifier: Int32(row.pid)),
                  target.bundleIdentifier == "com.openai.codex", let appURL = target.bundleURL else {
                return "ChatGPT 已退出，请重新打开"
            }
            NSWorkspace.shared.open([url], withApplicationAt: appURL, configuration: .init()) { _, error in
                if error != nil { DispatchQueue.main.async { failed("ChatGPT 无法打开这条对话") } }
            }
            return ""
        }
        if let url = row.url {
            return NSWorkspace.shared.open(url) ? "" : "无法打开 \(row.source)"
        }
        if row.assistant && row.target.isEmpty {
            return "无法唯一定位原窗口 · 可右键复制会话 ID"
        }
        guard row.app == "terminal" || (row.assistant && row.target.hasPrefix("/dev/tty")) else {
            return "窗口编号不可用，请刷新后重试"
        }
        guard !row.target.isEmpty else { return "多个终端无法区分，未切换窗口" }
        var denied = false
        for id in ["com.mitchellh.ghostty", "com.apple.Terminal", "com.googlecode.iterm2"] {
            guard !NSRunningApplication.runningApplications(withBundleIdentifier: id).isEmpty,
                  let code = script(id, tty: row.target) else { continue }
            var error: NSDictionary?
            if NSAppleScript(source: code)?.executeAndReturnError(&error).booleanValue == true { return "" }
            if error?[NSAppleScript.errorNumber] as? Int == -1743 { denied = true }
        }
        return denied ? "请在「隐私与安全性 → 自动化」允许控制终端" : "未找到 \(row.target.dropFirst(5)) · VS Code 请检查 Companion"
    }
}
