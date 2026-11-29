import AppKit
import CoreGraphics
import Vision

enum ScreenRead {
    struct Look {
        var text: String
        var app: String
    }

    static func look(below windowNumber: Int) -> Look {
        let ctx = frontContext()
        let images = shots(below: windowNumber)
        var blocks: [String] = []
        if !ctx.isEmpty { blocks.append(ctx) }
        for (i, img) in images.enumerated() {
            let body = text(from: img)
            guard !body.isEmpty else { continue }
            if images.count > 1 {
                blocks.append("Display \(i + 1):\n\(body)")
            } else {
                blocks.append(body)
            }
        }
        let app = ctx.split(separator: "\n").first
            .map { $0.replacingOccurrences(of: "App: ", with: "") } ?? ""
        return Look(text: blocks.joined(separator: "\n\n"), app: app)
    }

    static func image(below windowNumber: Int) -> CGImage? {
        shots(below: windowNumber).first
    }

    static func shots(below windowNumber: Int) -> [CGImage] {
        guard CGPreflightScreenCaptureAccess() else { return [] }
        let opts: CGWindowImageOption = [.bestResolution, .boundsIgnoreFraming]
        if windowNumber > 0,
           let img = CGWindowListCreateImage(
            .infinite,
            [.optionOnScreenBelowWindow],
            CGWindowID(UInt32(windowNumber)),
            opts
           ) {
            return [img]
        }
        var out: [CGImage] = []
        for screen in NSScreen.screens {
            let key = NSDeviceDescriptionKey("NSScreenNumber")
            guard let num = screen.deviceDescription[key] as? NSNumber else { continue }
            let id = CGDirectDisplayID(num.uint32Value)
            if let img = CGDisplayCreateImage(id) {
                out.append(img)
            }
        }
        if out.isEmpty, let img = CGDisplayCreateImage(CGMainDisplayID()) {
            out.append(img)
        }
        return out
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
