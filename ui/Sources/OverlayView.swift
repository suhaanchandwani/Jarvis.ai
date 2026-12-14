import SwiftUI
import AppKit

// MARK: - SF Pro Typography Engine (Full Downloaded Suite)

/// Resolves downloaded SF Pro PostScript names with automatic fallback so no weight ever drops to Helvetica.
func ps(_ candidates: [String], size: CGFloat, weight: Font.Weight = .regular, design: Font.Design = .default, width: Font.Width? = nil) -> Font {
    for name in candidates {
        if NSFont(name: name, size: size) != nil {
            return .custom(name, size: size)
        }
    }
    var base = Font.system(size: size, weight: weight, design: design)
    if let width {
        base = base.width(width)
    }
    return base
}

/// 1. SF Pro Text — Tuned for high-legibility body copy, prompts, and UI controls.
func sf(_ size: CGFloat, _ weight: Font.Weight = .regular) -> Font {
    switch weight {
    case .black, .heavy:
        return ps(["SFProText-Heavy", "SFPro-Heavy"], size: size, weight: .heavy)
    case .bold:
        return ps(["SFProText-Bold", "SFPro-Bold"], size: size, weight: .bold)
    case .semibold:
        return ps(["SFProText-Semibold", "SFPro-Semibold"], size: size, weight: .semibold)
    case .medium:
        return ps(["SFProText-Medium", "SFPro-Medium"], size: size, weight: .medium)
    case .light:
        return ps(["SFProText-Light", "SFPro-Light"], size: size, weight: .light)
    default:
        return ps(["SFProText-Regular", "SFPro-Regular"], size: size, weight: .regular)
    }
}

/// 2. SF Pro Display — Optical cut for hero headers, large titles, and prominent callouts.
func sfd(_ size: CGFloat, _ weight: Font.Weight = .regular) -> Font {
    switch weight {
    case .black, .heavy:
        return ps(["SFProDisplay-Heavy", "SFPro-Heavy"], size: size, weight: .heavy)
    case .bold:
        return ps(["SFProDisplay-Bold", "SFPro-Bold"], size: size, weight: .bold)
    case .semibold:
        return ps(["SFProDisplay-Semibold", "SFPro-Semibold"], size: size, weight: .semibold)
    case .medium:
        return ps(["SFProDisplay-Medium", "SFPro-Medium"], size: size, weight: .medium)
    case .light:
        return ps(["SFProDisplay-Light", "SFPro-Light"], size: size, weight: .light)
    case .ultraLight, .thin:
        return ps(["SFProDisplay-Ultralight", "SFProDisplay-Thin", "SFPro-Ultralight"], size: size, weight: .ultraLight)
    default:
        return ps(["SFProDisplay-Regular", "SFPro-Regular"], size: size, weight: .regular)
    }
}

/// 3. SF Pro Rounded — Friendly, tactile geometry for action chips, user quotes, and keycaps.
func sfr(_ size: CGFloat, _ weight: Font.Weight = .regular) -> Font {
    switch weight {
    case .bold:
        return ps(["SFProRounded-Bold"], size: size, weight: .bold, design: .rounded)
    case .semibold:
        return ps(["SFProRounded-Semibold"], size: size, weight: .semibold, design: .rounded)
    case .medium:
        return ps(["SFProRounded-Medium"], size: size, weight: .medium, design: .rounded)
    case .light:
        return ps(["SFProRounded-Light"], size: size, weight: .light, design: .rounded)
    default:
        return ps(["SFProRounded-Regular"], size: size, weight: .regular, design: .rounded)
    }
}

/// 4. SF Pro Expanded (Wide) — Architectural wide cut for the Jarvis identity & primary headers.
func sfw(_ size: CGFloat, _ weight: Font.Weight = .regular) -> Font {
    switch weight {
    case .black, .heavy:
        return ps(["SFPro-ExpandedHeavy", "SFProExpanded-Heavy"], size: size, weight: .heavy, width: .expanded)
    case .bold:
        return ps(["SFPro-ExpandedBold", "SFProExpanded-Bold"], size: size, weight: .bold, width: .expanded)
    case .semibold:
        return ps(["SFPro-ExpandedSemibold", "SFProExpanded-Semibold"], size: size, weight: .semibold, width: .expanded)
    case .medium:
        return ps(["SFPro-ExpandedMedium", "SFProExpanded-Medium"], size: size, weight: .medium, width: .expanded)
    case .light:
        return ps(["SFPro-ExpandedLight", "SFProExpanded-Light"], size: size, weight: .light, width: .expanded)
    case .thin:
        return ps(["SFPro-ExpandedThin", "SFProExpanded-Thin"], size: size, weight: .thin, width: .expanded)
    case .ultraLight:
        return ps(["SFPro-ExpandedUltralight", "SFProExpanded-Ultralight"], size: size, weight: .ultraLight, width: .expanded)
    default:
        return ps(["SFPro-ExpandedRegular", "SFProExpanded-Regular"], size: size, weight: .regular, width: .expanded)
    }
}

/// 5. SF Pro Condensed — High-density technical cut for HUD status badges and micro-labels.
func sfc(_ size: CGFloat, _ weight: Font.Weight = .medium) -> Font {
    switch weight {
    case .bold:
        return ps(["SFPro-CondensedBold", "SFProCondensed-Bold"], size: size, weight: .bold, width: .condensed)
    case .semibold:
        return ps(["SFPro-CondensedSemibold", "SFProCondensed-Semibold"], size: size, weight: .semibold, width: .condensed)
    case .medium:
        return ps(["SFPro-CondensedMedium", "SFProCondensed-Medium"], size: size, weight: .medium, width: .condensed)
    default:
        return ps(["SFPro-CondensedRegular", "SFProCondensed-Regular"], size: size, weight: .regular, width: .condensed)
    }
}

/// 6. SF Mono — Precision tabular numerals for clocks, timers, and telemetry.
func sfm(_ size: CGFloat, _ weight: Font.Weight = .medium) -> Font {
    switch weight {
    case .bold, .semibold:
        return ps(["SFMono-Semibold", "SFMono-Bold"], size: size, weight: .semibold, design: .monospaced).monospacedDigit()
    case .medium:
        return ps(["SFMono-Medium"], size: size, weight: .medium, design: .monospaced).monospacedDigit()
    default:
        return ps(["SFMono-Regular"], size: size, weight: .regular, design: .monospaced).monospacedDigit()
    }
}

/// Every visible “Jarvis” word uses SF Pro Expanded Thin.
func jarvisWord(_ size: CGFloat, _ weight: Font.Weight = .thin) -> Font {
    sfw(size, .thin)
}

// MARK: - Palette & Surface Tokens

enum Metal {
    static let platinum = Color(red: 0.94, green: 0.96, blue: 0.99)
    static let silver = Color(red: 0.82, green: 0.85, blue: 0.90)
    static let steel = Color(red: 0.58, green: 0.62, blue: 0.69)
    static let obsidian = Color(red: 0.06, green: 0.07, blue: 0.09)
    static let iceGlow = Color(red: 0.68, green: 0.84, blue: 1.00)

    static let titleGradient = LinearGradient(
        colors: [
            Color.white,
            Color(red: 0.88, green: 0.91, blue: 0.96),
            Color(red: 0.74, green: 0.78, blue: 0.85)
        ],
        startPoint: .top,
        endPoint: .bottom
    )
}

// MARK: - Root Overlay

struct OverlayView: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject var model: Model
    var onDismiss: () -> Void
    @FocusState private var focused: Bool

    var body: some View {
        GeometryReader { geo in
            let showing = !model.imageURL.isEmpty
            let islandW = min(showing ? 1080 : 540, geo.size.width * 0.88)
            let pictureH = showing ? min(640, max(360, geo.size.height * 0.62)) : 0

            ZStack {
                // Subtle vignette backdrop
                RadialGradient(
                    colors: [
                        Color.black.opacity(0.14),
                        Color.black.opacity(0.34)
                    ],
                    center: .center,
                    startRadius: 80,
                    endRadius: max(geo.size.width, geo.size.height) * 0.75
                )
                .ignoresSafeArea()
                .contentShape(Rectangle())
                .onTapGesture { onDismiss() }

                if model.fx == "glitter" {
                    QuietSparkle()
                        .allowsHitTesting(false)
                }

                Island(model: model, focused: $focused, pictureHeight: pictureH)
                    .frame(width: islandW)
                    .scaleEffect(model.isPresented || reduceMotion ? 1 : 0.94)
                    .offset(y: model.isPresented || reduceMotion ? 0 : -8)
                    .blur(radius: model.isPresented || reduceMotion ? 0 : 3)
                    .animation(reduceMotion ? .easeOut(duration: 0.15) :
                               .spring(response: 0.32, dampingFraction: 0.82), value: model.isPresented)
                    .rotation3DEffect(
                        .degrees(model.fx == "roll" ? 360 : 0),
                        axis: (x: 1, y: 0.12, z: 0)
                    )
                    .animation(.easeInOut(duration: 0.8), value: model.fx == "roll")
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .center)
            }
            .opacity(model.isPresented ? 1 : 0)
            .allowsHitTesting(model.isPresented)
            .animation(.easeOut(duration: 0.18), value: model.isPresented)
        }
        .onExitCommand(perform: onDismiss)
        .onChange(of: model.focusRequest) { _, _ in
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.03) { focused = true }
        }
    }
}

private struct QuietSparkle: View {
    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 24)) { tl in
            let t = tl.date.timeIntervalSinceReferenceDate
            ZStack {
                ForEach(0..<10, id: \.self) { i in
                    let a = t * 0.35 + Double(i) * 0.72
                    let scale = 0.65 + 0.35 * sin(t * 1.8 + Double(i))
                    Circle()
                        .fill(Color.white.opacity(0.24 * scale))
                        .frame(width: 3.2, height: 3.2)
                        .blur(radius: 0.3)
                        .offset(x: cos(a) * 86, y: sin(a * 0.9) * 42)
                }
            }
        }
    }
}

// MARK: - Main Island Container

private struct Island: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject var model: Model
    var focused: FocusState<Bool>.Binding
    var pictureHeight: CGFloat = 0

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Header(model: model)

            InputPill(model: model, focused: focused)

            if model.hasExchange {
                ResultCard(model: model, pictureHeight: pictureHeight)
                    .clipped()
                    .transition(reduceMotion ? .opacity : .opacity.combined(with: .move(edge: .top)))
            } else {
                SuggestionRow(model: model)
                    .transition(.opacity)
            }

            Hint(timerOn: model.timerLive)
        }
        .padding(14)
        .background {
            RoundedRectangle(cornerRadius: 26, style: .continuous)
                .fill(.ultraThinMaterial)
                .overlay {
                    RoundedRectangle(cornerRadius: 26, style: .continuous)
                        .fill(Color.black.opacity(0.62))
                }
        }
        .overlay {
            RoundedRectangle(cornerRadius: 26, style: .continuous)
                .strokeBorder(
                    LinearGradient(colors: [.white.opacity(0.25), .white.opacity(0.05)],
                                   startPoint: .top, endPoint: .bottom),
                    lineWidth: 0.5
                )
                .allowsHitTesting(false)
        }
        .shadow(color: .black.opacity(0.4), radius: 24, y: 12)
        .animation(reduceMotion ? nil : .spring(response: 0.38, dampingFraction: 0.86), value: model.hasExchange)
        .animation(reduceMotion ? nil : .spring(response: 0.38, dampingFraction: 0.86), value: model.replyText)
        .animation(reduceMotion ? nil : .spring(response: 0.38, dampingFraction: 0.86), value: model.timerLive)
    }
}

private struct Header: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject var model: Model

    private var caption: String {
        switch model.state {
        case .idle: return "Ready"
        case .listening: return "Listening"
        case .transcribing: return "Transcribing"
        case .thinking: return "Thinking"
        case .speaking: return "Speaking"
        }
    }

    private var statusColor: Color {
        switch model.state {
        case .idle: return .green
        case .listening: return .cyan
        case .thinking, .transcribing: return .orange
        case .speaking: return Metal.platinum
        }
    }

    var body: some View {
        HStack(spacing: 13) {
            Logo(size: 36, lineWidth: 0.6, state: model.state, level: model.level)
                .onTapGesture { model.tapLogo() }

            VStack(alignment: .leading, spacing: 3) {
                HStack(alignment: .firstTextBaseline, spacing: 9) {
                    Text("Jarvis")
                        .font(jarvisWord(22))
                        .tracking(2.4)
                        .foregroundStyle(Metal.titleGradient)
                        .shadow(color: .white.opacity(0.12), radius: 8, y: 1)

                    // Precision Condensed HUD Status Pill
                    HStack(spacing: 5) {
                        TimelineView(.animation(minimumInterval: 1 / 30,
                                                 paused: reduceMotion || !model.waiting)) { timeline in
                            let pulse = reduceMotion || !model.waiting ? 1 :
                                1.125 + 0.125 * sin(timeline.date.timeIntervalSinceReferenceDate * 5)
                            Circle().fill(statusColor)
                                .frame(width: 4.5, height: 4.5)
                                .scaleEffect(pulse)
                        }
                        .frame(width: 6, height: 6)

                        Text(caption)
                            .font(sfc(10, .semibold))
                            .tracking(1.9)
                            .textCase(.uppercase)
                            .foregroundStyle(.white.opacity(model.state == .idle ? 0.52 : 0.88))
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 2.5)
                    .background(Color.white.opacity(0.08), in: Capsule())
                    .animation(reduceMotion ? nil : .easeInOut(duration: 0.2), value: model.state)
                }

                Text("LOCAL NEURAL CORE")
                    .font(sfc(8.5, .medium))
                    .tracking(2.4)
                    .foregroundStyle(.white.opacity(0.26))
            }

            Spacer(minLength: 8)

            TimerBadge(model: model)
            LiveClock()

            if model.state == .listening || model.state == .speaking {
                Bars(
                    level: model.state == .listening ? model.level : 0.48,
                    mode: model.state == .listening ? .mic : .speaker
                )
                .frame(width: 56, height: 26)
            } else if model.waiting {
                OrbitSpinner()
            }
        }
    }
}

private struct LiveClock: View {
    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { tl in
            Text(tl.date.formatted(.dateTime.hour().minute()).uppercased())
                .font(sfm(11.5, .medium))
                .tracking(0.5)
                .foregroundStyle(.white.opacity(0.52))
                .fixedSize()
                .help("Current system time")
        }
    }
}

private struct TimerBadge: View {
    @ObservedObject var model: Model

    var body: some View {
        if let end = model.timerEnds, end.timeIntervalSinceNow > 0 {
            TimelineView(.periodic(from: .now, by: 0.2)) { tl in
                let left = max(0, end.timeIntervalSince(tl.date))
                HStack(spacing: 5.5) {
                    Image(systemName: "timer")
                        .font(sf(10, .semibold))
                        .foregroundStyle(Metal.silver)
                    Text(clock(left))
                        .font(sfm(12, .semibold))
                        .tracking(0.4)
                }
                .foregroundStyle(.white.opacity(0.94))
                .padding(.horizontal, 10)
                .padding(.vertical, 5)
                .background(Color.white.opacity(0.09), in: Capsule())
                .help("\(model.timerLabel) — keeps running if you hit Esc")
            }
        }
    }

    private func clock(_ t: TimeInterval) -> String {
        let s = Int(t.rounded(.up))
        let h = s / 3600, m = (s % 3600) / 60, sec = s % 60
        if h > 0 { return String(format: "%d:%02d:%02d", h, m, sec) }
        return String(format: "%d:%02d", m, sec)
    }
}

struct ActivityPopover: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject var model: Model
    var onOpen: () -> Void
    var onLockdown: () -> Void
    var onFocus: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 9) {
                Image(systemName: "waveform.circle")
                    .font(sf(18, .medium))
                Text("Jarvis")
                    .font(jarvisWord(15, .medium))
                Spacer()
                Text(model.state == .idle ? "Running" : model.state.activityLabel)
                    .font(sfr(11, .medium))
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(.white.opacity(0.1), in: Capsule())
            }
            ProgressView(value: model.micStatus == "Microphone ready" ? model.micLevel : 0)
                .progressViewStyle(.linear)
                .animation(reduceMotion ? nil : .easeOut(duration: 0.12), value: model.micLevel)
                .accessibilityLabel("Microphone input level")
            Text(model.micStatus == "Microphone ready" && !model.micDevice.isEmpty ? model.micDevice : model.micStatus)
                .font(sf(11, .medium))
                .foregroundStyle(.secondary)
            Menu {
                Button {
                    model.send?(["type": "mic_select", "device": ""])
                } label: {
                    if model.micPreference.isEmpty { Label("System Default", systemImage: "checkmark") }
                    else { Text("System Default") }
                }
                ForEach(model.micDevices, id: \.self) { device in
                    Button {
                        model.send?(["type": "mic_select", "device": device])
                    } label: {
                        if model.micPreference == device { Label(device, systemImage: "checkmark") }
                        else { Text(device) }
                    }
                }
            } label: {
                Label("Select Microphone", systemImage: "mic")
            }
            .font(sf(11, .medium))
            Text(!model.micMessage.isEmpty ? model.micMessage :
                 model.lastHeard.isEmpty ? "Waiting for a spoken command" : "Heard “\(model.lastHeard)”")
                .font(sfr(11)).foregroundStyle(.secondary).lineLimit(1)
                .help(model.micMessage.isEmpty ? model.lastHeard : model.micMessage)
            if let end = model.timerEnds {
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    let remaining = end.timeIntervalSince(context.date)
                    if remaining > 0 {
                        HStack {
                            Label(model.timerLabel, systemImage: "timer")
                                .font(sf(12, .medium))
                                .lineLimit(1)
                            Spacer()
                            Text(clock(remaining))
                                .font(sfm(13, .semibold))
                        }
                        .padding(9)
                        .background(.white.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
                    }
                }
            }
            action("Open Jarvis", symbol: "arrow.up.right", onOpen)
            HStack(spacing: 8) {
                action("Lockdown", symbol: "lock.fill", onLockdown)
                action(model.focusActive ? "End Focus" : "Focus Mode", symbol: "moon.fill", onFocus)
            }
        }
        .padding(14)
        .frame(width: 254)
        .foregroundStyle(.white)
        .background(Color(red: 0.09, green: 0.10, blue: 0.13), in: RoundedRectangle(cornerRadius: 15))
        .overlay { RoundedRectangle(cornerRadius: 15).strokeBorder(.white.opacity(0.15)) }
        .preferredColorScheme(.dark)
    }

    private func action(_ title: String, symbol: String, _ perform: @escaping () -> Void) -> some View {
        Button(action: perform) {
            Label(title, systemImage: symbol)
                .font(sfr(11, .medium))
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 8)
                .padding(.vertical, 7)
                .background(.white.opacity(0.1), in: RoundedRectangle(cornerRadius: 7))
        }
        .buttonStyle(.plain)
    }

    private func clock(_ t: TimeInterval) -> String {
        let s = Int(t.rounded(.up))
        let h = s / 3600, m = (s % 3600) / 60, sec = s % 60
        if h > 0 { return String(format: "%d:%02d:%02d", h, m, sec) }
        return String(format: "%d:%02d", m, sec)
    }
}

private struct Logo: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var epoch = Date.now
    @State private var angle = 0.0

    private func speed(_ state: JState) -> Double {
        switch state {
        case .thinking, .transcribing: return 95
        case .speaking, .listening: return 48
        case .idle: return 16
        }
    }

    var size: CGFloat
    var lineWidth: CGFloat
    var state: JState
    var level: Double

    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 60, paused: reduceMotion)) { tl in
            let t = reduceMotion ? 0 : tl.date.timeIntervalSinceReferenceDate
            let breathe = 1.0 + 0.022 * sin(t * 2.0)
            let busy = state == .thinking || state == .transcribing
            let glow = state == .listening ? 0.22 + level * 0.28 : (state == .speaking ? 0.16 : 0.07)

            ZStack {
                // Outer precision telemetry ring
                Circle()
                    .stroke(Color.white.opacity(0.14), style: StrokeStyle(lineWidth: 0.8, dash: [2, 4]))
                    .frame(width: size + 10, height: size + 10)
                    .rotationEffect(.degrees(t * 12))

                // Machined squircle chassis
                RoundedRectangle(cornerRadius: size * 0.29, style: .continuous)
                    .fill(
                        LinearGradient(
                            colors: [
                                Color.white.opacity(0.16),
                                Color.white.opacity(0.05),
                                Color.black.opacity(0.18)
                            ],
                            startPoint: .topLeading,
                            endPoint: .bottomTrailing
                        )
                    )

                RoundedRectangle(cornerRadius: size * 0.29, style: .continuous)
                    .strokeBorder(
                        LinearGradient(
                            colors: [
                                Color.white.opacity(0.82),
                                Metal.steel.opacity(0.55),
                                Color.white.opacity(0.32)
                            ],
                            startPoint: .topLeading,
                            endPoint: .bottomTrailing
                        ),
                        lineWidth: lineWidth
                    )

                // Inner iris ring
                Circle()
                    .stroke(Color.white.opacity(0.24), lineWidth: 0.75)
                    .frame(width: size * 0.54, height: size * 0.54)

                // Core singular point
                Circle()
                    .fill(
                        RadialGradient(
                            colors: [.white, Metal.silver.opacity(0.85)],
                            center: .center,
                            startRadius: 0,
                            endRadius: size * 0.12
                        )
                    )
                    .frame(width: size * 0.20, height: size * 0.20)
                    .scaleEffect(state == .listening ? 1 + level * 0.48 : (busy ? 1 + 0.10 * sin(t * 3.4) : 1))
                    .shadow(color: .white.opacity(0.6), radius: 4)

                // Sweeping orbital arc
                Circle()
                    .trim(from: 0, to: busy || state == .speaking || state == .listening ? 0.26 : 0.14)
                    .stroke(
                        LinearGradient(
                            colors: [.white.opacity(0.75), .white.opacity(0.1)],
                            startPoint: .leading,
                            endPoint: .trailing
                        ),
                        style: StrokeStyle(lineWidth: 1.25, lineCap: .round)
                    )
                    .frame(width: size + 8, height: size + 8)
                    .rotationEffect(.degrees(reduceMotion ? 0 : angle + tl.date.timeIntervalSince(epoch) * speed(state)))
            }
            .frame(width: size, height: size)
            .animation(reduceMotion ? nil : .smooth(duration: 0.35), value: state)
            .scaleEffect(breathe)
            .shadow(color: .white.opacity(glow), radius: 11)
        }
        .onChange(of: state) { oldState, _ in
            let now = Date.now
            angle = (angle + now.timeIntervalSince(epoch) * speed(oldState)).truncatingRemainder(dividingBy: 360)
            epoch = now
        }
    }
}

// MARK: - Command Input Pill

private struct InputPill: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject var model: Model
    var focused: FocusState<Bool>.Binding

    private var listening: Bool { model.state == .listening }

    private var placeholder: String {
        switch model.state {
        case .idle: return "Ask Jarvis anything…"
        case .listening: return "Listening…"
        case .transcribing: return "Processing voice…"
        case .thinking: return "Thinking…"
        case .speaking: return "Speaking…"
        }
    }

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "sparkles")
                .font(sf(13, .medium))
                .foregroundStyle(
                    LinearGradient(
                        colors: [.white.opacity(0.75), Metal.steel.opacity(0.55)],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    )
                )

            ZStack(alignment: .leading) {
                if model.input.isEmpty {
                    PromptPlaceholder(state: model.state, fallback: placeholder)
                        .id(model.state)
                        .transition(.opacity)
                        .allowsHitTesting(false)
                }

                TextField("", text: $model.input)
                    .textFieldStyle(.plain)
                    .font(sfd(17, .regular))
                    .tracking(-0.15)
                    .foregroundStyle(.white.opacity(0.97))
                    .focused(focused)
                    .onKeyPress(.return) {
                        model.submit()
                        return .handled
                    }
                    .onKeyPress(.space) { .ignored }
            }

            if !model.input.isEmpty {
                Button(action: { model.submit() }) {
                    Image(systemName: "arrow.up")
                        .font(sf(11.5, .bold))
                        .foregroundStyle(.black.opacity(0.85))
                        .frame(width: 26, height: 26)
                        .background(
                            Circle()
                                .fill(Metal.titleGradient)
                        )
                }
                .buttonStyle(.plain)
                .focusable(false)
                .transition(.scale.combined(with: .opacity))
            }

            Button(action: { model.toggleTalking() }) {
                ZStack {
                    if listening {
                        HStack(spacing: 2.5) {
                            ForEach(Array([0.52, 1.0, 0.76, 0.42].enumerated()), id: \.offset) { _, weight in
                                Capsule().fill(Color.cyan.opacity(0.9))
                                    .frame(width: 2.5, height: 3 + 15 * min(1, max(0, model.level)) * weight)
                            }
                        }
                        .animation(reduceMotion ? nil : .interactiveSpring(response: 0.15, dampingFraction: 0.7),
                                   value: model.level)
                        .transition(.opacity)
                    } else {
                        Image(systemName: "mic.fill")
                            .font(sf(13, .semibold))
                            .foregroundStyle(.white.opacity(0.72))
                            .transition(.opacity)
                    }
                }
                .frame(width: 34, height: 34)
                .background(listening ? Color.cyan.opacity(0.14) : .white.opacity(0.07), in: Circle())
            }
            .buttonStyle(.plain)
            .focusable(false)
            .help("Hold ⌥ Space to talk")
        }
        .padding(.leading, 16)
        .padding(.trailing, 8)
        .frame(height: 50)
        .background(Color.white.opacity(0.07), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .strokeBorder(listening ? Color.cyan.opacity(0.62) : .white.opacity(focused.wrappedValue ? 0.23 : 0.11),
                              lineWidth: listening ? 1 : 0.5)
                .allowsHitTesting(false)
        }
        .shadow(color: listening ? .cyan.opacity(0.16) : .clear, radius: 10)
        .animation(.easeInOut(duration: 0.18), value: model.state)
        .animation(.easeOut(duration: 0.16), value: model.input.isEmpty)
    }
}

/// Renders the placeholder with mixed SF Pro Text + SF Pro Expanded on the word "Jarvis".
private struct PromptPlaceholder: View {
    let state: JState
    let fallback: String

    var body: some View {
        if state == .idle {
            HStack(spacing: 4.5) {
                Text("Ask")
                    .font(sfd(16.5, .regular))
                Text("Jarvis")
                    .font(jarvisWord(15.5, .medium))
                    .tracking(0.7)
                Text("anything…")
                    .font(sfd(16.5, .regular))
            }
            .foregroundStyle(.white.opacity(0.36))
        } else {
            Text(fallback)
                .font(sfd(16.5, .regular))
                .tracking(-0.1)
                .foregroundStyle(.white.opacity(0.40))
        }
    }
}

// MARK: - Acoustic & Thinking Indicators

private struct Bars: View {
    enum Mode { case mic, speaker }
    let level: Double
    let mode: Mode
    private let count = 7

    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 30)) { tl in
            let t = tl.date.timeIntervalSinceReferenceDate
            HStack(spacing: 2.4) {
                ForEach(0..<count, id: \.self) { i in
                    let phase = 0.5 + 0.5 * sin(t * (mode == .mic ? 8.5 : 6.2) + Double(i) * 1.45)
                    let centre = 1.0 - abs(Double(i) - Double(count - 1) / 2.0) / Double(count)
                    let h = 3.5 + (3.2 + level * 16.5) * (0.28 + 0.72 * phase) * (0.50 + 0.50 * centre)

                    Capsule(style: .continuous)
                        .fill(
                            LinearGradient(
                                colors: [.white.opacity(0.95), Metal.silver.opacity(0.65)],
                                startPoint: .top,
                                endPoint: .bottom
                            )
                        )
                        .frame(width: 2.5, height: h)
                }
            }
            .frame(height: 22)
        }
    }
}

private struct OrbitSpinner: View {
    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 30)) { tl in
            let t = tl.date.timeIntervalSinceReferenceDate
            ZStack {
                Circle()
                    .stroke(Color.white.opacity(0.12), lineWidth: 1)
                    .frame(width: 18, height: 18)

                ForEach(0..<3, id: \.self) { i in
                    Circle()
                        .fill(Color.white.opacity(0.88 - Double(i) * 0.18))
                        .frame(width: 3.8, height: 3.8)
                        .offset(
                            x: cos(t * 2.8 + Double(i) * 2.094) * 8.5,
                            y: sin(t * 2.8 + Double(i) * 2.094) * 8.5
                        )
                }
            }
            .frame(width: 26, height: 26)
        }
    }
}

// MARK: - Quick Suggestion Cards (Airy & De-cluttered)

private struct SuggestionRow: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject var model: Model

    private var chips: [(String, String, String, String)] {
        var rows = [
            ("play.fill", "Play", "Music", "play some music"),
            ("heart.fill", "Loved", "Favourites", "play my favourite songs"),
            ("bubble.left.and.bubble.right.fill", "Chats", "WhatsApp", "what's everyone saying on WhatsApp"),
            ("timer", "Timer", "5 min", "set a timer for 5 minutes"),
        ]
        if model.eggTaps >= 3 {
            rows.append(("sparkles", "Roll", "Secret", "do a barrel roll"))
        }
        return rows
    }

    var body: some View {
        HStack(spacing: 8) {
            ForEach(Array(chips.enumerated()), id: \.element.1) { index, chip in
                Button { model.ask(chip.3) } label: {
                    ViewThatFits(in: .horizontal) {
                        HStack(spacing: 6) {
                            cardIcon(chip.0)
                            cardText(chip.1, subtitle: chip.2).fixedSize(horizontal: true, vertical: false)
                        }
                        VStack(alignment: .leading, spacing: 4) {
                            cardIcon(chip.0)
                            cardText(chip.1, subtitle: chip.2)
                        }
                    }
                    .frame(maxWidth: .infinity, minHeight: 34, alignment: .leading)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 8)
                }
                .buttonStyle(ActionCardStyle())
                .focusable(false)
                .offset(y: model.isPresented || reduceMotion ? 0 : 6)
                .opacity(model.isPresented ? 1 : 0)
                .animation(reduceMotion ? nil : .spring(response: 0.32, dampingFraction: 0.82)
                    .delay(Double(index) * 0.03), value: model.isPresented)
            }
        }
    }

    private func cardIcon(_ icon: String) -> some View {
        Image(systemName: icon)
            .font(sf(10.5, .medium))
            .foregroundStyle(.white.opacity(0.72))
            .frame(width: 22, height: 22)
            .background(.white.opacity(0.06), in: Circle())
    }

    private func cardText(_ label: String, subtitle: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label).font(sfr(13)).foregroundStyle(.white.opacity(0.92))
            Text(subtitle).font(sf(10)).foregroundStyle(.white.opacity(0.58))
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

private struct ActionCardStyle: ButtonStyle {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var hovered = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .background(Color.white.opacity(configuration.isPressed ? 0.16 : (hovered ? 0.12 : 0.06)),
                        in: RoundedRectangle(cornerRadius: 14, style: .continuous))
            .scaleEffect(reduceMotion ? 1 : (configuration.isPressed ? 0.96 : (hovered ? 1.02 : 1)))
            .animation(reduceMotion ? nil : .spring(response: 0.25, dampingFraction: 0.75), value: hovered)
            .animation(reduceMotion ? nil : .spring(response: 0.2, dampingFraction: 0.7), value: configuration.isPressed)
            .onHover { hovered = $0 }
    }
}

// MARK: - Exchange & Result Card

private struct ResultCard: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.openURL) private var openURL
    @ObservedObject var model: Model
    var pictureHeight: CGFloat = 0

    var body: some View {
        VStack(alignment: .leading, spacing: 11) {
            // User Transcript Header Bar
            if !model.userText.isEmpty {
                HStack(alignment: .center, spacing: 9) {
                    Capsule(style: .continuous)
                        .fill(Metal.silver.opacity(0.45))
                        .frame(width: 2.5, height: 14)

                    Text(model.userText)
                        .font(sfr(13, .medium))
                        .tracking(-0.08)
                        .foregroundStyle(.white.opacity(0.60))
                        .lineLimit(2)

                    Spacer(minLength: 8)

                    if model.waiting {
                        OrbitSpinner().scaleEffect(0.74)
                    } else {
                        HStack(spacing: 4) {
                            Image(systemName: model.state == .speaking ? "speaker.wave.2.fill" : "checkmark")
                                .font(sf(9.5, .semibold))
                            Text(model.state == .speaking ? "VOICE" : "DONE")
                                .font(sfc(8.5, .semibold))
                                .tracking(1.4)
                        }
                        .foregroundStyle(.white.opacity(0.38))
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2.5)
                        .background(
                            Capsule(style: .continuous)
                                .fill(Color.white.opacity(0.05))
                        )
                    }
                }
                .padding(.horizontal, 4)
            }

            if let pic = URL(string: model.imageURL), !model.imageURL.isEmpty {
                RemotePlate(url: pic, caption: model.imageCaption, height: pictureHeight)
            }

            // Main Assistant Response Plate
            VStack(alignment: .leading, spacing: 9) {
                HStack(spacing: 6) {
                    Text("Jarvis")
                        .font(jarvisWord(10.5, .semibold))
                        .tracking(2.4)
                        .textCase(.uppercase)
                        .foregroundStyle(Metal.silver.opacity(0.62))

                    Text("· RESPONSE")
                        .font(sfc(9.5, .semibold))
                        .tracking(1.8)
                        .foregroundStyle(.white.opacity(0.25))
                }

                if model.replyText.isEmpty {
                    WaitStage()
                } else if !model.recapRows.isEmpty {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 8) {
                            ForEach(model.recapRows, id: \.self) { row in
                                Button { model.send?(["type":"open_recap", "contact":row["contact"] ?? ""]) } label: {
                                    Label(row["line"] ?? "", systemImage: "bubble.left")
                                        .font(sfr(13)).multilineTextAlignment(.leading)
                                }.buttonStyle(.plain)
                            }
                        }
                    }.frame(maxHeight: 220)
                } else {
                    Text(model.replyText)
                        .font(sf(15.5, .regular))
                        .tracking(-0.12)
                        .foregroundStyle(.white.opacity(0.95))
                        .lineSpacing(5)
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                        .transition(reduceMotion ? .opacity : .opacity.combined(with: .move(edge: .top)))
                    if model.replyText.hasPrefix("WhatsApp access needs macOS Accessibility permission.") {
                        Button("Open Accessibility Settings") {
                            if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility") {
                                openURL(url)
                            }
                        }
                        .font(sf(11, .medium))
                    }
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.white.opacity(0.07), in: RoundedRectangle(cornerRadius: 14))
        }
    }
}

private struct RemotePlate: View {
    let url: URL
    var caption: String
    var height: CGFloat
    @State private var image: NSImage?

    var body: some View {
        let h = max(360, height)
        VStack(alignment: .leading, spacing: 8) {
            ZStack {
                RoundedRectangle(cornerRadius: 18, style: .continuous)
                    .fill(Color.black.opacity(0.24))

                if let image {
                    Image(nsImage: image)
                        .resizable()
                        .scaledToFit()
                        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                        .frame(maxWidth: .infinity, maxHeight: h)
                        .padding(10)
                        .shadow(color: .black.opacity(0.35), radius: 16, y: 6)
                } else {
                    OrbitSpinner()
                }
            }
            .frame(maxWidth: .infinity)
            .frame(height: h)
            .background(Color.white.opacity(0.06), in: RoundedRectangle(cornerRadius: 14))

            if !caption.isEmpty {
                Text(caption)
                    .font(sfr(12, .medium))
                    .tracking(0.1)
                    .foregroundStyle(.white.opacity(0.52))
                    .lineLimit(1)
                    .padding(.horizontal, 6)
            }
        }
        .task(id: url) {
            image = nil
            var req = URLRequest(url: url)
            req.setValue("JarvisLocal/1.0", forHTTPHeaderField: "User-Agent")
            guard let (data, response) = try? await URLSession.shared.data(for: req),
                  let http = response as? HTTPURLResponse, http.statusCode < 400,
                  let pic = NSImage(data: data) else { return }
            image = pic
        }
    }
}

private struct WaitStage: View {
    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 30)) { tl in
            let t = tl.date.timeIntervalSinceReferenceDate
            let sweep = (sin(t * 1.8) + 1) / 2
            let pulse = 0.75 + 0.25 * (0.5 + 0.5 * sin(t * 2.4))

            HStack(spacing: 8) {
                Text("Thinking…")
                    .font(sfd(15.5, .medium))
                    .tracking(-0.1)
                    .foregroundStyle(
                        LinearGradient(
                            stops: [
                                .init(color: .white.opacity(0.30), location: 0),
                                .init(color: .white.opacity(0.96), location: sweep),
                                .init(color: .white.opacity(0.30), location: 1)
                            ],
                            startPoint: .leading,
                            endPoint: .trailing
                        )
                    )
                    .opacity(pulse)
            }
            .padding(.vertical, 2)
        }
    }
}

// MARK: - Keyboard Shortcut Footer (Quiet & Spaced Out)

private struct Hint: View {
    var timerOn: Bool

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .center, spacing: 13) {
                talk
                open
                screen
                dismiss
            }
            VStack(spacing: 6) {
                HStack(spacing: 13) { talk; open }
                HStack(spacing: 13) { screen; dismiss }
            }
        }
        .font(sf(11, .light))
        .foregroundStyle(.white.opacity(0.45))
        .frame(maxWidth: .infinity)
    }

    private var talk: some View {
        HStack(alignment: .center, spacing: 4) { Text("Hold"); KeyCap("⌥"); KeyCap("Space"); Text("to talk") }
    }

    private var open: some View {
        HStack(alignment: .center, spacing: 4) { KeyCap("⌘"); KeyCap("⇧"); Text("open") }
    }

    private var screen: some View {
        HStack(alignment: .center, spacing: 4) { KeyCap("⌥"); KeyCap("⇧"); Text("screen") }
    }

    private var dismiss: some View {
        HStack(alignment: .center, spacing: 4) { KeyCap("Esc"); Text(timerOn ? "hide, timer live" : "dismiss") }
    }
}

private struct KeyCap: View {
    let label: String
    init(_ label: String) { self.label = label }

    var body: some View {
        Text(label)
            .font(sfr(10))
            .padding(.horizontal, 6)
            .padding(.vertical, 2.5)
            .background(Color.white.opacity(0.08), in: Capsule())
    }
}

extension View {
    @ViewBuilder
    func liquidGlass(corner: CGFloat, stroke: Double = 0.18, lit: Bool = false) -> some View {
        let shape = RoundedRectangle(cornerRadius: corner, style: .continuous)

        let metalRim = LinearGradient(
            stops: [
                .init(color: Color.white.opacity(lit ? 0.68 : 0.46), location: 0.0),
                .init(color: Metal.silver.opacity(lit ? 0.38 : 0.24), location: 0.32),
                .init(color: Color.white.opacity(0.08), location: 0.68),
                .init(color: Metal.steel.opacity(lit ? 0.42 : 0.28), location: 1.0)
            ],
            startPoint: .topLeading,
            endPoint: .bottomTrailing
        )

        let topSpecular = LinearGradient(
            colors: [
                Color.white.opacity(lit ? 0.16 : 0.10),
                Color.white.opacity(0.02),
                Color.clear
            ],
            startPoint: .top,
            endPoint: UnitPoint(x: 0.5, y: 0.48)
        )

        if #available(macOS 26.0, *) {
            self
                .glassEffect(.regular.interactive(), in: shape)
                .background(
                    shape.fill(Metal.obsidian.opacity(0.32))
                )
                .overlay {
                    shape.fill(topSpecular)
                        .allowsHitTesting(false)
                }
                .overlay {
                    if stroke > 0 {
                        shape.strokeBorder(metalRim, lineWidth: lit ? 1.15 : 0.9)
                    }
                }
                .shadow(color: .black.opacity(0.38), radius: 28, y: 14)
                .shadow(color: lit ? Metal.iceGlow.opacity(0.10) : .clear, radius: 18, y: 2)
        } else {
            self
                .background(.ultraThinMaterial, in: shape)
                .background(
                    shape.fill(
                        LinearGradient(
                            colors: [
                                Metal.obsidian.opacity(0.50),
                                Metal.obsidian.opacity(0.68)
                            ],
                            startPoint: .top,
                            endPoint: .bottom
                        )
                    )
                )
                .overlay {
                    shape.fill(topSpecular)
                        .allowsHitTesting(false)
                }
                .overlay {
                    if stroke > 0 {
                        shape.strokeBorder(metalRim, lineWidth: lit ? 1.1 : 0.9)
                    }
                }
                .shadow(color: .black.opacity(0.42), radius: 30, y: 15)
                .shadow(color: .black.opacity(0.22), radius: 6, y: 2)
                .shadow(color: lit ? Metal.iceGlow.opacity(0.12) : .clear, radius: 20, y: 2)
        }
    }
}
