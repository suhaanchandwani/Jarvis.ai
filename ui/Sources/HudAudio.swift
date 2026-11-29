import AVFoundation
import Foundation

/// Short original interface tones. Digital, metallic, and brief — the HUD, not a soundtrack.
final class HudAudio {
    static let shared = HudAudio()

    enum Cue {
        case boot, deploy, open, listen, think, ack
    }

    private var players: [AVAudioPlayer] = []
    private let queue = DispatchQueue(label: "jarvis.hud")

    func play(_ cue: Cue) {
        queue.async { [weak self] in
            let data = Self.wav(Self.tones(cue))
            DispatchQueue.main.async {
                guard let self, let player = try? AVAudioPlayer(data: data) else { return }
                player.volume = cue == .boot ? 0.18 : 0.16
                player.prepareToPlay()
                player.play()
                self.players.removeAll { !$0.isPlaying }
                self.players.append(player)
            }
        }
    }

    private struct Tone {
        var freq: Double
        var start: Double
        var dur: Double
        var gain: Double
        var slide: Double = 0
    }

    private static func tones(_ cue: Cue) -> (Double, [Tone]) {
        switch cue {
        case .boot:
            return (0.62, [
                Tone(freq: 196, start: 0, dur: 0.55, gain: 0.35, slide: 420),
                Tone(freq: 784, start: 0.18, dur: 0.16, gain: 0.22),
                Tone(freq: 1175, start: 0.32, dur: 0.18, gain: 0.16),
            ])
        case .deploy:
            return (0.16, [
                Tone(freq: 1480, start: 0, dur: 0.045, gain: 0.45),
                Tone(freq: 2200, start: 0.06, dur: 0.07, gain: 0.28, slide: 400),
            ])
        case .open:
            return (0.42, [
                Tone(freq: 523, start: 0.00, dur: 0.11, gain: 0.30),
                Tone(freq: 659, start: 0.09, dur: 0.11, gain: 0.26),
                Tone(freq: 784, start: 0.18, dur: 0.16, gain: 0.22),
            ])
        case .listen:
            return (0.09, [Tone(freq: 880, start: 0, dur: 0.07, gain: 0.34)])
        case .think:
            return (0.28, [
                Tone(freq: 660, start: 0.00, dur: 0.04, gain: 0.22),
                Tone(freq: 880, start: 0.10, dur: 0.04, gain: 0.18),
                Tone(freq: 660, start: 0.20, dur: 0.04, gain: 0.14),
            ])
        case .ack:
            return (0.22, [
                Tone(freq: 988, start: 0, dur: 0.08, gain: 0.26),
                Tone(freq: 740, start: 0.08, dur: 0.12, gain: 0.20),
            ])
        }
    }

    private static func wav(_ spec: (Double, [Tone])) -> Data {
        let rate = 44100
        let (length, tones) = spec
        let n = Int(length * Double(rate))
        var pcm = [Int16](repeating: 0, count: n)
        for tone in tones {
            let a0 = Int(tone.start * Double(rate))
            let a1 = min(n, a0 + Int(tone.dur * Double(rate)))
            let span = max(1, a1 - a0)
            for i in a0..<a1 {
                let u = Double(i - a0) / Double(span)
                let env = sin(u * .pi)
                let f = tone.freq + tone.slide * u
                let s = sin(2 * .pi * f * Double(i) / Double(rate))
                let mixed = Double(pcm[i]) + s * env * tone.gain * 32000
                pcm[i] = Int16(max(-32000, min(32000, mixed)))
            }
        }
        var data = Data()
        func u32(_ v: UInt32) { var x = v.littleEndian; data.append(Data(bytes: &x, count: 4)) }
        func u16(_ v: UInt16) { var x = v.littleEndian; data.append(Data(bytes: &x, count: 2)) }
        let bytes = n * 2
        data.append(contentsOf: [0x52, 0x49, 0x46, 0x46])
        u32(UInt32(36 + bytes))
        data.append(contentsOf: [0x57, 0x41, 0x56, 0x45, 0x66, 0x6D, 0x74, 0x20])
        u32(16)
        u16(1)
        u16(1)
        u32(UInt32(rate))
        u32(UInt32(rate * 2))
        u16(2)
        u16(16)
        data.append(contentsOf: [0x64, 0x61, 0x74, 0x61])
        u32(UInt32(bytes))
        pcm.withUnsafeBytes { data.append(contentsOf: $0) }
        return data
    }
}
