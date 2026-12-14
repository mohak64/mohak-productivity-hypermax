// apple_asr: transcribe WAV files with Apple's two on-device recognisers, for the ASR benchmark.
//   apple_asr locales                       -> locales SpeechTranscriber (macOS 26) supports
//   apple_asr <sf|st> <locale> <file.wav>…  -> one JSON line per file: {"file","text","seconds"}
// sf = SFSpeechRecognizer (what Jadoo uses today), st = SpeechAnalyzer + SpeechTranscriber (macOS 26).
import AVFoundation
import Foundation
import Speech

func emit(_ file: String, _ text: String, _ secs: Double, _ err: String? = nil) {
    var o: [String: Any] = ["file": file, "text": text, "seconds": (secs * 1000).rounded() / 1000]
    if let e = err { o["error"] = e }
    let d = try! JSONSerialization.data(withJSONObject: o)
    print(String(data: d, encoding: .utf8)!)
    fflush(stdout)
}

func authorise() async {
    if SFSpeechRecognizer.authorizationStatus() == .authorized { return }
    await withCheckedContinuation { c in SFSpeechRecognizer.requestAuthorization { _ in c.resume() } }
}

func sf(_ locale: String, _ path: String) async {
    guard let rec = SFSpeechRecognizer(locale: Locale(identifier: locale)), rec.supportsOnDeviceRecognition else {
        emit(path, "", 0, "on-device SFSpeechRecognizer unavailable for \(locale)"); return
    }
    let req = SFSpeechURLRecognitionRequest(url: URL(fileURLWithPath: path))
    req.requiresOnDeviceRecognition = true
    req.contextualStrings = ["Jadoo", "Paradev", "Slack", "Cursor", "Chrome", "monitor", "laptop"]  // same hints as the listener
    let t0 = Date()
    let text: String = await withCheckedContinuation { c in
        var done = false
        rec.recognitionTask(with: req) { r, e in
            if done { return }
            if let r = r, r.isFinal { done = true; c.resume(returning: r.bestTranscription.formattedString) }
            else if e != nil { done = true; c.resume(returning: "") }
        }
    }
    emit(path, text, Date().timeIntervalSince(t0))
}

@available(macOS 26.0, *)
func st(_ locale: String, _ path: String) async {
    do {
        let tr = SpeechTranscriber(locale: Locale(identifier: locale), transcriptionOptions: [],
                                   reportingOptions: [], attributeOptions: [])
        if let inst = try await AssetInventory.assetInstallationRequest(supporting: [tr]) {
            try await inst.downloadAndInstall()  // one-time model download
        }
        let analyzer = SpeechAnalyzer(modules: [tr])
        let file = try AVAudioFile(forReading: URL(fileURLWithPath: path))
        let t0 = Date()
        async let collected: String = tr.results.reduce("") { $0 + String($1.text.characters) }
        if let last = try await analyzer.analyzeSequence(from: file) {
            try await analyzer.finalizeAndFinish(through: last)
        } else {
            await analyzer.cancelAndFinishNow()
        }
        let text = try await collected
        emit(path, text.trimmingCharacters(in: .whitespaces), Date().timeIntervalSince(t0))
    } catch {
        emit(path, "", 0, "\(error)")
    }
}

let args = Array(CommandLine.arguments.dropFirst())
let sema = DispatchSemaphore(value: 0)
Task {
    if args.first == "locales" {
        if #available(macOS 26.0, *) {
            let l = await SpeechTranscriber.supportedLocales.map { $0.identifier(.bcp47) }.sorted()
            print(l.joined(separator: " "))
        }
    } else if args.count >= 3 {
        if args[0] == "sf" { await authorise() }  // SpeechAnalyzer (st) doesn't need the SFSpeech grant
        for f in args[2...] {
            if args[0] == "sf" { await sf(args[1], f) }
            else if #available(macOS 26.0, *) { await st(args[1], f) }
        }
    } else {
        print("usage: apple_asr locales | apple_asr <sf|st> <locale> <file.wav>...")
    }
    sema.signal()
}
sema.wait()
