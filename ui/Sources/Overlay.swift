import AppKit
import SwiftUI

final class OverlayPanel: NSPanel {
    var onEscape: (() -> Void)?

    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }

    override func cancelOperation(_ sender: Any?) { onEscape?() }

    override func keyDown(with event: NSEvent) {
        if event.keyCode == 53 { onEscape?(); return }  // Esc
        super.keyDown(with: event)
    }
}

/// Owns the full-screen panel and its show/hide choreography.
final class OverlayController {
    let model: Model
    var onKeyChange: ((Bool) -> Void)?
    private let panel: OverlayPanel
    private var previousApp: NSRunningApplication?
    private var autoHide: DispatchWorkItem?

    init(model: Model) {
        self.model = model
        let screen = NSScreen.main ?? NSScreen.screens[0]
        panel = OverlayPanel(
            contentRect: screen.frame,
            styleMask: [.borderless, .nonactivatingPanel, .fullSizeContentView],
            backing: .buffered, defer: false
        )
        panel.level = .popUpMenu
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.isMovable = false
        panel.hidesOnDeactivate = false
        panel.becomesKeyOnlyIfNeeded = true
        panel.isReleasedWhenClosed = false
        panel.animationBehavior = .none
        panel.appearance = NSAppearance(named: .darkAqua)
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]

        let root = NSView(frame: NSRect(origin: .zero, size: screen.frame.size))
        root.wantsLayer = true
        root.layer?.backgroundColor = NSColor.clear.cgColor

        let host = NSHostingView(rootView: OverlayView(model: model, onDismiss: { [weak self] in self?.escape() }))
        host.frame = root.bounds
        host.autoresizingMask = [.width, .height]
        host.wantsLayer = true
        host.layer?.isOpaque = false
        host.layer?.backgroundColor = NSColor.clear.cgColor
        root.addSubview(host)

        panel.contentView = root
        panel.alphaValue = 0
        panel.onEscape = { [weak self] in self?.escape() }

    }

    var isVisible: Bool { panel.isVisible && panel.alphaValue > 0.01 }
    var isKey: Bool { panel.isKeyWindow }
    var overlayWindowNumber: Int { panel.windowNumber }

    func desktopImage() -> CGImage? {
        ScreenRead.image(below: isVisible ? panel.windowNumber : 0)
    }

    func lookAtDesktop() -> ScreenRead.Look {
        ScreenRead.look(below: isVisible ? panel.windowNumber : 0)
    }

    func show(focus: Bool) {
        cancelAutoHide()
        if let screen = NSScreen.main {
            if panel.frame != screen.frame {
                panel.setFrame(screen.frame, display: false)
            }
        }
        let wasVisible = isVisible
        if focus {
            if !wasVisible, let front = NSWorkspace.shared.frontmostApplication, front != .current {
                previousApp = front
            }
            NSApp.activate(ignoringOtherApps: true)
            panel.makeKeyAndOrderFront(nil)
            model.focusRequest += 1
        } else {
            panel.orderFrontRegardless()
        }
        if !wasVisible {
            model.reset()
            HudAudio.shared.play(.open)
            panel.alphaValue = 0
            NSAnimationContext.runAnimationGroup { ctx in
                ctx.duration = 0.2
                ctx.timingFunction = CAMediaTimingFunction(name: .easeOut)
                panel.animator().alphaValue = 1
            }
        }
        model.send?(["type": "sync"])
        if focus { onKeyChange?(true) }
    }

    func toggle() {
        if isVisible && isKey { hide(interrupt: true) } else { show(focus: true) }
    }

    /// Esc: stop speaking and close.
    func escape() {
        hide(interrupt: true)
    }

    func hide(interrupt: Bool = false) {
        if interrupt {
            model.cancel()
        }
        cancelAutoHide()
        guard isVisible else { return }
        let prev = previousApp
        previousApp = nil
        NSAnimationContext.runAnimationGroup({ ctx in
            ctx.duration = 0.16
            ctx.timingFunction = CAMediaTimingFunction(name: .easeIn)
            panel.animator().alphaValue = 0
        }, completionHandler: { [weak self] in
            guard let self else { return }
            self.panel.orderOut(nil)
            self.model.reset()
        })
        if NSApp.isActive, let prev { prev.activate() }
        onKeyChange?(false)
    }

    func scheduleAutoHide(after seconds: Double) {
        cancelAutoHide()
        let w = DispatchWorkItem { [weak self] in self?.hide() }
        autoHide = w
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: w)
    }

    func cancelAutoHide() {
        autoHide?.cancel()
        autoHide = nil
    }

    /// Renders the panel's content (not the desktop behind it) to a PNG. Dev aid only.
    func snapshot(to path: String) {
        guard let view = panel.contentView,
              let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
        view.cacheDisplay(in: view.bounds, to: rep)
        guard let data = rep.representation(using: .png, properties: [:]) else { return }
        try? data.write(to: URL(fileURLWithPath: path))
    }
}
