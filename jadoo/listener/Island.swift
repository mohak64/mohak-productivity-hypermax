// Jadoo Island: the on-screen face of Jadoo.
//
// Idle, it is a black capsule the exact shape of the MacBook notch (invisible on the laptop
// screen, hidden on displays without a notch). When Jadoo hears, thinks, works, types, asks or
// answers, the island springs out of the notch with a living colour orb (reacting to the mic
// level), a live waveform, a rotating gradient rim and the words. While the screen agent is in
// control, a soft animated glow runs around the edge of the whole display, so it is always obvious
// when the AI is driving. A confirm card has Confirm / Cancel buttons; the task list sits below.

import AppKit
import SwiftUI

// MARK: - Model

final class IslandModel: ObservableObject {
    @Published var state = "idle"
    @Published var text = ""
    @Published var levels: [CGFloat] = Array(repeating: 0, count: 18)
    @Published var tasks: [TaskRow] = []
    @Published var since = Date()
    var hasNotch = true
    var notchWidth: CGFloat = 190
    var notchHeight: CGFloat = 32
    @Published var atBottom = false  // the layout flips when this changes
}

struct TaskRow: Identifiable, Equatable {
    let id: Int
    let state: String
    let text: String
    let result: String
    let secs: Int
}

enum Mood {
    static func colors(_ s: String) -> [Color] {
        switch s {
        case "listening": return [Color(red: 0.25, green: 0.65, blue: 1.0), Color(red: 0.45, green: 0.35, blue: 1.0), Color(red: 0.2, green: 0.9, blue: 0.95)]
        case "thinking": return [Color(red: 0.62, green: 0.38, blue: 1.0), Color(red: 1.0, green: 0.35, blue: 0.75), Color(red: 0.35, green: 0.4, blue: 1.0)]
        case "working": return [Color(red: 1.0, green: 0.55, blue: 0.2), Color(red: 1.0, green: 0.3, blue: 0.5), Color(red: 0.7, green: 0.35, blue: 1.0)]
        case "typing": return [Color(red: 0.2, green: 0.9, blue: 0.55), Color(red: 0.2, green: 0.75, blue: 0.9), Color(red: 0.55, green: 1.0, blue: 0.7)]
        case "confirming": return [Color(red: 1.0, green: 0.8, blue: 0.2), Color(red: 1.0, green: 0.5, blue: 0.2), Color(red: 1.0, green: 0.95, blue: 0.5)]
        case "reply": return [Color(red: 0.3, green: 0.9, blue: 0.85), Color(red: 0.4, green: 0.6, blue: 1.0), Color(red: 0.85, green: 0.6, blue: 1.0)]
        case "done": return [Color(red: 0.3, green: 0.95, blue: 0.5), Color(red: 0.2, green: 0.8, blue: 0.7), Color(red: 0.6, green: 1.0, blue: 0.6)]
        case "error": return [Color(red: 1.0, green: 0.3, blue: 0.3), Color(red: 1.0, green: 0.5, blue: 0.3), Color(red: 0.9, green: 0.2, blue: 0.5)]
        case "enrolling": return [Color(red: 1.0, green: 0.3, blue: 0.45), Color(red: 1.0, green: 0.55, blue: 0.6), Color(red: 0.8, green: 0.3, blue: 0.9)]
        default: return [Color.gray, Color.gray.opacity(0.7), Color.white.opacity(0.4)]
        }
    }

    static func title(_ s: String, since: Date) -> String {
        switch s {
        case "listening": return "LISTENING"
        case "thinking": return "THINKING"
        case "working": return "WORKING · \(Int(Date().timeIntervalSince(since)))s"
        case "typing": return "TYPING"
        case "confirming": return "NEEDS YOUR OK"
        case "reply": return "JADOO"
        case "done": return "DONE"
        case "error": return "COULDN'T DO IT"
        case "rejected": return "NOT YOUR VOICE"
        case "enrolling": return "LEARNING YOUR VOICE"
        default: return ""
        }
    }
}

// MARK: - Pieces

struct Orb: View {
    let colors: [Color]
    let level: CGFloat
    let fast: Bool
    var body: some View {
        TimelineView(.animation) { ctx in
            blobs(time: ctx.date.timeIntervalSinceReferenceDate * (fast ? 2.6 : 1.1))
        }
    }

    private func blob(_ i: Int, time: Double) -> some View {
        let phase: Double = time + Double(i) * 2.09
        let size: CGFloat = 20 + level * 12
        let reach: CGFloat = 5 + level * 4
        let dx: CGFloat = CGFloat(cos(phase)) * reach
        let dy: CGFloat = CGFloat(sin(phase * 1.3)) * reach
        return Circle()
            .fill(colors[i % colors.count])
            .frame(width: size, height: size)
            .offset(x: dx, y: dy)
            .blur(radius: 6)
            .blendMode(.screen)
    }

    private func blobs(time: Double) -> some View {
        let core: CGFloat = 5 + level * 5
        return ZStack {
            blob(0, time: time)
            blob(1, time: time)
            blob(2, time: time)
            Circle().fill(Color.white.opacity(0.85)).frame(width: core, height: core).blur(radius: 1.5)
        }
        .frame(width: 60, height: 60)          // room for the blur so it fades instead of clipping square
        .compositingGroup()
        .mask(RadialGradient(colors: [.white, .white, .clear], center: .center, startRadius: 4, endRadius: 30))
        .frame(width: 38, height: 38)
    }
}

struct Wave: View {
    let levels: [CGFloat]
    let colors: [Color]
    var body: some View {
        HStack(alignment: .center, spacing: 2.5) {
            ForEach(Array(levels.enumerated()), id: \.offset) { _, v in
                Capsule().frame(width: 3, height: max(3, 4 + v * 24))
            }
        }
        .foregroundStyle(LinearGradient(colors: colors, startPoint: .leading, endPoint: .trailing))
        .frame(height: 30)
        .animation(.easeOut(duration: 0.12), value: levels)
    }
}

struct Rim: View {
    let colors: [Color]
    let radius: CGFloat
    var body: some View {
        TimelineView(.animation) { ctx in
            let angle = ctx.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 4) / 4 * 360
            RoundedRectangle(cornerRadius: radius, style: .continuous)
                .strokeBorder(AngularGradient(colors: colors + [colors[0]], center: .center, angle: .degrees(angle)), lineWidth: 1.4)
        }
    }
}

// MARK: - Island

struct IslandView: View {
    @ObservedObject var m: IslandModel
    var onAnswer: (String) -> Void

    var expanded: Bool { m.state != "idle" && !(m.text.isEmpty && ["done", "reply", "rejected", "error"].contains(m.state)) }

    var body: some View {
        let colors = Mood.colors(m.state)
        let card = m.state == "confirming"
        let w: CGFloat = expanded ? (card ? 480 : 440) : m.notchWidth
        let h: CGFloat = expanded ? (card ? 112 : (m.text.count > 46 ? 78 : 62)) : m.notchHeight
        let capsule = ZStack {
            RoundedRectangle(cornerRadius: expanded ? 26 : m.notchHeight / 2, style: .continuous)
                .fill(Color.black)
                .shadow(color: colors[0].opacity(expanded ? 0.45 : 0), radius: 22, y: 6)
            if expanded {
                Rim(colors: colors, radius: 26).opacity(0.85)
                content(colors: colors, card: card)
                    .padding(.horizontal, 16)
                    .transition(.opacity.combined(with: .scale(scale: 0.92)))
            }
        }
        .frame(width: w, height: h)
        .opacity(expanded || m.hasNotch ? 1 : 0)
        .animation(.spring(response: 0.42, dampingFraction: 0.74), value: expanded)
        .animation(.spring(response: 0.42, dampingFraction: 0.8), value: m.state)
        let taskList = VStack(spacing: 5) { ForEach(m.tasks) { t in taskRow(t) } }
            .transition(.move(edge: m.atBottom ? .bottom : .top).combined(with: .opacity))
        VStack(spacing: 8) {
            if m.atBottom {  // at the bottom of the screen: tasks above the island, everything sits on the edge
                Spacer(minLength: 0)
                if !m.tasks.isEmpty { taskList }
                capsule
            } else {
                capsule
                if !m.tasks.isEmpty { taskList }
                Spacer(minLength: 0)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: m.atBottom ? .bottom : .top)
        .animation(.spring(response: 0.4, dampingFraction: 0.85), value: m.tasks)
    }

    @ViewBuilder
    private func content(colors: [Color], card: Bool) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 12) {
                Orb(colors: colors, level: m.levels.last ?? 0, fast: ["thinking", "working"].contains(m.state))
                VStack(alignment: .leading, spacing: 2) {
                    TimelineView(.periodic(from: .now, by: 1)) { _ in
                        Text(Mood.title(m.state, since: m.since))
                            .font(.system(size: 10.5, weight: .heavy, design: .rounded))
                            .tracking(1.4)
                            .foregroundStyle(LinearGradient(colors: colors, startPoint: .leading, endPoint: .trailing))
                    }
                    Text(m.text.isEmpty ? (m.state == "listening" ? "I'm listening…" : "…") : m.text)
                        .font(.system(size: 14, weight: .medium, design: .rounded))
                        .foregroundStyle(.white)
                        // a sentence to read aloud (asr recording) must be shown whole: on 14 Dec long
                        // sentences were cut at the line's edge and read only up to there
                        .lineLimit(m.state == "enrolling" ? 5 : 2)
                        .fixedSize(horizontal: false, vertical: m.state == "enrolling")
                        .contentTransition(.opacity)
                }
                Spacer(minLength: 4)
                trailing(colors: colors)
            }
            if card {
                HStack(spacing: 10) {
                    Spacer()
                    pill("Cancel", fill: Color.white.opacity(0.12), text: .white) { onAnswer("no") }
                    pill("Confirm", fill: colors[0], text: .black) { onAnswer("confirm") }
                }
            }
        }
    }

    @ViewBuilder
    private func trailing(colors: [Color]) -> some View {
        switch m.state {
        case "listening", "typing", "enrolling": Wave(levels: m.levels, colors: colors)
        case "done": Image(systemName: "checkmark.circle.fill").font(.system(size: 22)).foregroundStyle(colors[0])
        case "error": Image(systemName: "exclamationmark.circle.fill").font(.system(size: 22)).foregroundStyle(colors[0])
        case "working", "thinking": ProgressView().controlSize(.small).tint(colors[0])
        default: EmptyView()
        }
    }

    private func pill(_ title: String, fill: Color, text: Color, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title).font(.system(size: 12.5, weight: .semibold, design: .rounded))
                .padding(.horizontal, 16).padding(.vertical, 7)
                .background(Capsule().fill(fill)).foregroundStyle(text)
        }.buttonStyle(.plain)
    }

    private func taskRow(_ t: TaskRow) -> some View {
        let icon = ["queued": "clock", "running": "arrow.triangle.2.circlepath", "needs_confirm": "questionmark.circle",
                    "done": "checkmark.circle.fill", "failed": "xmark.circle.fill", "cancelled": "minus.circle"][t.state] ?? "circle"
        let tint: Color = ["done": .green, "failed": .red, "needs_confirm": .yellow, "running": .orange][t.state] ?? .gray
        return HStack(spacing: 8) {
            Image(systemName: icon).foregroundStyle(tint).font(.system(size: 12, weight: .semibold))
            Text("#\(t.id)  \(t.text)" + (t.result.isEmpty || ["running", "queued"].contains(t.state) ? "" : " — \(t.result)"))
                .font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(.white.opacity(0.92))
                .lineLimit(1)
            Spacer(minLength: 4)
            Text("\(t.secs)s").font(.system(size: 11, weight: .medium, design: .monospaced)).foregroundStyle(.white.opacity(0.55))
        }
        .padding(.horizontal, 12).padding(.vertical, 6)
        .frame(width: 420)
        .background(Capsule().fill(Color.black.opacity(0.88)))
    }
}

// MARK: - Edge glow (screen agent in control)

struct EdgeGlow: View {
    @ObservedObject var m: IslandModel
    var body: some View {
        TimelineView(.animation) { ctx in
            let t = ctx.date.timeIntervalSinceReferenceDate
            let angle = (t * 60).truncatingRemainder(dividingBy: 360)
            let colors = Mood.colors("working") + [Color(red: 0.3, green: 0.6, blue: 1.0)]
            ZStack {
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .strokeBorder(AngularGradient(colors: colors + [colors[0]], center: .center, angle: .degrees(angle)), lineWidth: 7)
                    .blur(radius: 10)
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .strokeBorder(AngularGradient(colors: colors + [colors[0]], center: .center, angle: .degrees(angle)), lineWidth: 2)
                    .opacity(0.8)
            }
            .opacity(m.state == "working" ? 0.55 + 0.25 * sin(t * 2) : 0)
            .animation(.easeInOut(duration: 0.5), value: m.state)
        }
        .allowsHitTesting(false)
    }
}

// MARK: - Controller (same API the listener already uses)

final class Overlay {
    let model = IslandModel()
    private let panel: NSPanel
    private let glow: NSPanel
    private var localUntil = Date.distantPast
    private var lastLevel = Date.distantPast
    private let size = NSSize(width: 560, height: 320)

    init() {
        panel = Overlay.makePanel(size: size, level: NSWindow.Level(rawValue: NSWindow.Level.statusBar.rawValue + 1))
        glow = Overlay.makePanel(size: .zero, level: .statusBar)
        glow.ignoresMouseEvents = true
        panel.ignoresMouseEvents = true
        let island = IslandView(m: model) { answer in Overlay.post(answer) }
        panel.contentView = NSHostingView(rootView: island)
        glow.contentView = NSHostingView(rootView: EdgeGlow(m: model))
        place()
        NotificationCenter.default.addObserver(forName: NSApplication.didChangeScreenParametersNotification,
                                               object: nil, queue: .main) { [weak self] _ in self?.place() }
        panel.orderFrontRegardless()
    }

    private static func makePanel(size: NSSize, level: NSWindow.Level) -> NSPanel {
        let p = NSPanel(contentRect: NSRect(origin: .zero, size: size), styleMask: [.borderless, .nonactivatingPanel],
                        backing: .buffered, defer: false)
        p.level = level
        p.isFloatingPanel = true
        p.hidesOnDeactivate = false
        p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        p.backgroundColor = .clear
        p.isOpaque = false
        p.hasShadow = false
        return p
    }

    /// The island lives on the built-in (notched) screen when idle, and on the screen with the
    /// mouse when something happens, so it appears where you are looking.
    /// "top" (the notch, default) or "bottom" ("Jadoo, move yourself to the bottom": out of the way
    /// of work at the top of the screen; shown only while Jadoo is busy, never as an idle capsule).
    private(set) var atBottom = false

    func position(_ where_: String) {
        let bottom = where_ == "bottom"
        if bottom == atBottom { return }
        DispatchQueue.main.async {
            self.atBottom = bottom
            self.model.atBottom = bottom
            self.place(active: self.model.state != "idle")
        }
    }

    private func place(active: Bool = false) {
        let screens = NSScreen.screens
        let notched = screens.first(where: { $0.safeAreaInsets.top > 0 })
        let mouse = NSEvent.mouseLocation
        let target = active ? (screens.first(where: { $0.frame.contains(mouse) }) ?? notched ?? screens[0]) : (notched ?? screens[0])
        model.hasNotch = target.safeAreaInsets.top > 0 && !atBottom
        if model.hasNotch, let l = target.auxiliaryTopLeftArea, let r = target.auxiliaryTopRightArea {
            model.notchWidth = max(120, r.minX - l.maxX) + 4
            model.notchHeight = target.safeAreaInsets.top
        }
        let f = target.frame
        let y = atBottom ? target.visibleFrame.minY + 6 : f.maxY - size.height  // bottom: just above the Dock
        panel.setFrame(NSRect(x: f.midX - size.width / 2, y: y, width: size.width, height: size.height), display: true)
        glow.setFrame(f, display: true)
    }

    var frame: NSRect { panel.frame }

    /// state: idle | listening | thinking | working | typing | confirming | reply | done | rejected | error | enrolling
    func set(_ state: String, _ text: String, local: Bool = false) {
        DispatchQueue.main.async {
            if !local && Date() < self.localUntil { return }
            if local { self.localUntil = Date().addingTimeInterval(1.2) }
            let wasIdle = self.model.state == "idle"
            if state != self.model.state { self.model.since = Date() }
            if wasIdle && state != "idle" { self.place(active: true) }
            if state == "idle" && !wasIdle { DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { if self.model.state == "idle" { self.place() } } }
            self.model.state = state
            self.model.text = text
            self.panel.ignoresMouseEvents = state != "confirming"
            if state == "working" { self.glow.orderFrontRegardless() } else { self.glow.orderOut(nil) }
        }
    }

    /// Microphone level 0…1 (called from the audio tap; throttled to ~25 fps)
    func level(_ v: Float) {
        guard Date().timeIntervalSince(lastLevel) > 0.04 else { return }
        lastLevel = Date()
        DispatchQueue.main.async {
            var l = self.model.levels
            l.removeFirst()
            l.append(CGFloat(min(1, sqrt(Double(v)) * 2.2)))
            self.model.levels = l
        }
    }

    func tasks(_ rows: [[String: Any]]) {
        let parsed = rows.compactMap { r -> TaskRow? in
            guard let id = r["id"] as? Int else { return nil }
            return TaskRow(id: id, state: r["state"] as? String ?? "", text: r["text"] as? String ?? "",
                           result: r["result"] as? String ?? "", secs: r["secs"] as? Int ?? 0)
        }
        DispatchQueue.main.async { if parsed != self.model.tasks { self.model.tasks = parsed } }
    }

    /// Confirm / Cancel buttons: sent as typed answers (a click is the owner at the keyboard).
    static func post(_ answer: String) {
        let home = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".jadoo")
        guard let tok = try? String(contentsOf: home.appendingPathComponent("token"), encoding: .utf8) else { return }
        var req = URLRequest(url: URL(string: "http://127.0.0.1:\(ProcessInfo.processInfo.environment["JADOO_PORT"] ?? "47823")/utterance")!)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue(tok.trimmingCharacters(in: .whitespacesAndNewlines), forHTTPHeaderField: "X-Jadoo-Token")
        req.httpBody = try? JSONSerialization.data(withJSONObject: ["text": "Jadoo " + answer, "source": "text"])
        URLSession.shared.dataTask(with: req).resume()
    }
}
