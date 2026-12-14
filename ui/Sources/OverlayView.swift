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
            let islandW = min(showing ? 1080 : 590, geo.size.width * 0.88)
            let pictureH = showing ? min(640, max(360, geo.size.height * 0.62)) : 0

            ZStack {
                // Subtle vignette backdrop
                RadialGradient(
                    colors: [
                        Color.black.opacity(0.04),
                        Color.black.opacity(0.12)
                    ],
                    center: .center,
                    startRadius: 80,
                    endRadius: max(geo.size.width, geo.size.height) * 0.75
                )
                .ignoresSafeArea()
                .contentShape(Rectangle())
                .onTapGesture { onDismiss() }

                if model.fx == "glitter" && !reduceMotion {
                    QuietSparkle()
                        .allowsHitTesting(false)
                }

                Island(model: model, focused: $focused, pictureHeight: pictureH)
                    .frame(width: islandW)
                    .blur(radius: model.isPresented || reduceMotion ? 0 : 5)
                    .scaleEffect(model.isPresented || reduceMotion ? 1 : 0.90, anchor: .center)
                    .offset(y: model.isPresented || reduceMotion ? 0 : -12)
                    .animation(reduceMotion ? .easeOut(duration: 0.15) :
                               .spring(response: 0.40, dampingFraction: 0.83), value: model.isPresented)
                    .rotation3DEffect(
                        .degrees(model.fx == "roll" && !reduceMotion ? 360 : 0),
                        axis: (x: 1, y: 0.12, z: 0)
                    )
                    .animation(.easeInOut(duration: 0.8), value: model.fx == "roll")
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .center)
            }
            .opacity(model.isPresented ? 1 : 0)
            .allowsHitTesting(model.isPresented)
            .animation(.easeOut(duration: 0.24), value: model.isPresented)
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

private struct FocusReveal: ViewModifier {
    let hidden: Bool

    func body(content: Content) -> some View {
        content
            .blur(radius: hidden ? 5 : 0)
            .offset(y: hidden ? 5 : 0)
            .opacity(hidden ? 0 : 1)
    }

    static let transition = AnyTransition.modifier(
        active: FocusReveal(hidden: true), identity: FocusReveal(hidden: false))
}

private struct Island: View {
    @Namespace private var surfaces
    @State private var sourceCard: String?
    @State private var pointer: UnitPoint = .topLeading
    @State private var isHovered = false
    @State private var panelSize: CGSize = .zero
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject var model: Model
    var focused: FocusState<Bool>.Binding
    var pictureHeight: CGFloat = 0

    var body: some View {
        VStack(alignment: .leading, spacing: 17) {
            Header(model: model)
            InputPill(model: model, focused: focused)

            ZStack(alignment: .topLeading) {
                if model.hasExchange {
                    ResultCard(model: model, pictureHeight: pictureHeight,
                               surfaces: surfaces, sourceCard: sourceCard)
                        .transition(reduceMotion ? .opacity : FocusReveal.transition)
                } else {
                    SuggestionRow(model: model, surfaces: surfaces) { command in
                        sourceCard = command
                        model.ask(command)
                    }
                    .transition(.opacity)
                }
            }
            .onChange(of: model.hasExchange) { _, active in
                if !active { sourceCard = nil }
            }

            Hint(timerOn: model.timerLive)
                .padding(.top, 1)
        }
        .padding(.horizontal, 22)
        .padding(.top, 20)
        .padding(.bottom, 17)
        .background {
            IslandGlass(state: model.state, pointer: pointer, isHovered: isHovered)
        }
        .onGeometryChange(for: CGSize.self) { $0.size } action: { panelSize = $0 }
        .contentShape(RoundedRectangle(cornerRadius: 34, style: .continuous))
        .onContinuousHover { phase in
            switch phase {
            case .active(let point):
                guard !reduceMotion, panelSize.width > 0, panelSize.height > 0 else { return }
                // Follow the pointer in the contour without moving the panel or its hit targets.
                pointer = UnitPoint(x: min(1, max(0, point.x / panelSize.width)),
                                    y: min(1, max(0, point.y / panelSize.height)))
                isHovered = true
            case .ended:
                isHovered = false
            }
        }
        .onChange(of: model.isPresented) { _, presented in
            if !presented { isHovered = false }
        }
        .onChange(of: reduceMotion) { _, enabled in
            if enabled { isHovered = false }
        }
        .animation(reduceMotion ? nil : .spring(response: 0.44, dampingFraction: 0.86), value: model.hasExchange)
        .animation(reduceMotion ? nil : .spring(response: 0.44, dampingFraction: 0.86), value: model.replyText)
        .animation(reduceMotion ? nil : .spring(response: 0.44, dampingFraction: 0.86), value: model.timerLive)
    }
}

private struct IslandGlass: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    let state: JState
    let pointer: UnitPoint
    let isHovered: Bool

    private var shape: RoundedRectangle { RoundedRectangle(cornerRadius: 34, style: .continuous) }
    var body: some View {
        material
            .overlay {
                shape.strokeBorder(
                    LinearGradient(stops: [
                        .init(color: .white.opacity(0.46), location: 0),
                        .init(color: .white.opacity(0.16), location: 0.40),
                        .init(color: .black.opacity(0.26), location: 1)
                    ], startPoint: .topLeading, endPoint: .bottomTrailing),
                    lineWidth: 1
                )
            }
            .overlay {
                if !reduceTransparency {
                    TimelineView(.animation(minimumInterval: 1 / 24,
                                            paused: reduceMotion || isHovered || state == .idle)) { timeline in
                        let drift = reduceMotion || isHovered || state == .idle ? 0 :
                            0.26 * sin(timeline.date.timeIntervalSinceReferenceDate * 1.4)
                        shape.inset(by: 2.5).strokeBorder(
                            AngularGradient(colors: [.clear, .white.opacity(0.26), .clear,
                                                     .clear, .white.opacity(0.15), .clear],
                                            center: .center, angle: .radians(drift - 1.35)),
                            lineWidth: 0.75
                        )
                    }
                    .opacity(isHovered ? 0.35 : 1)
                    shape.inset(by: 2.5)
                        .strokeBorder(
                            RadialGradient(colors: [.white.opacity(0.54), .white.opacity(0.18), .clear],
                                           center: pointer, startRadius: 0, endRadius: 185),
                            lineWidth: 1
                        )
                        .opacity(isHovered && !reduceMotion ? 1 : 0)
                        .animation(reduceMotion ? nil : .smooth(duration: 0.16), value: pointer)
                }
            }
            .animation(reduceMotion ? nil : .easeOut(duration: 0.24), value: isHovered)
            .shadow(color: .black.opacity(0.34), radius: 34, y: 18)
            .allowsHitTesting(false)
    }

    @ViewBuilder private var material: some View {
        if reduceTransparency {
            shape.fill(Color(white: 0.12))
        } else if #available(macOS 26.0, *) {
            Color.clear.glassEffect(.regular, in: shape)
        } else {
            shape.fill(.regularMaterial)
        }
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
        case .idle: return Color(red: 0.62, green: 0.86, blue: 0.74)
        case .listening: return Color(red: 0.55, green: 0.76, blue: 1)
        case .thinking, .transcribing: return Color(red: 0.79, green: 0.70, blue: 1)
        case .speaking: return Metal.platinum
        }
    }

    var body: some View {
        HStack(spacing: 12) {
            Button { model.tapLogo() } label: {
                Logo(size: 34, lineWidth: 0.6, state: model.state, level: model.level)
                    .frame(width: 38, height: 38)
            }
            .buttonStyle(.plain)
            .focusable(false)
            .accessibilityLabel("Jarvis logo")

            Text("Jarvis")
                .font(jarvisWord(24, .light))
                .tracking(0.45)
                .foregroundStyle(.white.opacity(0.96))
                .fixedSize()

            Spacer(minLength: 10)

            if let end = model.timerEnds {
                TimerCountdown(end: end, duration: model.timerDuration, label: model.timerLabel, compact: true)
                    .transition(reduceMotion ? .opacity : FocusReveal.transition)
            }

            HStack(spacing: 6) {
                TimelineView(.animation(minimumInterval: 1 / 30, paused: reduceMotion || !model.waiting)) { timeline in
                    let pulse = reduceMotion || !model.waiting ? 1 :
                        1.13 + 0.13 * sin(timeline.date.timeIntervalSinceReferenceDate * 5)
                    Circle().fill(statusColor)
                        .frame(width: 5, height: 5)
                        .scaleEffect(pulse)
                }
                .frame(width: 7, height: 7)

                Text(caption)
                    .font(sf(11, .medium))
                    .contentTransition(.opacity)
            }
            .foregroundStyle(.white.opacity(0.83))
            .padding(.horizontal, 9)
            .padding(.vertical, 5)
            .background(.white.opacity(0.09), in: Capsule())
            .fixedSize()
            .animation(reduceMotion ? nil : .smooth(duration: 0.27), value: model.state)

            LiveClock()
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

private struct TimerCountdown: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let end: Date
    let duration: TimeInterval
    let label: String
    let compact: Bool

    var body: some View {
        TimelineView(.periodic(from: .now, by: 0.25)) { timeline in
            let remaining = max(0, end.timeIntervalSince(timeline.date))
            let seconds = Int(remaining.rounded(.up))
            let progress = duration > 0 ? min(1, remaining / duration) : 0
            let finishing = (1...10).contains(seconds)
            HStack(spacing: compact ? 6 : 9) {
                ZStack {
                    if duration > 0 {
                        Circle().strokeBorder(.white.opacity(0.16), lineWidth: 1.2)
                        Circle().trim(from: 0, to: progress)
                            .stroke(.white.opacity(finishing ? 0.95 : 0.70),
                                    style: StrokeStyle(lineWidth: 1.35, lineCap: .round))
                            .rotationEffect(.degrees(-90))
                            .animation(reduceMotion ? nil : .linear(duration: 0.25), value: progress)
                    }
                    Image(systemName: "timer")
                        .font(sf(8, .medium))
                }
                .frame(width: 16, height: 16)
                .accessibilityHidden(true)
                if !compact {
                    Text(label).font(sf(12, .medium)).lineLimit(1)
                    Spacer(minLength: 4)
                }
                Text(clock(seconds))
                    .font(sfm(compact ? 12 : 13, .semibold))
                    .contentTransition(reduceMotion ? .identity : .numericText(countsDown: true))
                    .fixedSize()
                    .animation(reduceMotion ? nil : .easeOut(duration: 0.2), value: seconds)
            }
            .foregroundStyle(.white.opacity(0.94))
            .padding(.horizontal, compact ? 9 : 10)
            .padding(.vertical, compact ? 5 : 8)
            .background(.white.opacity(finishing ? 0.16 : 0.09),
                        in: RoundedRectangle(cornerRadius: compact ? 14 : 9))
            .animation(reduceMotion ? nil : .easeInOut(duration: 0.26), value: finishing)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(label)
            .accessibilityValue(Text(Duration.seconds(seconds).formatted(.units(allowed: [.hours, .minutes, .seconds], width: .wide))))
            .help("\(label) keeps running when you close the overlay")
        }
    }

    private func clock(_ seconds: Int) -> String {
        let hours = seconds / 3600
        let minutes = (seconds % 3600) / 60
        let remainder = seconds % 60
        return hours > 0 ? String(format: "%d:%02d:%02d", hours, minutes, remainder) :
            String(format: "%d:%02d", minutes, remainder)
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
                TimerCountdown(end: end, duration: model.timerDuration, label: model.timerLabel, compact: false)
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
                                Color.white.opacity(0.32),
                                Metal.steel.opacity(0.25),
                                Color.white.opacity(0.10)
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
                    .scaleEffect(reduceMotion ? 1 : (state == .listening ? 1 + level * 0.48 : (busy ? 1 + 0.10 * sin(t * 3.4) : 1)))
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
    private var voiceEnergy: Double {
        listening ? min(1, max(0, (model.level - 0.08) / 0.92)) : 0
    }

    private var placeholder: String {
        switch model.state {
        case .idle: return "Ask Jarvis anything…"
        case .listening: return "Listening…"
        case .transcribing: return "Processing voice…"
        case .thinking: return "Ask a follow-up…"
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
                            ForEach(Array([0.45, 0.78, 1.0, 0.65, 0.37].enumerated()), id: \.offset) { _, weight in
                                Capsule()
                                    .fill(.white.opacity(0.9))
                                    .frame(width: 2, height: 4 + 16 * voiceEnergy * weight)
                            }
                        }
                        .animation(reduceMotion ? nil : .smooth(duration: 0.15), value: voiceEnergy)
                        .transition(.opacity)
                    } else {
                        Image(systemName: "mic.fill")
                            .font(sf(13, .semibold))
                            .foregroundStyle(.white.opacity(0.72))
                            .transition(.opacity)
                    }
                }
                .frame(width: 34, height: 34)
                .background(.white.opacity(listening ? 0.16 : 0.10), in: Circle())
            }
            .buttonStyle(.plain)
            .focusable(false)
            .help("Hold ⌥ Space to talk")
        }
        .padding(.leading, 16)
        .padding(.trailing, 8)
        .frame(height: 54)
        .background(.black.opacity(0.17), in: RoundedRectangle(cornerRadius: 18, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: 18, style: .continuous)
                .strokeBorder(listening ? .white.opacity(0.32 + voiceEnergy * 0.34) :
                                .white.opacity(focused.wrappedValue ? 0.25 : 0.10),
                              lineWidth: 0.75)
                .allowsHitTesting(false)
        }
        .shadow(color: .white.opacity(voiceEnergy * 0.12), radius: 9)
        .animation(reduceMotion ? nil : .smooth(duration: 0.18), value: voiceEnergy)
        .animation(reduceMotion ? nil : .smooth(duration: 0.27), value: model.state)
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
            .foregroundStyle(.white.opacity(0.54))
        } else {
            Text(fallback)
                .font(sfd(16.5, .regular))
                .tracking(-0.1)
                .foregroundStyle(.white.opacity(0.63))
        }
    }
}

// MARK: - Acoustic & Thinking Indicators

// Orthographic projection of latitude rings. Depth controls dot size and light.
private struct DotGlobe: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 30, paused: reduceMotion)) { timeline in
            let angle = reduceMotion ? 0 : timeline.date.timeIntervalSinceReferenceDate * 1.55
            Canvas { context, size in
                let radius = min(size.width, size.height) * 0.45
                for ring in -3...3 {
                    let latitude = Double(ring) * 0.44
                    let count = Int(17 * cos(latitude))
                    for index in 0..<count {
                        let phase = angle + Double(index) * 2 * .pi / Double(count)
                        let x = cos(latitude) * sin(phase)
                        let z = cos(latitude) * cos(phase)
                        let y = sin(latitude) * 0.94 - z * 0.342
                        let light = (1 + z * 0.94 + sin(latitude) * 0.342) / 2
                        let d = 0.75 + light * 0.95
                        let rect = CGRect(x: size.width / 2 + x * radius - d / 2,
                                          y: size.height / 2 + y * radius - d / 2,
                                          width: d, height: d)
                        context.fill(Path(ellipseIn: rect), with: .color(.white.opacity(0.12 + light * 0.8)))
                    }
                }
            }
            .frame(width: 24, height: 24)
        }
        .accessibilityHidden(true)
    }
}

// MARK: - Quick Suggestion Cards (Airy & De-cluttered)

private struct SuggestionRow: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject var model: Model
    let surfaces: Namespace.ID
    let select: (String) -> Void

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
                Button { select(chip.3) } label: {
                    ViewThatFits(in: .horizontal) {
                        HStack(spacing: 9) {
                            cardIcon(chip.0)
                            cardText(chip.1, subtitle: chip.2).fixedSize(horizontal: true, vertical: false)
                        }
                        VStack(alignment: .leading, spacing: 4) {
                            cardIcon(chip.0)
                            cardText(chip.1, subtitle: chip.2)
                        }
                    }
                    .frame(maxWidth: .infinity, minHeight: 33, alignment: .leading)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 9)
                }
                .buttonStyle(ActionCardStyle(surfaces: surfaces, command: chip.3))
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
            .font(sf(13, .medium))
            .foregroundStyle(.white.opacity(0.77))
            .frame(width: 19, height: 22)
    }

    private func cardText(_ label: String, subtitle: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label).font(sf(12.5, .semibold)).foregroundStyle(.white.opacity(0.95))
            Text(subtitle).font(sf(10)).foregroundStyle(.white.opacity(0.58))
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

private struct ActionCardStyle: ButtonStyle {
    let surfaces: Namespace.ID
    let command: String
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var hovered = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .background {
                let tile = RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .fill(Color.white.opacity(configuration.isPressed ? 0.16 : (hovered ? 0.12 : 0.075)))
                if reduceMotion {
                    tile
                } else {
                    tile.matchedGeometryEffect(id: command, in: surfaces)
                }
            }
            .scaleEffect(reduceMotion ? 1 : (configuration.isPressed ? 0.98 : 1))
            .offset(y: !reduceMotion && hovered && !configuration.isPressed ? -1 : 0)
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

    let surfaces: Namespace.ID
    let sourceCard: String?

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

                    if !model.waiting {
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
                if model.replyText.isEmpty {
                    DotGlobe()
                        .frame(maxWidth: .infinity)
                        .transition(reduceMotion ? .opacity : FocusReveal.transition)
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
                    HStack(spacing: 10) {
                        if model.timerFinished {
                            Image(systemName: "checkmark.circle.fill")
                                .font(sf(23, .medium))
                                .accessibilityHidden(true)
                                .transition(reduceMotion ? .opacity :
                                    .scale(scale: 0.55).combined(with: .opacity))
                        }
                        Text(model.replyText)
                            .font(sf(15.5, .regular))
                            .tracking(-0.12)
                            .foregroundStyle(.white.opacity(0.95))
                            .lineSpacing(5)
                            .fixedSize(horizontal: false, vertical: true)
                            .textSelection(.enabled)
                    }
                    .transition(reduceMotion ? .opacity : FocusReveal.transition)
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
            .background {
                let plate = RoundedRectangle(cornerRadius: 17, style: .continuous)
                    .fill(Color.black.opacity(0.14))
                if let sourceCard, !reduceMotion {
                    plate.matchedGeometryEffect(id: sourceCard, in: surfaces)
                } else {
                    plate
                }
            }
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
                    DotGlobe()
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
        .foregroundStyle(.white.opacity(0.50))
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
