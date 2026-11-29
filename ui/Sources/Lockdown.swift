import AppKit
import SwiftUI

/// Full-screen block. Nothing gets through until the code is typed.
final class LockdownController: ObservableObject {
    @Published var typed = ""
    @Published var rejected = false
    @Published var unlocked = false

    var onChange: ((Bool) -> Void)?
    private var code = ""
    private var windows: [NSWindow] = []
    private var tap: CFMachPort?
    private var source: CFRunLoopSource?
    private var engaged = false
    var isEngaged: Bool { engaged }

    func engage() {
        DispatchQueue.main.async { self._engage() }
    }

    private func _engage() {
        guard !engaged else { return }
        let file = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Jarvis/lockdown.code")
        guard let value = try? String(contentsOf: file, encoding: .utf8),
              !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            let alert = NSAlert()
            alert.messageText = "Set a Jarvis lockdown passcode first"
            alert.informativeText = "Save your passcode in ~/Library/Application Support/Jarvis/lockdown.code."
            alert.runModal()
            return
        }
        code = value.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        engaged = true
        typed = ""
        rejected = false
        unlocked = false
        onChange?(true)
        NSCursor.unhide()
        CGDisplayShowCursor(CGMainDisplayID())

        let host = NSHostingView(rootView: LockdownScreen(model: self))
        for screen in NSScreen.screens {
            let panel = LockPanel(
                contentRect: screen.frame,
                styleMask: [.borderless],
                backing: .buffered,
                defer: false
            )
            panel.level = NSWindow.Level(rawValue: Int(CGShieldingWindowLevel()))
            panel.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle, .fullScreenAuxiliary]
            panel.isOpaque = true
            panel.backgroundColor = .black
            panel.hasShadow = false
            panel.hidesOnDeactivate = false
            panel.isReleasedWhenClosed = false
            panel.appearance = NSAppearance(named: .darkAqua)
            host.frame = NSRect(origin: .zero, size: screen.frame.size)
            host.autoresizingMask = [.width, .height]
            if screen == NSScreen.main {
                panel.contentView = host
            } else {
                panel.contentView = NSView(frame: NSRect(origin: .zero, size: screen.frame.size))
                panel.contentView?.wantsLayer = true
                panel.contentView?.layer?.backgroundColor = NSColor.black.cgColor
            }
            panel.setFrame(screen.frame, display: true)
            panel.orderFrontRegardless()
            windows.append(panel)
        }
        NSApp.activate(ignoringOtherApps: true)
        windows.first { $0.contentView is NSHostingView<LockdownScreen> }?.makeKeyAndOrderFront(nil)
        installTap()
    }

    private func release() {
        guard engaged, !unlocked else { return }
        unlocked = true
        rejected = false
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.9) { [weak self] in
            self?.finishRelease()
        }
    }

    private func finishRelease() {
        guard engaged else { return }
        engaged = false
        if let tap {
            CGEvent.tapEnable(tap: tap, enable: false)
        }
        if let source {
            CFRunLoopRemoveSource(CFRunLoopGetMain(), source, .commonModes)
        }
        tap = nil
        source = nil
        for window in windows {
            window.orderOut(nil)
        }
        windows.removeAll()
        typed = ""
        rejected = false
        unlocked = false
        NSCursor.unhide()
        CGDisplayShowCursor(CGMainDisplayID())
        onChange?(false)
    }

    fileprivate func shouldBlock(_ type: CGEventType, _ event: CGEvent) -> Bool {
        guard engaged else { return false }
        guard type == .keyDown || type == .keyUp || type == .flagsChanged else { return false }
        let flags = event.flags
        // Leave ordinary typing and the pointer alone. Stop shortcuts that leave the screen.
        return flags.contains(.maskCommand) || flags.contains(.maskControl)
    }

    @discardableResult
    func unlockIfPasscodeMatches() -> Bool {
        guard typed.lowercased() == code else { return false }
        release()
        return true
    }

    func submit() {
        guard !unlockIfPasscodeMatches() else { return }
        rejected = true
        typed = ""
    }

    private func installTap() {
        let mask = (1 << CGEventType.keyDown.rawValue)
            | (1 << CGEventType.keyUp.rawValue)
            | (1 << CGEventType.flagsChanged.rawValue)
        let ref = Unmanaged.passUnretained(self).toOpaque()
        guard let port = CGEvent.tapCreate(
            tap: .cgSessionEventTap,
            place: .headInsertEventTap,
            options: .defaultTap,
            eventsOfInterest: CGEventMask(mask),
            callback: { _, type, event, refcon in
                guard let refcon else { return Unmanaged.passUnretained(event) }
                let ctrl = Unmanaged<LockdownController>.fromOpaque(refcon).takeUnretainedValue()
                if type == .tapDisabledByTimeout || type == .tapDisabledByUserInput {
                    if let tap = ctrl.tap { CGEvent.tapEnable(tap: tap, enable: true) }
                    return nil
                }
                if ctrl.shouldBlock(type, event) { return nil }
                return Unmanaged.passUnretained(event)
            },
            userInfo: ref
        ) else { return }
        tap = port
        source = CFMachPortCreateRunLoopSource(kCFAllocatorDefault, port, 0)
        if let source {
            CFRunLoopAddSource(CFRunLoopGetMain(), source, .commonModes)
        }
        CGEvent.tapEnable(tap: port, enable: true)
    }
}

private final class LockPanel: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
}

private struct LockdownScreen: View {
    @ObservedObject var model: LockdownController
    @FocusState private var focused: Bool

    var body: some View {
        GeometryReader { geo in
            ZStack {
                Color.black
                VStack(spacing: 22) {
                    Text("JARVIS")
                        .font(jarvisWord(48))
                        .tracking(10)
                        .foregroundStyle(Metal.titleGradient)
                    Text(model.unlocked ? "UNLOCKED" : "LOCKDOWN")
                        .font(sfc(12, .medium))
                        .tracking(4)
                        .foregroundStyle(
                            model.unlocked ? Color.white.opacity(0.88) : Color.white.opacity(0.42)
                        )
                        .animation(.easeOut(duration: 0.25), value: model.unlocked)
                    if !model.unlocked {
                        TextField("code", text: $model.typed)
                            .textFieldStyle(.plain)
                            .font(jarvisWord(22))
                            .tracking(3)
                            .multilineTextAlignment(.center)
                            .foregroundStyle(.white.opacity(0.92))
                            .frame(width: min(320, geo.size.width - 48))
                            .focused($focused)
                            .onSubmit { model.submit() }
                            .onChange(of: model.typed) { _, _ in
                                model.unlockIfPasscodeMatches()
                            }
                        Rectangle()
                            .fill(model.rejected ? Color.white.opacity(0.9) : Color.white.opacity(0.28))
                            .frame(width: min(220, geo.size.width - 80), height: 1)
                    }
                }
                .frame(width: geo.size.width, height: geo.size.height, alignment: .center)
            }
        }
        .ignoresSafeArea()
        .onAppear { focused = true }
        .onContinuousHover { _ in NSCursor.arrow.set() }
    }
}
