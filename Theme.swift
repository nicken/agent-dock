import SwiftUI

enum DockTheme {
    static let paper = Color.white
    static let canvas = rgb(0xF4F7FA)
    static let line = rgb(0xD6E0E7)
    static let ink = rgb(0x192B3D)
    static let muted = rgb(0x53677A)
    static let accent = rgb(0x087664)
    static let attention = rgb(0x995006)
    static let running = rgb(0x225EAA)
    static let failure = rgb(0xB53542)

    // Higher contrast than small text on white when only a three-point strip is visible.
    static let markerWaiting = rgb(0xF47B14)
    static let markerRunning = rgb(0x2674ED)
    static let markerDone = rgb(0x12A365)
    static let markerIdle = rgb(0x8A98A8)

    private static func rgb(_ hex: Int) -> Color {
        Color(red: Double(hex >> 16) / 255, green: Double((hex >> 8) & 255) / 255,
              blue: Double(hex & 255) / 255)
    }
}
