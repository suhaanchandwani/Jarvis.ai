import AppKit
import Combine
import CoreText
import CoreGraphics
import SwiftUI
@preconcurrency import ScreenCaptureKit

@main
@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, SCContentSharingPickerObserver {
    static func main() {
        let app = NSApplication.shared
        let delegate = AppDelegate()
        app.delegate = delegate
        app.setActivationPolicy(.accessory)
        app.run()
    }

    let model = Model()
    private var overlay: OverlayController!
    private var lockdown: LockdownController!
    private var bridge: Bridge!
    private var hotkey: HotKey!
    private var statusItem: NSStatusItem!
    private let questions = ReplyQuestions()
    private var activityPanel: OverlayPanel?
    private var activityClickMonitor: Any?
    private var activityOutsideMonitor: Any?
    private var statusMenu: NSMenu?
    private var bag = Set<AnyCancellable>()
    private var autoHideSeconds: Double = 6

    // Option+Space: tap toggles the overlay, hold = push to talk.
    private var holdTimer: Timer?
    private var holding = false
    private var localKeys: Any?
    private var globalKeys: Any?
    private var chordMonitors: [Any] = []
    private var chordPollKeyCount: UInt32 = 0
    private var chordHeld = false
    private var chordBlocked = false
    private var lookHeld = false
    private var lookBlocked = false
    private var screenCaptureBusy = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        registerBundledFonts()
        let args = CommandLine.arguments
        var port = 0
        if let i = args.firstIndex(of: "--port"), i + 1 < args.count { port = Int(args[i + 1]) ?? 0 }
        if let i = args.firstIndex(of: "--autohide"), i + 1 < args.count { autoHideSeconds = Double(args[i + 1]) ?? 6 }

        overlay = OverlayController(model: model)
        lockdown = LockdownController()
        lockdown.onChange = { [weak self] locked in
            self?.hotkey.setEnabled(!locked)
            if locked { self?.closeActivityPanel() }
            if locked { self?.overlay.hide() }
        }
        HudAudio.shared.play(.boot)
        bridge = Bridge(port: port)
        model.send = { [weak self] obj in self?.bridge.send(obj) }
        bridge.onEvent = { [weak self] ev in self?.handle(ev) }
        bridge.onClosed = { NSApp.terminate(nil) }
        bridge.connect()

        hotkey = HotKey(
            onPress: { [weak self] in self?.hotPressed() },
            onRelease: { [weak self] in self?.hotReleased() }
        )
        overlay.onKeyChange = { [weak self] key in
            self?.hotkey.setEnabled(!key)
        }
        setupStatusItem()
        localKeys = NSEvent.addLocalMonitorForEvents(matching: [.keyDown, .keyUp]) { [weak self] event in
            guard let self else { return event }
            if event.type == .keyDown { self.blockChordIfNeeded(event) }
            if event.keyCode == 53, event.type == .keyDown, self.overlay.isVisible {
                self.overlay.escape()
                return nil
            }
            // Option+Space while typing: PTT. Bare Space stays in the field.
            if event.keyCode == 49, self.overlay.isKey,
               event.modifierFlags.contains(.option) || (event.type == .keyUp && (self.holding || self.holdTimer != nil)) {
                if event.type == .keyDown {
                    if !event.isARepeat { self.hotPressed() }
                } else {
                    self.hotReleased()
                }
                return nil
            }
            return event
        }
        watchCommandShift()
        watchOptionShift()
        installGlobalKeyboardMonitors()
        model.$state
            .receive(on: DispatchQueue.main)
            .sink { [weak self] st in
                self?.updateStatusIcon(st)
            }
            .store(in: &bag)
        model.$timerEnds
            .receive(on: DispatchQueue.main)
            .sink { [weak self] _ in
                self?.updateStatusIcon(self?.model.state ?? .idle)
            }
            .store(in: &bag)
        Timer.publish(every: 0.025, on: .main, in: .common).autoconnect()
            .sink { [weak self] _ in self?.pollCommandShift() }
            .store(in: &bag)
        Timer.publish(every: 0.5, on: .main, in: .common).autoconnect()
            .sink { [weak self] _ in
                guard let self else { return }
                self.updateStatusIcon(self.model.state)
            }
            .store(in: &bag)

        if port == 0 { overlay.show(focus: true) }  // standalone preview
    }

    // MARK: events from Python

    private func handle(_ ev: [String: Any]) {
        guard let type = ev["type"] as? String else { return }
        switch type {
        case "reply_question":
            guard let id = ev["id"] as? String, let contact = ev["contact"] as? String,
                  let message = ev["message"] as? String else { return }
            questions.enqueue(id, contact, message) { [weak self] text, remember in
                self?.bridge.send(["type": "reply_decision", "id": id, "text": text, "remember": remember])
            }
        case "dismiss_question":
            if let id = ev["id"] as? String { questions.remove(id) }
        case "capture_for_command":
            guard let id = ev["id"] as? String else { return }
            Task {
                var text = ""
                if CGPreflightScreenCaptureAccess(), !screenCaptureBusy {
                    screenCaptureBusy = true
                    defer { screenCaptureBusy = false }
                    text = (try? await ScreenRead.look().text) ?? ""
                }
                bridge.send(["type": "screen_for_command", "id": id, "text": text])
            }
        case "show":
            overlay.show(focus: ev["focus"] as? Bool ?? true)
        case "hide":
            overlay.hide()
        case "lockdown":
            lockdown.engage()
        case "state":
            let st = JState(rawValue: ev["value"] as? String ?? "") ?? .idle
            let prev = model.state
            withAnimation(.easeOut(duration: 0.2)) { model.state = st }
            if st != .listening { model.level = 0 }
            if st == .listening { overlay.cancelAutoHide() }
            if st != prev {
                switch st {
                case .listening:
                    if ev["followup"] as? Bool != true { HudAudio.shared.play(.listen) }
                case .thinking, .transcribing: HudAudio.shared.play(.think)
                case .speaking: HudAudio.shared.play(.ack)
                default: break
                }
            }
        case "heard":
            model.lastHeard = ev["text"] as? String ?? ""
        case "microphones":
            model.micDevices = ev["devices"] as? [String] ?? []
            model.micPreference = ev["preferred"] as? String ?? ""
            model.micDevice = ev["active"] as? String ?? ""
            model.micMessage = ev["message"] as? String ?? ""
        case "mic_sample":
            model.micLevel = ev["level"] as? Double ?? 0
            model.micDevice = ev["device"] as? String ?? ""
        case "catch_up":
            model.recapRows = ev["rows"] as? [[String:String]] ?? []
        case "level":
            model.micLevel = ev["value"] as? Double ?? 0
            model.setLevel(ev["value"] as? Double ?? 0)
        case "user":
            let text = ev["text"] as? String ?? ""
            model.recapRows.removeAll()
            withAnimation(Model.spring) {
                model.userText = text.isEmpty ? "…" : text
                model.replyText = ""
                model.imageURL = ""
                model.imageCaption = ""
                model.hasExchange = true
            }
        case "reply":
            withAnimation(Model.spring) {
                model.timerFinished = ev["timer_finished"] as? Bool ?? false
                model.replyText = ev["text"] as? String ?? ""
            }
        case "done":
            let source = ev["source"] as? String ?? "voice"
            if source == "voice" && !overlay.isKey {
                overlay.scheduleAutoHide(after: model.imageURL.isEmpty ? autoHideSeconds : 16)
            }
        case "timer":
            let seconds = (ev["seconds"] as? Double) ?? Double(ev["seconds"] as? Int ?? 0)
            let endsUnix = (ev["ends"] as? Double) ?? 0
            let label = ev["label"] as? String ?? "Timer"
            let ends = Model.timerDeadline(endsUnix: endsUnix, seconds: seconds)
            let duration = ev["duration"] as? Double ?? 0
            withAnimation(Model.spring) { model.setTimer(ends: ends, label: label, duration: duration) }
        case "focus":
            model.focusActive = ev["enabled"] as? Bool ?? false
        case "mic_status":
            if let status = ev["value"] as? String { model.micStatus = status }
            updateStatusIcon(model.state)
        case "info":
            if let status = ev["mic_status"] as? String { model.micStatus = status }
            updateStatusIcon(model.state)
            if let llm = ev["llm"] as? String, !llm.isEmpty { model.llmName = llm }
            if let whisper = ev["whisper"] as? String, !whisper.isEmpty { model.whisperName = whisper }
            if let voice = ev["voice"] as? String, !voice.isEmpty { model.voiceName = voice }
        case "image":
            let url = ev["url"] as? String ?? ""
            let caption = ev["caption"] as? String ?? ""
            let user = model.userText
            let reply = model.replyText
            overlay.show(focus: false)
            withAnimation(Model.spring) {
                if model.userText.isEmpty { model.userText = user }
                if model.replyText.isEmpty && !reply.isEmpty { model.replyText = reply }
                model.imageURL = url
                model.imageCaption = caption
                model.hasExchange = true
            }
        case "fx":
            if let name = ev["value"] as? String, !name.isEmpty {
                model.burst(name, hold: name == "roll" ? 1.0 : 2.6)
            }
        case "error":
            withAnimation(Model.spring) { model.replyText = ev["text"] as? String ?? "Something went wrong." }
        case "quit":
            NSApp.terminate(nil)
        case "snapshot":  // dev aid: render our own window to a PNG
            if let path = ev["path"] as? String { overlay.snapshot(to: path) }
        default:
            break
        }
    }

    func applicationDidBecomeActive(_ notification: Notification) {
        installGlobalKeyboardMonitors()
    }

    private func installGlobalKeyboardMonitors() {
        guard overlay != nil, globalKeys == nil, CGPreflightListenEventAccess() else { return }
        globalKeys = NSEvent.addGlobalMonitorForEvents(matching: .keyDown) { [weak self] event in
            guard let self else { return }
            self.blockChordIfNeeded(event)
            guard event.keyCode == 53, self.overlay.isVisible == true else { return }
            DispatchQueue.main.async { self.overlay.escape() }
        }
        if let global = NSEvent.addGlobalMonitorForEvents(matching: .flagsChanged, handler: { [weak self] event in
            self?.handleChordFlags(event.modifierFlags)
            self?.handleLookFlags(event.modifierFlags)
        }) {
            chordMonitors.append(global)
        }
    }

    // MARK: ⌘⇧ chord (opens Jarvis; other ⌘⇧ shortcuts stay intact)

    private func watchCommandShift() {
        let flags: (NSEvent) -> Void = { [weak self] event in
            guard let self, self.globalKeys != nil else { return }
            self.handleChordFlags(event.modifierFlags)
        }
        if let local = NSEvent.addLocalMonitorForEvents(matching: .flagsChanged, handler: { event in
            flags(event)
            return event
        }) {
            chordMonitors.append(local)
        }
    }

    private func pollCommandShift() {
        guard globalKeys == nil else { return }
        let state = CGEventSourceStateID.combinedSessionState
        let flags = NSEvent.ModifierFlags(rawValue: UInt(CGEventSource.flagsState(state).rawValue))
        let keyCount = CGEventSource.counterForEventType(state, eventType: .keyDown)
        if chordHeld && keyCount != chordPollKeyCount {
            chordBlocked = true
        }
        chordPollKeyCount = keyCount
        handleChordFlags(flags)
    }

    private func isCommandShift(_ flags: NSEvent.ModifierFlags) -> Bool {
        let f = flags.intersection(.deviceIndependentFlagsMask)
        return f.contains(.command) && f.contains(.shift)
            && !f.contains(.option) && !f.contains(.control)
    }

    private func handleChordFlags(_ flags: NSEvent.ModifierFlags) {
        if isCommandShift(flags) {
            if !chordHeld {
                chordHeld = true
                chordBlocked = false
            }
            return
        }
        if chordHeld && !chordBlocked && !lockdown.isEngaged {
            overlay.show(focus: true)
        }
        chordHeld = false
        chordBlocked = false
    }

    // MARK: ⌥⇧ chord — read the screen

    private func watchOptionShift() {
        let flags: (NSEvent) -> Void = { [weak self] event in
            self?.handleLookFlags(event.modifierFlags)
        }
        if let local = NSEvent.addLocalMonitorForEvents(matching: .flagsChanged, handler: { event in
            flags(event)
            return event
        }) {
            chordMonitors.append(local)
        }
    }

    private func isOptionShift(_ flags: NSEvent.ModifierFlags) -> Bool {
        let f = flags.intersection(.deviceIndependentFlagsMask)
        return f.contains(.option) && f.contains(.shift)
            && !f.contains(.command) && !f.contains(.control)
    }

    private func handleLookFlags(_ flags: NSEvent.ModifierFlags) {
        if isOptionShift(flags) {
            if !lookHeld {
                lookHeld = true
                lookBlocked = false
            }
            return
        }
        if lookHeld && !lookBlocked {
            lookAtScreen()
        }
        lookHeld = false
        lookBlocked = false
    }

    private func lookAtScreen() {
        guard !screenCaptureBusy else { return }
        screenCaptureBusy = true
        if !CGPreflightScreenCaptureAccess() {
            presentScreenPicker()
            return
        }
        HudAudio.shared.play(.deploy)
        Task {
            do {
                finishScreenRead(try await ScreenRead.look())
            } catch {
                let captureError = error as NSError
                if captureError.domain == SCStreamErrorDomain && captureError.code == SCStreamError.Code.userDeclined.rawValue {
                    presentScreenPicker()
                } else {
                    finishScreenRead(nil, error: "capture_failed")
                }
            }
        }
    }

    private func presentScreenPicker() {
        closeActivityPanel()
        overlay.hide()
        let picker = SCContentSharingPicker.shared
        var configuration = SCContentSharingPickerConfiguration()
        configuration.allowedPickerModes = [.singleWindow, .singleDisplay]
        if let bundle = Bundle.main.bundleIdentifier {
            configuration.excludedBundleIDs = [bundle]
        }
        picker.defaultConfiguration = configuration
        picker.add(self)
        picker.isActive = true
        picker.present()
    }

    private func finishScreenRead(_ look: ScreenRead.Look?, error: String = "") {
        screenCaptureBusy = false
        overlay.show(focus: true)
        model.send?([
            "type": "screen",
            "text": look?.text ?? "",
            "error": look?.text.isEmpty == true ? "no_text" : error,
        ])
    }

    private func closeScreenPicker() {
        let picker = SCContentSharingPicker.shared
        picker.remove(self)
        picker.isActive = false
    }

    nonisolated func contentSharingPicker(_ picker: SCContentSharingPicker, didCancelFor stream: SCStream?) {
        DispatchQueue.main.async {
            self.closeScreenPicker()
            self.screenCaptureBusy = false
        }
    }

    nonisolated func contentSharingPicker(_ picker: SCContentSharingPicker, didUpdateWith filter: SCContentFilter, for stream: SCStream?) {
        DispatchQueue.main.async {
            Task {
                defer { self.closeScreenPicker() }
                do {
                    self.finishScreenRead(try await ScreenRead.look(using: filter))
                } catch {
                    self.finishScreenRead(nil, error: "capture_failed")
                }
            }
        }
    }

    nonisolated func contentSharingPickerStartDidFailWithError(_ error: Error) {
        DispatchQueue.main.async {
            self.closeScreenPicker()
            self.finishScreenRead(nil, error: "picker_failed")
        }
    }

    private func blockChordIfNeeded(_ event: NSEvent) {
        // Modifier-only: Shift 56/60, Command 55/54, Option 58/61.
        let code = event.keyCode
        if code == 54 || code == 55 || code == 56 || code == 58 || code == 60 || code == 61 { return }
        if chordHeld { chordBlocked = true }
        if lookHeld { lookBlocked = true }
    }

    // MARK: hotkey

    private func hotPressed() {
        holding = false
        holdTimer?.invalidate()
        holdTimer = Timer.scheduledTimer(withTimeInterval: 0.28, repeats: false) { [weak self] _ in
            DispatchQueue.main.async { self?.beginHold() }
        }
    }

    private func beginHold() {
        holding = true
        overlay.show(focus: true)
        model.startTalking()
    }

    private func hotReleased() {
        holdTimer?.invalidate()
        holdTimer = nil
        if holding {
            holding = false
            model.stopTalking()
        } else {
            overlay.toggle()
        }
    }

    // MARK: status item

    private func setupStatusItem() {
        statusItem = NSStatusBar.system.statusItem(withLength: 65)
        updateStatusIcon(.idle)
        let menu = NSMenu()
        let open = NSMenuItem(title: "Open Jarvis", action: #selector(openFromMenu), keyEquivalent: "")
        open.target = self
        menu.addItem(open)
        let permissions = NSMenuItem(title: "Permissions", action: nil, keyEquivalent: "")
        let submenu = NSMenu()
        for (title, action) in [
            ("Enable Microphone", #selector(enableMicrophone)),
            ("Enable Global Shortcuts", #selector(enableGlobalShortcuts)),
            ("Enable Screen Reading", #selector(enableScreenReading)),
            ("Open Accessibility Settings", #selector(openAccessibilitySettings))
        ] {
            let item = NSMenuItem(title: title, action: action, keyEquivalent: "")
            item.target = self
            submenu.addItem(item)
        }
        permissions.submenu = submenu
        menu.addItem(permissions)
        menu.addItem(.separator())
        let quit = NSMenuItem(title: "Quit Jarvis", action: #selector(quitFromMenu), keyEquivalent: "q")
        quit.target = self
        menu.addItem(quit)
        statusMenu = menu
        if let button = statusItem.button {
            button.target = self
            button.action = #selector(statusItemClicked(_:))
            button.sendAction(on: [.leftMouseUp, .rightMouseUp])
        }
    }

    @objc private func statusItemClicked(_ button: NSStatusBarButton) {
        guard !lockdown.isEngaged else { return }
        if NSApp.currentEvent?.type == .rightMouseUp, let statusMenu {
            closeActivityPanel()
            statusMenu.popUp(positioning: nil, at: NSPoint(x: 0, y: button.bounds.minY), in: button)
        } else if activityPanel != nil {
            closeActivityPanel()
        } else {
            showActivityPanel(below: button)
        }
    }

    private func showActivityPanel(below button: NSStatusBarButton) {
        guard let window = button.window, let screen = window.screen else { return }
        let anchor = window.convertToScreen(button.convert(button.bounds, to: nil))
        let view = NSHostingView(rootView: ActivityPopover(
            model: model,
            onOpen: { [weak self] in self?.openFromMenu() },
            onLockdown: { [weak self] in
                self?.closeActivityPanel()
                self?.model.send?(["type": "ask", "text": "lockdown"])
            },
            onFocus: { [weak self] in
                guard let self else { return }
                self.openFromMenu()
                self.model.ask(self.model.focusActive ? "turn off focus mode" : "turn on focus mode")
            }
        ))
        let size = view.fittingSize
        let frame = screen.visibleFrame
        let x = min(max(anchor.midX - size.width / 2, frame.minX + 6), frame.maxX - size.width - 6)
        let y = min(anchor.minY, frame.maxY) - size.height - 5
        let panel = OverlayPanel(
            contentRect: NSRect(origin: NSPoint(x: x, y: y), size: size),
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered, defer: false
        )
        panel.level = NSWindow.Level(rawValue: NSWindow.Level.popUpMenu.rawValue + 1)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.isReleasedWhenClosed = false
        panel.contentView = view
        panel.onEscape = { [weak self] in self?.closeActivityPanel() }
        model.micLevel = 0
        bridge.send(["type":"mic_monitor", "enabled":true])
        bridge.send(["type":"mic_refresh"])
        activityPanel = panel
        if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            panel.alphaValue = 0
            panel.setFrameOrigin(NSPoint(x: x, y: y + 4))
        }
        panel.makeKeyAndOrderFront(nil)
        if panel.alphaValue == 0 {
            NSAnimationContext.runAnimationGroup { context in
                context.duration = 0.16
                context.timingFunction = CAMediaTimingFunction(name: .easeOut)
                panel.animator().setFrameOrigin(NSPoint(x: x, y: y))
                panel.animator().alphaValue = 1
            }
        }

        activityClickMonitor = NSEvent.addLocalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown]) { [weak self, weak window, weak panel] event in
            if event.window !== window && event.window !== panel { self?.closeActivityPanel() }
            return event
        }
        activityOutsideMonitor = NSEvent.addGlobalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown]) { [weak self] _ in
            self?.closeActivityPanel()
        }
    }

    private func closeActivityPanel() {
        if let monitor = activityClickMonitor { NSEvent.removeMonitor(monitor) }
        if let monitor = activityOutsideMonitor { NSEvent.removeMonitor(monitor) }
        activityClickMonitor = nil
        activityOutsideMonitor = nil
        if activityPanel != nil { bridge.send(["type":"mic_monitor", "enabled":false]) }
        activityPanel?.orderOut(nil)
        activityPanel = nil
    }

    private func updateStatusIcon(_ st: JState) {
        let name: String
        switch st {
        case .listening: name = "waveform.circle.fill"
        case .thinking, .transcribing: name = "ellipsis.circle.fill"
        case .speaking: name = "speaker.wave.2.circle.fill"
        case .idle:
            if model.timerLive {
                name = "timer"
            } else {
                name = model.micStatus == "Microphone ready" ? "mic.circle.fill" : "mic.slash.circle"
            }
        }
        guard let button = statusItem?.button else { return }
        button.toolTip = "Jarvis is running · \(model.micStatus)"
        button.setAccessibilityLabel("Jarvis is running. \(model.micStatus)")
        guard button.image?.accessibilityDescription != name else { return }
        let img = NSImage(systemSymbolName: name, accessibilityDescription: name)
        img?.isTemplate = true
        button.image = img
        button.imagePosition = .imageLeft
        button.attributedTitle = NSAttributedString(string: " Jarvis", attributes: [
            .font: NSFont.systemFont(ofSize: 10.5, weight: .medium, width: .expanded)
        ])
    }

    private func registerBundledFonts() {
        let extras = ["otf", "ttf"]
        var urls: [URL] = []
        for ext in extras {
            if let found = Bundle.main.urls(forResourcesWithExtension: ext, subdirectory: "Fonts") {
                urls.append(contentsOf: found)
            }
        }
        for url in urls {
            var err: Unmanaged<CFError>?
            CTFontManagerRegisterFontsForURL(url as CFURL, .process, &err)
        }
    }

    @objc private func enableMicrophone() {
        model.send?(["type": "enable_mic"])
    }

    @objc private func enableGlobalShortcuts() {
        if CGPreflightListenEventAccess() {
            installGlobalKeyboardMonitors()
        } else {
            CGRequestListenEventAccess()
        }
    }

    @objc private func enableScreenReading() {
        lookAtScreen()
    }

    @objc private func openAccessibilitySettings() {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility") {
            NSWorkspace.shared.open(url)
        }
    }

    @objc private func openFromMenu() {
        closeActivityPanel()
        overlay.show(focus: true)
    }
    @objc private func quitFromMenu() {
        if CommandLine.arguments.contains("--port") {
            bridge.send(["type": "quit"])
        } else {
            NSApp.terminate(nil)
        }
    }
}
