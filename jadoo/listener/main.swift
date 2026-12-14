// Jadoo listener: menu-bar app that hears "Jadoo …" and hands it to the brain service.
//
// - Apple on-device speech recognition (nothing leaves the Mac to transcribe).
// - Cuts speech into utterances (1.2 s of no new words = end), saves each utterance's audio
//   to a temp WAV so the brain can check the voice is the owner's (stage 3), then deletes it.
// - Sends an utterance to the brain only if it starts with something like "Jadoo", or always
//   while the brain says we are in typing mode.
// - Menu bar: 🎙 listening, ⌨️ typing mode, ⏸ paused. Menu: Pause/Resume, Open log, Quit.
//
// Build: ../setup/build-listener.sh (swiftc + ad-hoc signed .app with microphone and
// speech-recognition usage descriptions).

import AppKit
import ApplicationServices
import Carbon
import AVFoundation
import Speech

let brainURL = URL(string: "http://127.0.0.1:\(ProcessInfo.processInfo.environment["JADOO_PORT"] ?? "47823")/utterance")!
let home = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".jadoo")
let silenceToEnd: TimeInterval = 0.8
// Loose pre-filter ("Jadoo" anywhere in the phrase); the brain does the exact wake-word check.
let wakeHint = try! NSRegularExpression(pattern: #"\b(?:ja+\s?d(?:o+|u+|ue|ew)|judo)\b"#, options: [.caseInsensitive])

func log(_ s: String) {
    let line = "\(ISO8601DateFormatter().string(from: Date())) listener: \(s)\n"
    FileHandle.standardError.write(line.data(using: .utf8)!)
    let f = home.appendingPathComponent("listener.log")
    if let h = try? FileHandle(forWritingTo: f) { h.seekToEndOfFile(); h.write(line.data(using: .utf8)!); try? h.close() }
    else { try? line.data(using: .utf8)!.write(to: f) }
}

// Like Siri: when "Jadoo" is heard, turn the Mac's volume down so music or a video doesn't drown
// out the rest of the command; put it back the moment the phrase ends (before the command runs).
final class Ducker {
    private var saved: Int?
    private func run(_ s: String) -> NSAppleEventDescriptor? { NSAppleScript(source: s)?.executeAndReturnError(nil) }
    func duck() {
        guard saved == nil, let v = run("output volume of (get volume settings)")?.int32Value, v > 15 else { return }
        saved = Int(v)
        _ = run("set volume output volume \(max(5, Int(v) / 5))")
    }
    func restore() {
        guard let v = saved else { return }
        saved = nil
        _ = run("set volume output volume \(v)")
    }
}
let ducker = Ducker()

// Task list shown just above the floating bar: one line per running / queued / just-finished task.
final class TaskList {
    private let panel: NSPanel
    private let label = NSTextField(wrappingLabelWithString: "")
    private var last = ""

    init() {
        panel = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 380, height: 40),
                        styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.level = .statusBar
        panel.hidesOnDeactivate = false
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        panel.backgroundColor = .clear
        panel.isOpaque = false
        panel.hasShadow = true
        panel.ignoresMouseEvents = true
        let fx = NSVisualEffectView(frame: panel.contentView!.bounds)
        fx.material = .hudWindow
        fx.state = .active
        fx.blendingMode = .behindWindow
        fx.appearance = NSAppearance(named: .vibrantDark)
        fx.wantsLayer = true
        fx.layer?.cornerRadius = 14
        fx.layer?.masksToBounds = true
        fx.autoresizingMask = [.width, .height]
        label.font = .monospacedDigitSystemFont(ofSize: 12, weight: .regular)
        label.textColor = .white
        fx.addSubview(label)
        panel.contentView = fx
    }

    /// rows from the brain's /health "tasks"; anchor = the floating bar's frame
    func show(_ rows: [[String: Any]], above anchor: NSRect) {
        DispatchQueue.main.async {
            let icons = ["queued": "◌", "running": "⏳", "needs_confirm": "❓", "done": "✓", "failed": "✗", "cancelled": "–"]
            let lines = rows.map { r -> String in
                let st = r["state"] as? String ?? ""
                let secs = r["secs"] as? Int ?? 0
                var line = "\(icons[st] ?? "•")  #\(r["id"] ?? "")  \(r["text"] as? String ?? "")"
                if let res = r["result"] as? String, !res.isEmpty, !["running", "queued"].contains(st) { line += " — " + res }
                return line + "  \(secs)s"
            }
            let text = lines.joined(separator: "\n")
            if text.isEmpty { self.panel.orderOut(nil); self.last = ""; return }
            if text == self.last && self.panel.isVisible { return }
            self.last = text
            self.label.stringValue = text
            let width: CGFloat = 400
            let height = CGFloat(lines.count) * 34 + 14
            self.label.frame = NSRect(x: 14, y: 7, width: width - 28, height: height - 14)
            self.label.maximumNumberOfLines = lines.count * 2
            self.panel.setFrame(NSRect(x: anchor.midX - width / 2, y: anchor.maxY + 8, width: width, height: height), display: true)
            self.panel.orderFrontRegardless()
        }
    }
}
var taskList: TaskList?

// Floating Jadoo bar: a small see-through pill above every window (and full-screen apps) showing
// what Jadoo is doing. Idle = a dim dot; drag it anywhere.
final class Overlay {
    private let panel: NSPanel
    private let dot = NSView(frame: NSRect(x: 12, y: 12, width: 12, height: 12))
    private let label = NSTextField(labelWithString: "")
    private var localUntil = Date.distantPast   // listener-side states win briefly over polled ones
    private var current = ""
    private let wide: CGFloat = 380, high: CGFloat = 36

    init() {
        panel = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 36, height: 36),
                        styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.level = .statusBar
        panel.isFloatingPanel = true
        panel.hidesOnDeactivate = false
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        panel.backgroundColor = .clear
        panel.isOpaque = false
        panel.hasShadow = true
        panel.isMovableByWindowBackground = true
        let fx = NSVisualEffectView(frame: NSRect(x: 0, y: 0, width: 36, height: 36))
        fx.material = .hudWindow
        fx.appearance = NSAppearance(named: .vibrantDark)  // readable white text on any background
        fx.state = .active
        fx.blendingMode = .behindWindow
        fx.wantsLayer = true
        fx.layer?.cornerRadius = 18
        fx.layer?.masksToBounds = true
        fx.autoresizingMask = [.width, .height]
        dot.wantsLayer = true
        dot.layer?.cornerRadius = 6
        label.frame = NSRect(x: 32, y: 9, width: wide - 44, height: 18)
        label.font = .systemFont(ofSize: 13, weight: .medium)
        label.textColor = .white
        label.lineBreakMode = .byTruncatingTail
        label.maximumNumberOfLines = 2
        label.cell?.wraps = true
        label.isHidden = true
        fx.addSubview(dot)
        fx.addSubview(label)
        panel.contentView = fx
        place(width: 36)
        set("idle", "")
        panel.orderFrontRegardless()
    }

    private var height: CGFloat = 36

    private func place(width: CGFloat) {
        let screen = NSScreen.screens.first(where: { $0.frame.contains(panel.frame.origin) }) ?? NSScreen.main ?? NSScreen.screens[0]
        let vf = screen.visibleFrame
        let centreX = panel.frame.width > 0 && panel.frame.origin.x != 0 ? panel.frame.midX : vf.midX
        let y = panel.frame.origin.y != 0 ? panel.frame.origin.y : vf.minY + 14
        panel.setFrame(NSRect(x: centreX - width / 2, y: y, width: width, height: height), display: true, animate: true)
        label.frame = NSRect(x: 32, y: (height - (height > 40 ? 36 : 18)) / 2, width: width - 44, height: height > 40 ? 36 : 18)
        dot.frame.origin.y = (height - 12) / 2
    }

    var frame: NSRect { panel.frame }

    /// state: idle | listening | thinking | working | typing | confirming | reply | done | rejected | error | enrolling
    func set(_ state: String, _ text: String, local: Bool = false) {
        DispatchQueue.main.async {
            if !local && Date() < self.localUntil { return }
            if local { self.localUntil = Date().addingTimeInterval(1.2) }
            let colors: [String: NSColor] = ["idle": .systemGray, "listening": .systemBlue, "thinking": .systemPurple,
                "working": .systemOrange, "typing": .systemGreen, "confirming": .systemYellow, "reply": .systemTeal,
                "done": .systemGreen, "rejected": .systemGray, "error": .systemRed, "enrolling": .systemRed]
            self.dot.layer?.backgroundColor = (colors[state] ?? .systemGray).cgColor
            let shown: String = {
                switch state {
                case "thinking": return text.isEmpty ? "Thinking…" : "Thinking… " + text
                case "working": return "Working: " + text
                case "done": return "Done" + (text.isEmpty ? "" : ": " + text)
                case "listening": return text.isEmpty ? "Listening…" : text
                default: return text
                }
            }()
            self.label.stringValue = shown
            let idle = state == "idle" || shown.isEmpty
            self.label.isHidden = idle
            self.panel.alphaValue = idle ? 0.55 : 1.0
            let twoLines = !idle && shown.count > 48
            self.height = twoLines ? 54 : 36
            (self.panel.contentView as? NSVisualEffectView)?.layer?.cornerRadius = twoLines ? 16 : 18
            if state + shown != self.current { self.place(width: idle ? 36 : self.wide) }
            self.current = state + shown
            self.dot.layer?.removeAllAnimations()
            if ["listening", "thinking", "working"].contains(state) {
                let a = CABasicAnimation(keyPath: "opacity")
                a.fromValue = 1.0; a.toValue = 0.3; a.duration = 0.6; a.autoreverses = true; a.repeatCount = .infinity
                self.dot.layer?.add(a, forKey: "pulse")
            }
        }
    }
}
var overlay: Overlay?  // created in applicationDidFinishLaunching (needs the app running)

final class Listener: NSObject {
    private let engine = AVAudioEngine()
    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-IN")) ?? SFSpeechRecognizer()!
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var transcript = ""
    private var chimed = false   // played the "heard you" sound for this utterance
    // After "Jadoo" (or "Jadoo, Paradev") and a pause, the next phrase continues the command.
    private var armedPrefix = ""
    private var armedUntil = Date.distantPast
    // Audio of the last phrase sent, and of a bare "Jadoo" that armed us: the voice check then runs
    // on "Jadoo" + the command together (2-3 s of speech) instead of a half-second "Slack".
    private var lastSentAudio: [AVAudioPCMBuffer] = []
    private var armedAudio: [AVAudioPCMBuffer] = []
    private var lastChange = Date()
    private var taskStarted = Date()
    private var buffers: [AVAudioPCMBuffer] = []
    private var format: AVAudioFormat?
    private let q = DispatchQueue(label: "jadoo.listener")
    private var timer: DispatchSourceTimer?
    private var peak: Float = 0
    private var lastLevelLog = Date()
    var mode = "command" { didSet { DispatchQueue.main.async { self.onMode?(self.mode) } } }
    var paused = false
    var onMode: ((String) -> Void)?
    // Push-to-talk (hold ⌃⌥Space): everything said while holding is for Jadoo, no wake word
    // needed, and letting go sends it at once instead of waiting for silence.
    private var pttActive = false
    private var pttUtterance = false

    func pttDown() {
        overlay?.set("listening", "Listening…", local: true)
        q.async {
            guard !self.paused, !self.pttActive else { return }
            self.pttActive = true
            self.newTask()           // start the phrase fresh at the key press
            self.pttUtterance = true
            self.chimed = true
            DispatchQueue.main.async { NSSound(named: "Pop")?.play(); ducker.duck() }
        }
    }

    func pttUp() {
        q.asyncAfter(deadline: .now() + 0.35) {  // let the last words arrive
            guard self.pttActive else { return }
            self.pttActive = false
            self.finish()
        }
    }

    func start() {
        SFSpeechRecognizer.requestAuthorization { status in
            guard status == .authorized else { log("speech recognition not authorised (\(status.rawValue))"); return }
            AVCaptureDevice.requestAccess(for: .audio) { ok in
                guard ok else { log("microphone not authorised"); return }
                self.q.async { self.startEngine() }
            }
        }
    }

    private func startEngine() {
        let input = engine.inputNode
        let fmt = input.outputFormat(forBus: 0)
        format = fmt
        input.installTap(onBus: 0, bufferSize: 2048, format: fmt) { [weak self] buf, _ in
            guard let self = self, !self.paused else { return }
            self.request?.append(buf)
            if let ch = buf.floatChannelData?[0] {
                var m: Float = 0
                for i in 0..<Int(buf.frameLength) { m = max(m, abs(ch[i])) }
                self.q.async { self.peak = max(self.peak, m) }
            }
            if let copy = buf.copy() as? AVAudioPCMBuffer { self.q.async { self.buffers.append(copy) } }
        }
        do { try engine.start() } catch { log("audio engine failed: \(error)"); return }
        newTask()
        let t = DispatchSource.makeTimerSource(queue: q)
        t.schedule(deadline: .now() + 0.2, repeating: 0.2)
        var n = 0
        t.setEventHandler { [weak self] in
            self?.tick()
            n += 1
            if n % 3 == 0 { self?.pollMode() }  // every 0.6 s: the agent can change mode on its own
        }
        t.resume()
        timer = t
        log("listening (on-device: \(recognizer.supportsOnDeviceRecognition), locale \(recognizer.locale.identifier), input \(fmt))")
    }

    private func newTask() {
        task?.cancel()
        request?.endAudio()
        let req = SFSpeechAudioBufferRecognitionRequest()
        req.shouldReportPartialResults = true
        if recognizer.supportsOnDeviceRecognition { req.requiresOnDeviceRecognition = true }
        req.contextualStrings = ["Jadoo", "Hey Jadoo", "Paradev", "Chrome", "Slack", "Cursor", "monitor", "laptop"]
        request = req
        transcript = ""
        chimed = false
        buffers = []
        taskStarted = Date()
        lastChange = Date()
        task = recognizer.recognitionTask(with: req) { [weak self] result, error in
            guard let self = self else { return }
            self.q.async {
                if let r = result {
                    let text = r.bestTranscription.formattedString
                    if text != self.transcript { self.transcript = text; self.lastChange = Date() }
                    if self.chimed || self.pttActive || (self.mode == "command" && Date() < self.armedUntil) {
                        overlay?.set("listening", text, local: true)
                    }
                    // Chime as soon as "Jadoo" is recognised, while the person is still talking.
                    if !self.chimed, self.mode == "command",
                       wakeHint.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) != nil {
                        self.chimed = true
                        DispatchQueue.main.async { NSSound(named: "Pop")?.play(); ducker.duck() }
                    }
                    if r.isFinal { self.finish() }
                } else if let e = error {
                    let ns = e as NSError
                    if ns.code != 216 && ns.code != 301 && ns.code != 1110 { log("recognition error \(ns.domain) \(ns.code): \(ns.localizedDescription)") }
                    if Date().timeIntervalSince(self.taskStarted) > 1 { self.newTask() }
                }
            }
        }
    }

    // Runs on q every 0.2 s.
    private func tick() {
        if paused { return }
        if Date().timeIntervalSince(lastLevelLog) > 10 {
            if peak < 0.001 { log("warning: no microphone input in the last 10 s") }
            peak = 0; lastLevelLog = Date()
        }
        let quiet = Date().timeIntervalSince(lastChange)
        if pttActive { return }  // holding the key: the release ends the phrase, not a pause
        if !transcript.isEmpty && quiet >= silenceToEnd { finish(); return }
        // Recognition tasks are limited to about a minute; recycle idle ones early.
        if transcript.isEmpty && Date().timeIntervalSince(taskStarted) > 50 { newTask() }
    }

    private func finish() {
        DispatchQueue.main.async { ducker.restore() }
        let text = transcript.trimmingCharacters(in: .whitespaces)
        let audio = buffers
        let fromPtt = pttUtterance
        pttUtterance = false
        newTask()
        guard !text.isEmpty else { return }
        let range = NSRange(text.startIndex..., in: text)
        var wake = wakeHint.firstMatch(in: text, range: range) != nil
        var outText = text
        if fromPtt, !wake, mode == "command" {
            outText = "Jadoo " + text
            wake = true
        }
        var voiceAudio = audio
        if !wake, mode == "command", Date() < armedUntil {
            outText = armedPrefix + " " + text
            wake = true
            voiceAudio = armedAudio + audio
        }
        armedUntil = .distantPast
        armedAudio = []
        guard wake || ["typing", "enrolling", "confirming"].contains(mode) else { return }  // not for Jadoo: never stored or sent
        lastSentAudio = voiceAudio
        let wav = writeWav(voiceAudio)
        send(text: outText, wav: wav)
    }

    private func pollMode() {
        guard let token = try? String(contentsOf: home.appendingPathComponent("token"), encoding: .utf8) else { return }
        var req = URLRequest(url: URL(string: brainURL.absoluteString.replacingOccurrences(of: "/utterance", with: "/health"))!)
        req.setValue(token.trimmingCharacters(in: .whitespacesAndNewlines), forHTTPHeaderField: "X-Jadoo-Token")
        req.timeoutInterval = 1
        URLSession.shared.dataTask(with: req) { data, _, _ in
            guard let data = data, let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let m = obj["mode"] as? String else { return }
            let listen = obj["listen"] as? Double ?? 0
            if let rows = obj["tasks"] as? [[String: Any]] {
                DispatchQueue.main.async { if let f = overlay?.frame { taskList?.show(rows, above: f) } }
            }
            if let st = obj["status"] as? [String: Any], let s = st["state"] as? String {
                let txt = st["text"] as? String ?? ""
                if s == "idle" && listen > 0 && m == "command" { overlay?.set("listening", "Listening… (no need to say Jadoo)") }
                else { overlay?.set(s, txt) }
            }
            self.q.async {
                if m != self.mode { self.mode = m }
                // a follow-up window opened by the brain on its own (e.g. after the screen agent finished)
                if listen > 0, m == "command", self.armedUntil < Date().addingTimeInterval(listen - 1) {
                    self.armedPrefix = "Jadoo"; self.armedUntil = Date().addingTimeInterval(listen); self.armedAudio = []
                }
            }
        }.resume()
    }

    private func writeWav(_ bufs: [AVAudioPCMBuffer]) -> URL? {
        guard let fmt = format, !bufs.isEmpty else { return nil }
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("jadoo-\(UUID().uuidString).wav")
        do {
            let file = try AVAudioFile(forWriting: url, settings: fmt.settings, commonFormat: fmt.commonFormat, interleaved: fmt.isInterleaved)
            for b in bufs { try file.write(from: b) }
            return url
        } catch { log("wav write failed: \(error)"); return nil }
    }

    private func send(text: String, wav: URL?) {
        guard let token = try? String(contentsOf: home.appendingPathComponent("token"), encoding: .utf8)
            .trimmingCharacters(in: .whitespacesAndNewlines) else { log("no token; is the brain running?"); return }
        var req = URLRequest(url: brainURL)
        req.httpMethod = "POST"
        req.timeoutInterval = 60
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue(token, forHTTPHeaderField: "X-Jadoo-Token")
        var body: [String: Any] = ["text": text, "source": "voice"]
        if let w = wav { body["audio"] = w.path }
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)
        log("heard: \(text)")
        if mode == "command" { overlay?.set("thinking", "", local: true) }
        URLSession.shared.dataTask(with: req) { data, _, error in
            if let w = wav { try? FileManager.default.removeItem(at: w) }
            guard let data = data, let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                log("brain unreachable: \(error?.localizedDescription ?? "bad reply")"); return
            }
            if let kept = obj["kept"] as? Bool {  // enrollment: one sound per recorded sentence
                DispatchQueue.main.async { NSSound(named: kept ? "Tink" : "Funk")?.play() }
            }
            if let m = obj["mode"] as? String { self.q.async { self.mode = m } }
            if let secs = obj["followup"] as? Double {  // keep listening without "Jadoo"; never borrow audio
                self.q.async { self.armedPrefix = "Jadoo"; self.armedUntil = Date().addingTimeInterval(secs); self.armedAudio = [] }
            }
            if let arm = obj["arm"] as? String {
                self.q.async {
                    self.armedPrefix = arm.isEmpty ? "Jadoo" : "Jadoo " + arm
                    self.armedUntil = Date().addingTimeInterval(6)
                    self.armedAudio = self.lastSentAudio
                }
            }
            if (obj["handled"] as? Bool) == true, (obj["ok"] as? Bool) == false {
                DispatchQueue.main.async { NSSound(named: "Basso")?.play() }
            }
        }.resume()
    }
}

// Starts brain/server.py (and restarts it if it exits), so the brain runs as part of Jadoo.app:
// one app to grant Accessibility/Automation to, one thing to start at login.
final class BrainSupervisor {
    private var proc: Process?
    private var stopping = false
    // Jadoo.app lives in <repo>/jadoo/build/, the brain in <repo>/jadoo/brain/.
    private let jadooDir = Bundle.main.bundleURL.deletingLastPathComponent().deletingLastPathComponent()

    func start() {
        // A brain left over from an earlier Jadoo would run old code under the wrong app's
        // permissions: replace it with our own child.
        if brainAlreadyRunning() {
            let k = Process()
            k.executableURL = URL(fileURLWithPath: "/usr/bin/pkill")
            k.arguments = ["-f", "jadoo/brain/server.py"]
            try? k.run(); k.waitUntilExit()
            log("replaced a leftover brain")
            Thread.sleep(forTimeInterval: 1)
        }
        let python = jadooDir.appendingPathComponent(".venv/bin/python")
        let server = jadooDir.appendingPathComponent("brain/server.py")
        let p = Process()
        p.executableURL = FileManager.default.isExecutableFile(atPath: python.path) ? python : URL(fileURLWithPath: "/usr/bin/python3")
        p.arguments = [server.path]
        p.currentDirectoryURL = server.deletingLastPathComponent()
        var env = ProcessInfo.processInfo.environment
        let h = FileManager.default.homeDirectoryForCurrentUser.path
        // `claude` (Claude Code CLI) must be findable: common install locations first.
        env["PATH"] = ["\(h)/.local/bin", "\(h)/.paradev/bin", "\(h)/.claude/local", "/opt/homebrew/bin", "/usr/local/bin",
                       "/usr/bin", "/bin", "/usr/sbin", "/sbin", env["PATH"] ?? ""].joined(separator: ":")
        p.environment = env
        let logURL = home.appendingPathComponent("brain.out")
        FileManager.default.createFile(atPath: logURL.path, contents: nil)
        if let h = try? FileHandle(forWritingTo: logURL) { p.standardOutput = h; p.standardError = h }
        p.terminationHandler = { [weak self] _ in
            guard let self = self, !self.stopping else { return }
            log("brain exited; restarting in 2 s")
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) { self.start() }
        }
        do { try p.run(); proc = p; log("brain started (pid \(p.processIdentifier))") }
        catch { log("could not start brain: \(error)") }
    }

    func stop() { stopping = true; proc?.terminate() }

    private func brainAlreadyRunning() -> Bool {
        guard let tok = try? String(contentsOf: home.appendingPathComponent("token"), encoding: .utf8) else { return false }
        var req = URLRequest(url: URL(string: brainURL.absoluteString.replacingOccurrences(of: "/utterance", with: "/health"))!)
        req.setValue(tok.trimmingCharacters(in: .whitespacesAndNewlines), forHTTPHeaderField: "X-Jadoo-Token")
        req.timeoutInterval = 1
        let sem = DispatchSemaphore(value: 0)
        var ok = false
        URLSession.shared.dataTask(with: req) { _, resp, _ in ok = (resp as? HTTPURLResponse)?.statusCode == 200; sem.signal() }.resume()
        _ = sem.wait(timeout: .now() + 2)
        return ok
    }
}

// ⌃⌥Space as a global hot key (Carbon: gives both press and release, and consumes the keys).
var pttListener: Listener?
func installPushToTalk(_ l: Listener) {
    pttListener = l
    var ref: EventHotKeyRef?
    let id = EventHotKeyID(signature: OSType(0x4A44_4F4F), id: 1)  // 'JDOO'
    RegisterEventHotKey(UInt32(kVK_Space), UInt32(controlKey | optionKey), id, GetApplicationEventTarget(), 0, &ref)
    var types = [EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed)),
                 EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyReleased))]
    InstallEventHandler(GetApplicationEventTarget(), { _, event, _ in
        if GetEventKind(event) == UInt32(kEventHotKeyPressed) { pttListener?.pttDown() } else { pttListener?.pttUp() }
        return noErr
    }, 2, &types, nil, nil)
    log("push-to-talk: hold ⌃⌥Space")
}

final class App: NSObject, NSApplicationDelegate {
    let listener = Listener()
    let brain = BrainSupervisor()
    var item: NSStatusItem!
    var pauseItem: NSMenuItem!

    func applicationDidFinishLaunching(_ n: Notification) {
        try? FileManager.default.createDirectory(at: home, withIntermediateDirectories: true)
        overlay = Overlay()
        taskList = TaskList()
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.title = "🎙"
        let menu = NSMenu()
        menu.addItem(NSMenuItem(title: "Jadoo — say “Jadoo, …” or hold ⌃⌥Space", action: nil, keyEquivalent: ""))
        menu.addItem(.separator())
        pauseItem = NSMenuItem(title: "Pause listening", action: #selector(togglePause), keyEquivalent: "")
        pauseItem.target = self
        menu.addItem(pauseItem)
        let logItem = NSMenuItem(title: "Open log", action: #selector(openLog), keyEquivalent: "")
        logItem.target = self
        menu.addItem(logItem)
        menu.addItem(.separator())
        menu.addItem(NSMenuItem(title: "Quit Jadoo", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"))
        item.menu = menu
        listener.onMode = { [weak self] m in self?.refresh(mode: m) }
        // Ask macOS whether Jadoo may use Accessibility (prompts once if not), and log the answer.
        let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        log("accessibility trusted: \(AXIsProcessTrustedWithOptions(opts)) (bundle \(Bundle.main.bundleIdentifier ?? "?"), path \(Bundle.main.bundlePath))")
        brain.start()
        listener.start()
        installPushToTalk(listener)
        // Electron apps (Slack, Spotify, VS Code, Cursor…) hide their page content from
        // accessibility clients unless asked. Ask every app as it comes to the front, so the
        // brain's screen snapshot and the screen agent can see inside them. Other apps ignore it.
        let expose: (NSRunningApplication) -> Void = { app in
            let el = AXUIElementCreateApplication(app.processIdentifier)
            AXUIElementSetAttributeValue(el, "AXManualAccessibility" as CFString, kCFBooleanTrue)
        }
        if let front = NSWorkspace.shared.frontmostApplication { expose(front) }
        NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didActivateApplicationNotification,
                                                          object: nil, queue: .main) { note in
            if let app = note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication { expose(app) }
        }
    }

    func applicationWillTerminate(_ n: Notification) { brain.stop() }

    func refresh(mode: String) {
        let icons = ["typing": "⌨️", "enrolling": "⏺", "agent": "🤖", "confirming": "❓"]
        item.button?.title = listener.paused ? "⏸" : (icons[mode] ?? "🎙")
    }

    @objc func togglePause() {
        listener.paused.toggle()
        pauseItem.title = listener.paused ? "Resume listening" : "Pause listening"
        refresh(mode: listener.mode)
    }

    @objc func openLog() {
        NSWorkspace.shared.open(home.appendingPathComponent("jadoo.log"))
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
