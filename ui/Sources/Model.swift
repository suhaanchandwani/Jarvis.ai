import SwiftUI

enum JState: String {
    case idle, listening, transcribing, thinking, speaking

    var activityLabel: String { self == .idle ? "Ready" : rawValue.capitalized }
}

final class Model: ObservableObject {
    static let spring = Animation.spring(response: 0.48, dampingFraction: 0.86)

    @Published var isPresented = false
    @Published var state: JState = .idle
    @Published var micDevice = ""
    @Published var micDevices: [String] = []
    @Published var micPreference = ""
    @Published var micMessage = ""
    @Published var micLevel = 0.0
    @Published var lastHeard = ""
    @Published var recapRows = [[String:String]]()
    @Published var micStatus = "Starting microphone"
    @Published var focusActive = false
    @Published var level: Double = 0
    @Published var input = ""
    @Published var userText = ""
    @Published var replyText = ""
    @Published var hasExchange = false
    @Published var focusRequest = 0
    @Published var timerEnds: Date?
    @Published var timerDuration: TimeInterval = 0
    @Published var timerFinished = false
    @Published var timerLabel = "Timer"
    @Published var fx = ""
    @Published var eggTaps = 0
    @Published var notchOpen = false
    @Published var llmName = "qwen2.5:7b"
    @Published var whisperName = "mlx-community/whisper-small.en-mlx"
    @Published var voiceName = "Kokoro bm_fable"
    @Published var imageURL = ""
    @Published var imageCaption = ""

    var send: (([String: Any]) -> Void)?

    var busy: Bool { state == .thinking || state == .transcribing || state == .speaking }
    var waiting: Bool { state == .thinking || state == .transcribing }
    var timerLive: Bool {
        guard let end = timerEnds else { return false }
        return end.timeIntervalSinceNow > 0
    }

    init() {
        let t = UserDefaults.standard.double(forKey: "jarvis.timerEnds")
        if t > Date().timeIntervalSince1970 {
            timerEnds = Date(timeIntervalSince1970: t)
            timerDuration = UserDefaults.standard.double(forKey: "jarvis.timerDuration")
            timerLabel = UserDefaults.standard.string(forKey: "jarvis.timerLabel") ?? "Timer"
        }
    }

    func setLevel(_ v: Double) {
        level = level * 0.45 + v * 0.55
    }

    func submit() {
        ask(input)
        input = ""
    }

    func ask(_ raw: String) {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        if busy || state == .listening { send?(["type": "cancel"]) }
        withAnimation(Model.spring) {
            userText = text
            replyText = ""
            hasExchange = true
            state = .thinking
        }
        send?(["type": "ask", "text": text])
    }

    func startTalking() {
        guard state != .listening else { return }
        if busy { send?(["type": "cancel"]) }
        withAnimation(.easeOut(duration: 0.15)) { state = .listening }
        send?(["type": "ptt", "down": true])
    }

    func stopTalking() {
        send?(["type": "ptt", "down": false])
    }

    func toggleTalking() {
        state == .listening ? stopTalking() : startTalking()
    }

    func cancel() {
        send?(["type": "cancel"])
        withAnimation(.easeOut(duration: 0.15)) { state = .idle }
        level = 0
    }

    func reset() {
        recapRows.removeAll()
        hasExchange = false
        userText = ""
        replyText = ""
        input = ""
        level = 0
        imageURL = ""
        imageCaption = ""
        // Timer survives hide / Esc — do not clear timerEnds.
    }

    static func timerDeadline(endsUnix: Double, seconds: Double, now: Date = .now) -> Date? {
        if endsUnix > 0 {
            let deadline = Date(timeIntervalSince1970: endsUnix)
            return deadline > now ? deadline : nil
        }
        return seconds > 0 ? now.addingTimeInterval(seconds) : nil
    }

    func setTimer(ends: Date?, label: String, duration: TimeInterval) {
        timerDuration = duration
        timerLabel = label.isEmpty ? "Timer" : label
        timerEnds = ends
        if let ends, ends.timeIntervalSinceNow > 0 {
            UserDefaults.standard.set(ends.timeIntervalSince1970, forKey: "jarvis.timerEnds")
            UserDefaults.standard.set(timerLabel, forKey: "jarvis.timerLabel")
            UserDefaults.standard.set(duration, forKey: "jarvis.timerDuration")
        } else {
            UserDefaults.standard.removeObject(forKey: "jarvis.timerEnds")
            UserDefaults.standard.removeObject(forKey: "jarvis.timerDuration")
        }
    }

    func burst(_ name: String, hold: Double = 2.4) {
        fx = name
        DispatchQueue.main.asyncAfter(deadline: .now() + hold) { [weak self] in
            if self?.fx == name { self?.fx = "" }
        }
    }

    func tapLogo() {
        eggTaps += 1
        if eggTaps == 7 {
            burst("glitter")
        }
    }
}
