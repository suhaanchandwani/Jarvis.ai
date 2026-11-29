import SwiftUI

/// Glass menu that drops out of the Mac notch (or the top-centre on screens without one).
struct NotchMenu: View {
    @ObservedObject var model: Model
    var onOpen: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            Capsule()
                .fill(Color.white.opacity(model.notchOpen ? 0.0 : 0.22))
                .frame(width: model.notchOpen ? 36 : 72, height: model.notchOpen ? 4 : 6)
                .padding(.top, 6)
                .padding(.bottom, model.notchOpen ? 10 : 8)

            if model.notchOpen {
                VStack(alignment: .leading, spacing: 14) {
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text("Jarvis")
                            .font(jarvisWord(16, .semibold))
                            .tracking(1.6)
                        Spacer(minLength: 8)
                        Text(model.state.rawValue.uppercased())
                            .font(sfw(8.5, .medium))
                            .tracking(1.4)
                            .foregroundStyle(.white.opacity(0.42))
                    }

                    VStack(spacing: 8) {
                        infoRow("Brain", prettyLLM(model.llmName))
                        infoRow("Listen", prettyWhisper(model.whisperName))
                        infoRow("Voice", prettyVoice(model.voiceName))
                    }

                    Button(action: onOpen) {
                        Text("Open")
                            .font(sf(12, .medium))
                            .foregroundStyle(.white.opacity(0.9))
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 8)
                            .liquidGlass(corner: 10, stroke: 0.14)
                    }
                    .buttonStyle(.plain)
                    .focusable(false)
                }
                .padding(.horizontal, 16)
                .padding(.bottom, 16)
                .transition(.opacity.combined(with: .move(edge: .top)))
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .liquidGlass(corner: 22, stroke: model.notchOpen ? 0.16 : 0.08, lit: model.notchOpen)
        .animation(Model.spring, value: model.notchOpen)
    }

    private func infoRow(_ label: String, _ value: String) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(label)
                .font(sfw(9, .medium))
                .tracking(1.3)
                .textCase(.uppercase)
                .foregroundStyle(.white.opacity(0.4))
                .frame(width: 56, alignment: .leading)
            Text(value)
                .font(sf(13, .medium))
                .foregroundStyle(.white.opacity(0.92))
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 8)
        .liquidGlass(corner: 10, stroke: 0.08)
    }
}

func prettyLLM(_ raw: String) -> String {
    if raw.lowercased().contains("qwen") || raw.isEmpty {
        return "Qwen 2.5 · 7B"
    }
    return raw
}

func prettyWhisper(_ raw: String) -> String {
    let t = raw.lowercased()
    if t.contains("whisper-small") { return "Whisper Small · English" }
    if t.contains("whisper-base") { return "Whisper Base · MLX" }
    if t.contains("whisper") { return raw.split(separator: "/").last.map(String.init) ?? raw }
    return raw.isEmpty ? "Whisper" : raw
}

func prettyVoice(_ raw: String) -> String {
    let t = raw.replacingOccurrences(of: "_", with: " ")
    if t.lowercased().contains("kokoro") {
        let voice = t.split(separator: " ").last.map(String.init)?.capitalized ?? "Fable"
        return "Kokoro · \(voice)"
    }
    return t.isEmpty ? "Kokoro · Fable" : t
}
