import AppKit
import CoreGraphics
import Vision
import ScreenCaptureKit

enum ScreenRead {
    struct Look {
        var text: String
        var app: String
    }

    static func look() async throws -> Look {
        let context = frontContext()
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        let ownWindows = content.windows.filter { $0.owningApplication?.processID == getpid() }
        let pointer = CGEvent(source: nil)?.location ?? .zero
        guard let display = content.displays.first(where: { $0.frame.contains(pointer) })
                ?? content.displays.first(where: { $0.displayID == CGMainDisplayID() })
                ?? content.displays.first else {
            return Look(text: "", app: "")
        }
        let filter = SCContentFilter(display: display, excludingWindows: ownWindows)
        return try await look(using: filter, context: context)
    }

    static func look(using filter: SCContentFilter, context: String = "") async throws -> Look {
        let config = SCStreamConfiguration()
        let scale = CGFloat(filter.pointPixelScale)
        config.width = max(1, Int(filter.contentRect.width * scale))
        config.height = max(1, Int(filter.contentRect.height * scale))
        config.showsCursor = false
        let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
        let body = text(from: image)
        guard !body.isEmpty else { return Look(text: "", app: "") }
        let app = context.split(separator: "\n").first
            .map { $0.replacingOccurrences(of: "App: ", with: "") } ?? ""
        return Look(text: [context, body].filter { !$0.isEmpty }.joined(separator: "\n\n"), app: app)
    }

    static func frontContext() -> String {
        let info = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
        guard let list = info as? [[String: Any]] else { return "" }
        for w in list {
            let layer = w[kCGWindowLayer as String] as? Int ?? 0
            if layer != 0 { continue }
            let owner = (w[kCGWindowOwnerName as String] as? String) ?? ""
            if owner.isEmpty || owner == "Jarvis" { continue }
            let name = (w[kCGWindowName as String] as? String) ?? ""
            if name.isEmpty { return "App: \(owner)" }
            return "App: \(owner)\nWindow: \(name)"
        }
        if let app = NSWorkspace.shared.frontmostApplication?.localizedName, app != "Jarvis" {
            return "App: \(app)"
        }
        return ""
    }

    static func text(from cgImage: CGImage) -> String {
        let req = VNRecognizeTextRequest()
        req.recognitionLevel = .accurate
        req.usesLanguageCorrection = true
        req.minimumTextHeight = 0.008
        req.recognitionLanguages = ["en-GB", "en-US"]
        let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
        do {
            try handler.perform([req])
        } catch {
            return ""
        }
        struct Piece {
            var text: String
            var x: CGFloat
            var y: CGFloat
            var h: CGFloat
        }
        var pieces: [Piece] = []
        for obs in req.results ?? [] {
            guard let s = obs.topCandidates(1).first?.string, !s.isEmpty else { continue }
            let r = obs.boundingBox
            pieces.append(Piece(text: s, x: r.minX, y: 1 - r.maxY, h: r.height))
        }
        pieces.sort { a, b in
            if abs(a.y - b.y) > max(0.01, min(a.h, b.h) * 0.7) { return a.y < b.y }
            return a.x < b.x
        }
        var lines: [String] = []
        var row: [Piece] = []
        for p in pieces {
            if let last = row.last, abs(p.y - last.y) <= max(0.012, last.h * 0.75) {
                row.append(p)
            } else {
                if !row.isEmpty { lines.append(row.map(\.text).joined(separator: " ")) }
                row = [p]
            }
        }
        if !row.isEmpty { lines.append(row.map(\.text).joined(separator: " ")) }
        return lines.joined(separator: "\n")
    }
}
