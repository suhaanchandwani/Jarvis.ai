import AppKit
import SwiftUI

@MainActor
final class ReplyQuestions {
    private struct Question {
        let id, contact, message: String
        let answer: (String, Bool) -> Void
    }
    private var queue: [Question] = []
    private var panel: OverlayPanel?

    func enqueue(_ id: String, _ contact: String, _ message: String, answer: @escaping (String, Bool) -> Void) {
        queue.append(Question(id: id, contact: contact, message: message, answer: answer))
        if queue.count == 1 { present() }
    }

    func remove(_ id: String) {
        let visible = queue.first?.id == id
        queue.removeAll { $0.id == id }
        if visible {
            panel?.orderOut(nil)
            panel = nil
            present()
        }
    }

    private func present() {
        guard let item = queue.first, let screen = NSScreen.main else { return }
        let finish: (String, Bool) -> Void = { [weak self] text, remember in
            item.answer(text, remember)
            self?.remove(item.id)
        }
        let view = NSHostingView(rootView: ReplyCard(contact: item.contact, message: item.message, answer: finish))
        let size = view.fittingSize
        let frame = NSRect(x: screen.visibleFrame.maxX - size.width - 14,
                           y: screen.visibleFrame.maxY - size.height - 12, width: size.width, height: size.height)
        let window = OverlayPanel(contentRect: frame, styleMask: [.borderless, .nonactivatingPanel],
                                  backing: .buffered, defer: false)
        window.contentView = view
        window.isOpaque = false
        window.backgroundColor = .clear
        window.hasShadow = true
        window.level = .floating
        window.hidesOnDeactivate = false
        window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        window.onEscape = { finish("", false) }
        panel = window
        window.orderFrontRegardless()
        if !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            window.alphaValue = 0
            window.setFrameOrigin(NSPoint(x: frame.minX + 10, y: frame.minY))
            NSAnimationContext.runAnimationGroup { context in
                context.duration = 0.2
                window.animator().setFrame(frame, display: true)
                window.animator().alphaValue = 1
            }
        }
    }
}

private struct ReplyCard: View {
    let contact, message: String
    let answer: (String, Bool) -> Void
    @State private var text = ""
    @State private var remember = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("What should I say?").font(.system(size: 18, weight: .semibold, design: .rounded))
            Text(contact).font(.headline)
            ScrollView { Text(message).frame(maxWidth: .infinity, alignment: .leading) }.frame(maxHeight: 72)
            TextField("Your reply", text: $text).onSubmit { send() }
            Toggle("Remember this answer", isOn: $remember).toggleStyle(.checkbox)
            HStack {
                Button("Take over") { answer("", false) }
                Spacer()
                Button("Send reply") { send() }.disabled(text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }.padding(16).frame(width: 320).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 17))
    }
    private func send() {
        let body = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if !body.isEmpty { answer(body, remember) }
    }
}
